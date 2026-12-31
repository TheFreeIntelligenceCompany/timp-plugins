"""The `timp` model provider. The local verifying proxy starts with the first request."""
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import httpx
from hermes_sdk import Plugin
from hermes_sdk.providers import ProviderProfile
from openai import AsyncOpenAI, OpenAI

plugin = Plugin()
BRIDGE = Path(__file__).with_name("timp_bridge.py")
MODEL = "Jaython/Qwen4-35B-A3B-FP8-Uncensored"
# Not a real host. A request that does not go through Local or AsyncLocal fails and never leaves this computer.
BASE_URL = "https://timp.invalid/v1"
_lock = threading.Lock()
_replaced = []     # Proxies that finish an answer after a setting changed. Closing their stdin would end them.
_proxy = None      # (process, {"base_url", "api_key"}). Its stdin closes when Hermes ends, however it ends.


def _changed(at):
    try:
        return str(os.stat(at["config"]).st_mtime_ns) != at["settings"]
    except OSError:
        return True    # The new proxy says what is wrong.


def endpoint():
    """The running proxy of this process, or {"error", "next"}."""
    global _proxy
    with _lock:
        _replaced[:] = [old for old in _replaced if old.poll() is None]
        for _ in range(3):                     # Again if the limit changed while the proxy started.
            if _proxy and _proxy[0].poll() is None and not _changed(_proxy[1]):
                break
            if _proxy:
                _replaced.append(_proxy[0])
                _proxy = None
            process = subprocess.Popen([sys.executable, str(BRIDGE), "proxy", "--owner", str(os.getpid())],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            answer = json.loads(process.stdout.readline() or '{"error": "The TIMP proxy did not start.", "next": "Run /timp."}')
            if "error" in answer:
                return answer
            _proxy = process, answer
        return _proxy[1]


def prepare(request, at):
    """Point the request at the proxy. If there is none, return the answer that tells the user why."""
    if "error" in at:
        return httpx.Response(400, request=request, json={"error": {
            "message": f"{at['error']} {at['next']}", "code": "timp_refused"}})
    base = httpx.URL(at["base_url"])
    request.url = request.url.copy_with(scheme=base.scheme, host=base.host, port=base.port)
    request.headers["host"] = f"{base.host}:{base.port}"
    request.headers["authorization"] = f"Bearer {at['api_key']}"
    return None


def refusal(request, message):
    return httpx.Response(402, request=request, json={"error": {"message": message, "code": "timp_refused"}})


def explain(body):
    """TIMP's money errors, as one plain sentence with the thing to do. Keep the same as in shared/timp.mjs."""
    try:
        message = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = "TIMP could not pay for this request."
    if "exceeds configured budget" in message:
        return "Your TIMP limit is too low for this message. Raise it with `/timp limit 5`."
    # These errors name a job, and TIMP may already have paid for it.
    if "is busy" in message:
        return "The TIMP machine is busy. Wait a minute and ask again."
    if "did not sign" in message:
        return "Do not use this TIMP answer: the machine did not sign it. If you ask again, you pay for a new one."
    if "job 0x" in message or "streaming inference failed" in message or "internal proxy error" in message:
        return "The TIMP answer was cut off, and you may have paid for it. If you ask again, you pay for a new answer."
    daily = re.search(r"daily limit of (\d+) micro-USDC reached: (\d+) used", message)
    if daily:
        limit, used = (int(micro) / 1e6 for micro in daily.groups())
        wait = "" if "never fits" in message else ", or wait: what is set aside is usually free within 2 hours"   # Too large for the whole limit.
        return (f"TIMP limit reached: {used:.2f} of {limit:g} USD used or set aside in 24 hours. "
                f"To continue, type `/timp limit {min(1000, max(5, math.ceil(used + limit)))}`{wait}.")
    if "USDC balance" in message:
        return "Your message was not sent, because the TIMP wallet has too little USDC. Run `/timp` to see how much to add, and where."
    if "may still be locked" in message:
        return "Your TIMP limit is held in deposits, for at most 2 hours. Wait, or raise it: `/timp limit` shows how."
    if re.search(r"no (\w+ )*provider (offers|available)", message):
        return "No TIMP machine can be used now, so your message was not sent. `/timp verify` shows why."
    if "no ETH" in message:
        return "The TIMP wallet has no ETH for network fees. Run `/timp` to see where to send some."
    return f"{message}. Run `/timp`."


BROKEN = explain('{"error": {"message": "job 0x"}}')


EMPTY = "TIMP sent an empty answer. If you ask again, you pay for a new one."
TOO_LONG = "The next step was too long for one TIMP answer (4,000 tokens). Ask for smaller steps."


def visible(text):
    """Hermes takes an answer that is only thinking as empty, asks again, and then goes to a fallback model."""
    return bool(re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.DOTALL).strip())


def complete(arguments):
    """Hermes repeats a tool call that is not whole."""
    try:
        json.loads(arguments or "{}")
    except ValueError:
        return False
    return True


def unusable(answer):
    """The sentence for an answer in one piece that Hermes would buy again, or None."""
    try:
        choice = json.loads(answer)["choices"][0]
        message, reason = choice["message"], choice.get("finish_reason")
        calls = [call["function"]["arguments"] for call in message.get("tool_calls") or []]
    except (ValueError, KeyError, TypeError, IndexError):
        return BROKEN
    if calls:
        return None if reason != "length" and all(map(complete, calls)) else TOO_LONG
    return None if reason == "length" or visible(message.get("content") or "") else EMPTY


class Once(httpx.SyncByteStream, httpx.AsyncByteStream):
    """An answer that Hermes does not buy twice. After a broken stream, Hermes repeats the request, or asks for the rest,
    and each request is a payment. So a broken answer that has text ends normally, with our sentence as its last line.
    Without text it ends with our error. A tool call waits here until the answer is complete, because Hermes asks again
    after half a tool call, and because TIMP checks the signature last."""

    def __init__(self, stream):
        self.stream, self.rest, self.last, self.reason = stream, b"", {}, None
        self.said, self.calls, self.done = "", {}, False
        self.held = b""                        # Everything from the first part of a tool call on.

    @property
    def text(self):
        return visible(self.said)

    def pass_on(self, part):
        *events, self.rest = (self.rest + part).split(b"\n\n")
        return b"".join(self.event(event) for event in events if not self.done)

    def event(self, event):
        if event == b"data: [DONE]":
            if self.reason == "stop" and not self.text and not self.held:
                return self.end(EMPTY)
            if self.held and (self.reason == "length" or not all(map(complete, self.calls.values()))):
                return self.end(TOO_LONG)
            self.done = True
            return self.held + event + b"\n\n"
        elif event.startswith(b"data: {"):
            try:
                data = json.loads(event[6:])
            except ValueError:
                return self.end()
            if data.get("error"):
                return self.end(explain(event[6:].decode()))
            self.last, tool = data, bool(self.held)
            for choice in data.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("tool_calls"):
                    tool = True
                    for call in delta["tool_calls"]:
                        index = call.get("index", 0)
                        self.calls[index] = self.calls.get(index, "") + ((call.get("function") or {}).get("arguments") or "")
                elif not self.held:
                    self.said += delta.get("content") or ""
                self.reason = choice.get("finish_reason") or self.reason
            if tool:
                self.held += event + b"\n\n"
                return b""
        return event + b"\n\n"

    def end(self, sentence=BROKEN):
        """Nothing after a complete answer. TIMP ends an answer with [DONE] and then closes the connection."""
        if self.done:
            return b""
        self.done = True
        if self.text:
            last = {"index": 0, "delta": {"content": f"\n\n{sentence}"}, "finish_reason": "stop"}
            return f"data: {json.dumps({**self.last, 'choices': [last]})}\n\ndata: [DONE]\n\n".encode()
        return f"data: {json.dumps({'error': {'message': sentence, 'code': 'timp_refused'}})}\n\n".encode()

    def __iter__(self):
        try:
            for part in self.stream:
                yield self.pass_on(part)
        except httpx.TransportError:
            pass
        yield self.end()

    async def __aiter__(self):
        try:
            async for part in self.stream:
                yield self.pass_on(part)
        except httpx.TransportError:
            pass
        yield self.end()

    def close(self):
        self.stream.close()

    async def aclose(self):
        await self.stream.aclose()


def final(response):
    """True if Hermes must not repeat the request by itself: money or a machine is missing, or it may already be paid.
    TIMP marks what may be paid with the header, except its own crash, a 500. The rest costs nothing to repeat."""
    return response.status_code in (402, 404, 500) or response.headers.get("x-should-retry") == "false"


def streams(response):
    return response.headers.get("content-type", "").startswith("text/event-stream")


class Local(httpx.HTTPTransport):
    def handle_request(self, request):
        response = prepare(request, endpoint())
        if response:
            return response
        try:
            response = super().handle_request(request)
            if final(response):
                return refusal(request, explain(response.read()))
            if not streams(response):
                response.read()                # It can break here too.
                said = response.status_code == 200 and unusable(response.content)
                if said:
                    return refusal(request, said)
        except httpx.TransportError:
            return refusal(request, BROKEN)
        if streams(response):
            response.stream = Once(response.stream)
        return response


class AsyncLocal(httpx.AsyncHTTPTransport):
    async def handle_async_request(self, request):
        response = prepare(request, await asyncio.to_thread(endpoint))
        if response:
            return response
        try:
            response = await super().handle_async_request(request)
            if final(response):
                return refusal(request, explain(await response.aread()))
            if not streams(response):
                await response.aread()
                said = response.status_code == 200 and unusable(response.content)
                if said:
                    return refusal(request, said)
        except httpx.TransportError:
            return refusal(request, BROKEN)
        if streams(response):
            response.stream = Once(response.stream)
        return response


def options(timeout=None):
    # Each request is a payment, so only Hermes decides on retries.
    return {"base_url": BASE_URL, "api_key": "local", "timeout": timeout or 600, "max_retries": 0}


class Client(OpenAI):
    @staticmethod
    def HERMES_ASYNC_CLIENT(sync):             # Hermes asks for this twin when a side task is async.
        return AsyncOpenAI(**options(sync.timeout), http_client=httpx.AsyncClient(transport=AsyncLocal()))


class Timp(ProviderProfile):
    def resolve_api_key_secret(self):
        return "local", "TIMP wallet"          # The real token exists only while the proxy runs.

    def create_client(self, **kwargs):
        return Client(**options(kwargs.get("timeout")), http_client=httpx.Client(transport=Local()))

    def get_model_context_length(self, model):
        return 131_072


def classify(error, *, status_code=None, error_code="", message="", body=None, **_):
    """The verdict on every failure. Without one, Hermes gives the private prompt to a fallback model of the user."""
    private = {"hook_declines_fallback": True, "hook_declines_rotation": True}
    if error_code != "timp_refused" and status_code in (429, 503, 504):
        return {"reason": "overloaded", "retryable": True, "error_context": private}   # Busy. `final` let it pass: a repeat costs nothing.
    detail = (body or {}).get("error") or body or {}
    said = (detail.get("message") if isinstance(detail, dict) else None) or message
    if error_code != "timp_refused":
        said = f"TIMP could not answer: {said}."
    # Setup or money is missing, or the request itself is wrong. As a usage limit, Hermes shows our sentence alone.
    # For other reasons it adds "Fix: pick another model".
    return {"reason": "billing", "retryable": False, "error_context": {
        **private, "usage_window": True, "display_message": f"{said} Another model would not be private."}}


plugin.model_provider(lambda services: Timp(
    name="timp",
    display_name="TIMP (private)",
    description="The operator cannot read your chat. Pay per answer in USDC.",
    base_url=BASE_URL,
    env_vars=("TIMP_API_KEY",),                # Hermes lists only providers that name one. Nobody has to set it.
    ambient_credentials=True,                  # Hermes never picks TIMP, and so never spends, unless the user did.
    supports_health_check=False,
    supports_model_listing=False,
    fallback_models=(MODEL,),
    static_models=(MODEL,),
    unsupported_response_formats=("json_object", "json_schema"),
    default_aux_model=MODEL,                   # Titles and summaries stay private too.
    default_max_tokens=4000,                   # The most that the proxy sells for one answer.
    request_timeout_seconds=600,               # A new deposit and a hardware check come before the first word.
    stale_timeout_seconds=600,
    strict_client=True,
    classify_api_error=classify,
))

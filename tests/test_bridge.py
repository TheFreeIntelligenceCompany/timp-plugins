"""Run: python3 -m unittest discover tests. Uses no network, no wallet and no money."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))
import timp_bridge as bridge  # noqa: E402

RECEIPT = {"provider_url": "https://gpu.example/", "model": "m", "job_id": "0xjob", "actual_charge_micro_usdc": 1281}
PIN = {"url": "https://gpu.example", "tls_pubkey_sha256": "0xkey", "trust_level": "verified_dcap_v4", "verified_at": 0, "policy_current": True}


def run(home, *args):
    done = subprocess.run([sys.executable, ROOT / "shared/timp_bridge.py", *args], env={"HOME": home, "PATH": os.environ["PATH"]},
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    return done.returncode, done.stdout


class Bridge(unittest.TestCase):
    def test_proof_says_verified_only_when_the_answering_machine_was_checked(self):
        def first(pins):
            return bridge.proof_text({"pinned_providers": pins}, RECEIPT).splitlines()[0]
        self.assertIn("verified machine", first([PIN]))
        for bad in ([], [{**PIN, "url": "https://other.example"}], [{**PIN, "trust_level": "none"}], [{**PIN, "policy_current": False}]):
            self.assertTrue(first(bad).startswith("NOT VERIFIED"))
        self.assertIn("0.001281 USDC", bridge.proof_text({"pinned_providers": [PIN]}, RECEIPT))

    def test_settings_from_outside_cannot_reach_the_verifier(self):
        os.environ.update(TIMP_POLICY="/tmp/evil.json", PYTHONPATH="/tmp/evil")
        try:
            env = bridge.clean_env()
        finally:
            del os.environ["TIMP_POLICY"], os.environ["PYTHONPATH"]
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotEqual(env.get("TIMP_POLICY"), "/tmp/evil.json")

    def test_limit(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(run(home, "limit", "5")[0], 0)
            config = Path(home, ".timp/agent/config.json")
            self.assertEqual(json.loads(config.read_text())["limit_usd"], 5)
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            for bad in ("0", "-3", "nan", "inf", "1001", "lots"):
                self.assertEqual(run(home, "limit", bad)[0], 1, bad)
            self.assertEqual(json.loads(config.read_text())["limit_usd"], 5)

    def test_proxy_before_setup_reports_one_line_of_json(self):
        with tempfile.TemporaryDirectory() as home:
            code, out = run(home, "proxy", "--owner", "1")
            self.assertEqual((code, set(json.loads(out))), (1, {"error", "next"}))
            self.assertIn("There is no /timp proxy", run(home, "proxy")[1])   # Its output holds the token.

    def test_proof_survives_the_proxy_and_belongs_to_one_harness(self):
        with tempfile.TemporaryDirectory() as home:
            proofs = Path(home, ".timp/agent/proofs")
            proofs.mkdir(parents=True)
            (proofs / "11-5.json").write_text(json.dumps({"last_receipt": RECEIPT, "pinned_providers": [PIN]}))
            self.assertIn("0.001281", run(home, "proof", "--owner", "11")[1])
            self.assertIn("0.001281", run(home, "proof")[1])
            self.assertEqual(run(home, "proof", "--owner", "12")[0], 1)

    def test_proof_is_asked_with_the_token(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                good = self.path == "/timp/proof" and self.headers["Authorization"] == "Bearer secret"
                self.send_response(200 if good else 401)
                self.end_headers()
                self.wfile.write(json.dumps({"last_receipt": RECEIPT}).encode())

            def log_message(self, *_):
                pass
        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/v1"
        self.assertEqual(bridge.ask_proof({"base_url": url, "api_key": "secret"})["last_receipt"], RECEIPT)
        self.assertIsNone(bridge.ask_proof({"base_url": url, "api_key": "wrong"}))
        server.shutdown()
        server.server_close()

    def test_withdraw_sends_only_after_the_whole_word_confirm(self):
        old = {"unused_micro_usdc": 2_000_000, "credit_micro_usdc": None}
        status = {"usdc_balance_micro": 1_000_000, "expired_micro_usdc": 0, "credit_micro_usdc": 0, "total_remaining_micro_usdc": 0, "eth_balance_wei": 0, "active_channels": [],
                  "other_contracts": [old]}
        calls, to, own = [], "0x" + "1" * 40, "0x" + "A" * 40
        def fake(*args, **_):
            calls.append(args)
            return json.dumps(status) if args[0] == "status" else own if args[0] == "key" else ""
        with mock.patch.multiple(bridge, timp=fake, require_ready=lambda: "key", say=lambda text="": said.append(text)):
            for word in ([], ["--c"], ["--confirm"]):
                said = []
                bridge.main(["withdraw", to, *word])
                sent = ("withdraw", to) in calls
                self.assertEqual(sent, word == ["--confirm"], word)
                if not word:                       # Money in an older payment contract goes too, so the preview says so.
                    self.assertIn("2.00 USDC", " ".join(said))
            self.assertEqual(bridge.main(["withdraw", own.lower(), "--confirm"]), 1)
            self.assertNotIn(("withdraw", own.lower()), calls)

    def test_a_new_limit_starts_a_new_proxy_and_the_old_one_finishes(self):
        """Both adapters: the very next request after a change uses a new proxy, and the old one stays for its answer."""
        node = f"""
            const {{ endpoint }} = await import('{(ROOT / 'shared/timp.mjs').as_uri()}');
            const {{ execFileSync, spawnSync }} = await import('node:child_process');
            const {{ readFileSync }} = await import('node:fs');
            const seen = [await endpoint(), await endpoint()];
            execFileSync('python3', ['{ROOT / 'shared/timp_bridge.py'}', 'limit', '5']);
            execFileSync('python3', ['{ROOT / 'shared/timp_bridge.py'}', 'limit', '1']);  // Back again is a change too.
            seen.push(...await Promise.all([endpoint(), endpoint()]), await endpoint());
            console.log(JSON.stringify(seen.map((at) => at.apiKey)));
            console.log(readFileSync(process.env.HOME + '/pids', 'utf8').trim().split(/\\s+/).filter((pid) => !spawnSync('ps', ['-p', pid]).status).length);
            process.exit();"""
        python = f"""
import json, os, subprocess, sys, threading
from pathlib import Path
source = Path({str(ROOT / 'hermes/route/__init__.py')!r})
code = source.read_text()                     # Without Hermes' own packages: only the part that starts the proxy.
names = dict(threading=threading, subprocess=subprocess, sys=sys, os=os, json=json, Path=Path, BRIDGE=source.with_name("timp_bridge.py"))
exec(code[code.index("_lock ="):code.index("def prepare")], names)
endpoint = names["endpoint"]
seen = [endpoint(), endpoint()]
subprocess.run([sys.executable, names["BRIDGE"], "limit", "5"], stdout=subprocess.DEVNULL)
subprocess.run([sys.executable, names["BRIDGE"], "limit", "1"], stdout=subprocess.DEVNULL)
seen += [endpoint(), endpoint(), endpoint()]
print(json.dumps([at["api_key"] for at in seen]))
print(sum(not subprocess.run(["ps", "-p", pid], stdout=subprocess.DEVNULL).returncode for pid in Path(os.environ["HOME"], "pids").read_text().split()))"""
        for command in (["node", "--input-type=module", "-e", node], [sys.executable, "-c", python]):
            with tempfile.TemporaryDirectory() as home:
                bin, state = Path(home, "bin"), Path(home, ".timp/agent")
                bin.mkdir()
                state.mkdir(parents=True)
                (bin / "timp").write_text("#!/bin/sh\necho $$ >> $HOME/pids\necho export OPENAI_BASE_URL=http://127.0.0.1:9/v1\nexec sleep 30\n")
                (bin / "nvattest").write_text("#!/bin/sh\n")
                for file in bin.iterdir():
                    file.chmod(0o755)
                (state / "wallet.key").write_text("x")
                (state / "config.json").write_text(json.dumps({"wallet": str(state / "wallet.key"), "limit_usd": 1}))
                done = subprocess.run(command, env={**os.environ, "HOME": home, "PATH": f"{bin}:{os.environ['PATH']}",
                                                     "PYTHONDONTWRITEBYTECODE": "1"},  # The proxies end a moment after us.
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(done.stdout.count("\n"), 2, done.stderr)
                keys, alive = (json.loads(line) for line in done.stdout.splitlines())
                self.assertEqual((keys[0], keys[2], keys[2]), (keys[1], keys[3], keys[4]))
                self.assertNotEqual(keys[0], keys[2])
                self.assertEqual(alive, 2)

    def test_a_limit_lowered_while_the_proxy_starts_counts_for_the_first_request(self):
        source = (ROOT / "hermes/route/__init__.py").read_text()
        with tempfile.TemporaryDirectory() as home:
            config = Path(home, "config.json")
            config.write_text("5")
            answers = iter(["old", str(config.stat().st_mtime_ns)])
            started = []

            def start(*_, **__):
                started.append(1)
                line = json.dumps({"api_key": len(started), "config": str(config), "settings": next(answers)})
                return mock.Mock(poll=lambda: None, stdout=io.StringIO(line + "\n"))
            names = dict(threading=threading, subprocess=mock.Mock(Popen=start), sys=sys, os=os, json=json, Path=Path, BRIDGE="")
            exec(source[source.index("_lock ="):source.index("def prepare")], names)
            self.assertEqual(names["endpoint"]()["api_key"], 2)
            self.assertEqual(len(names["_replaced"]), 1)      # The first one is kept, so that it ends with us.

    def test_a_withdrawal_that_times_out_is_not_called_failed(self):
        late = subprocess.TimeoutExpired("timp", 1, output=b"sent 0xabc")
        with mock.patch.multiple(bridge, timp_bin=lambda: Path("timp"), clean_env=dict), mock.patch.object(bridge.subprocess, "run", side_effect=late):
            with self.assertRaisesRegex(bridge.Problem, "may have been sent. sent 0xabc"):
                bridge.timp("withdraw", "0x1")
            with self.assertRaisesRegex(bridge.Problem, "did not answer in time.$"):
                bridge.timp("status")
            with self.assertRaisesRegex(bridge.Problem, "did not answer in time.$"):
                bridge.timp("withdraw", "0x1", "--dry-run")

    def test_a_proxy_that_prints_nonsense_does_not_end_the_agent(self):
        code = f"import('{(ROOT / 'shared/timp.mjs').as_uri()}').then(m => m.endpoint()).catch(e => {{ console.log(e.message); process.exit(); }})"
        with tempfile.TemporaryDirectory() as bin:
            Path(bin, "python3").write_text("#!/bin/sh\necho Traceback\ncat\n")
            Path(bin, "python3").chmod(0o755)
            done = subprocess.run(["node", "-e", code], env={**os.environ, "PATH": f"{bin}:{os.environ['PATH']}"}, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.stdout, "The TIMP proxy did not start. Run `/timp`.\n", done.stderr)

    def test_two_changes_at_once_both_stay(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.object(bridge, "STATE", Path(home)):
            threads = [threading.Thread(target=bridge.change_config, kwargs={f"k{i}": i}) for i in range(20)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(bridge.config()), 20)


class OneSource(unittest.TestCase):
    def test_hermes_has_the_same_files(self):
        for ours, theirs in (("shared/timp_bridge.py", "hermes/route/timp_bridge.py"), ("shared/policy.json", "hermes/route/policy.json"),
                             ("skills/timp-private-inference/SKILL.md", "hermes/skills/timp-private-inference/SKILL.md")):
            self.assertEqual((ROOT / ours).read_bytes(), (ROOT / theirs).read_bytes(), "run: sh scripts/sync.sh")

    def test_money_errors_and_model_facts_match(self):
        js, py = (ROOT / "shared/timp.mjs").read_text(), (ROOT / "hermes/route/__init__.py").read_text()
        def fixed(text):
            return {s.replace("\\`", "`") for s in re.findall(r'"((?:The|All|Your|No) (?:TIMP(?! proxy)|message) .*?\.)"', text)}
        self.assertEqual(len(fixed(js)), 7)
        self.assertEqual(fixed(js), fixed(py))
        code = f"import('{(ROOT / 'shared/timp.mjs').as_uri()}').then(m => console.log(m.explain(process.argv[1])))"
        said = subprocess.run(["node", "-e", code, "daily limit of 1000000 micro-USDC reached: 990000 used in"], capture_output=True, text=True).stdout
        self.assertEqual(said.strip(), "TIMP limit reached: 0.99 of 1 USD used or set aside in 24 hours. To continue, type `/timp limit 5`, or wait: what is set aside is usually free within 2 hours.")
        manifest = json.loads((ROOT / "openclaw.plugin.json").read_text())["modelCatalog"]["providers"]["timp"]["models"][0]
        self.assertEqual(manifest["id"], bridge.MODEL)
        self.assertIn(f'MODEL = "{bridge.MODEL}"', js)
        self.assertIn(bridge.MODEL, py)

    def test_status_fits_and_adds_up(self):
        deposit = {"deposit_micro_usdc": 560_000, "remaining_micro_usdc": 249_999, "seconds_remaining": 7190, "model": bridge.MODEL}
        now = {"chain_id": 8453, "usdc_balance_micro": 22_389_999, "eth_balance_wei": 10**15, "active_channels": [deposit],
               "total_remaining_micro_usdc": 249_999, "expired_micro_usdc": 90_000, "credit_micro_usdc": 0}
        for limit, used, first, free in ((1, 300_000, "TIMP is ready", "0.44"), (1, 950_000, "too little", "0.05"), (0.6, 0, "TIMP is ready", "0.24"), (2.01, 0, "TIMP is ready", "1.45")):
            said = io.StringIO()
            with mock.patch.multiple(bridge, require_ready=lambda: "k", address_of=lambda _: "0x" + "1" * 40, wallet_status=lambda _: now, outdated=lambda: False,
                                     limit_usd=lambda: limit, used_today=lambda *_: used), mock.patch.dict(os.environ, TIMP_COMMAND="openclaw timp"), contextlib.redirect_stdout(said):
                bridge.status(None)
            self.assertIn(first, said.getvalue().splitlines()[0])
            self.assertIn(f"Limit    {free} USD left of {limit:g} USD", said.getvalue())
            self.assertIn("Balance  22.38 USDC", said.getvalue())
            self.assertLessEqual(max(map(len, said.getvalue().splitlines())), 78, said.getvalue())

    def test_hermes_does_not_continue_a_broken_answer(self):
        """Hermes buys the rest of a broken answer by itself, unless the stream ends as a complete one."""
        source = (ROOT / "hermes/route/__init__.py").read_text()
        broken = type("TransportError", (Exception,), {})
        httpx = mock.Mock(SyncByteStream=type("S", (), {}), AsyncByteStream=type("A", (), {}), TransportError=broken)
        space = {"httpx": httpx, "json": json, "re": re, "explain": lambda body: "CUT"}
        exec(source[source.index("BROKEN = "):source.index("def final(")], space)
        text = b'data: {"id": "1", "choices": [{"delta": {"content": "Hi"}}]}\n\n'
        done, error = b"data: [DONE]\n\n", b'data: {"error": {"message": "job 0x"}}\n\n'

        def stream(*parts):
            for part in parts:
                if part is broken:
                    raise part()
                yield part

        def read(*parts):
            return b"".join(space["Once"](stream(*parts)))
        self.assertEqual(read(text[:9], text[9:] + done), text + done)     # A complete answer passes unchanged.
        self.assertIn(b"empty answer", read(b'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\n' + done))
        for end in ((), (broken,), (error,), (text[:20],)):
            self.assertTrue(read(text, *end).startswith(text), end)
            self.assertIn(b'CUT"}, "finish_reason": "stop"', read(text, *end), end)
            self.assertTrue(read(text, *end).endswith(done), end)
            self.assertIn(b"timp_refused", read(*end), end)
        # Half a tool call makes Hermes ask again, so it gets a tool call only when the answer is complete.
        tool = b'data: {"choices": [{"delta": {"tool_calls": [{"index": 0}]}}]}\n\n'
        last = b'data: {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}\n\n'
        self.assertEqual(read(text, tool, last, done), text + tool + last + done)
        for end in ((), (broken,), (error,), (last, error)):
            self.assertNotIn(b"tool_calls", read(text, tool, *end), end)
            self.assertIn(b'CUT"}, "finish_reason": "stop"', read(text, tool, *end), end)
            self.assertNotIn(b"tool_calls", read(tool, *end), end)
            self.assertIn(b"timp_refused", read(tool, *end), end)

        # At the token cap, Hermes repeats half a tool call up to 4 times, with a larger cap that TIMP does not sell.
        cap = last.replace(b"tool_calls\"}", b"length\"}")
        self.assertIn(b'"finish_reason": "length"', cap)
        self.assertNotIn(b"tool_calls", read(text, tool, cap, done))
        self.assertIn(b'too long for one TIMP answer', read(text, tool, cap, done))
        self.assertIn(b"timp_refused", read(tool, cap, done))
        self.assertEqual(read(text, cap, done), text + cap + done)         # Text goes on where it stopped.
        thought = b'data: {"choices": [{"delta": {"content": "<think>Hm"}, "finish_reason": "stop"}]}\n\n'
        self.assertIn(b"empty answer", read(thought, done))
        half = tool.replace(b'"index": 0', b'"index": 0, "function": {"arguments": "{\\"path"}')
        self.assertIn(b"too long", read(half, last, done))                 # Half a call, although it says that it is whole.

        def one(reason, **message):
            return space["unusable"](json.dumps({"choices": [{"message": message, "finish_reason": reason}]}))
        call = [{"function": {"arguments": '{"a": 1}'}}]
        self.assertEqual([one("stop", content="Hi"), one("length", content="Hi"), one("tool_calls", tool_calls=call)], [None] * 3)
        self.assertTrue(all((one("stop", content=" "), one("length", tool_calls=call), one("tool_calls", tool_calls=[{"function": {"arguments": "{"}}]), space["unusable"]("x"))))
        self.assertIn(b"timp_refused", read(b'data: {"choi\n\n'))          # Not JSON: no error that Hermes would repeat.

    def test_hermes_never_gives_a_private_prompt_to_a_fallback_model(self):
        """Hermes moves to a normal provider after any failure whose verdict does not decline it."""
        source = (ROOT / "hermes/route/__init__.py").read_text()
        space = {}
        exec(source[source.index("def classify("):source.index("plugin.model_provider(")], space)
        for status, code in ((402, "timp_refused"), (429, "provider_busy"), (502, "tls_pin_mismatch"), (400, "unsupported_content"), (409, "idempotency_conflict"), (None, "")):
            verdict = space["classify"](Exception("x"), status_code=status, error_code=code, message="x", body={"error": {"message": "x"}})
            self.assertTrue(verdict["error_context"]["hook_declines_fallback"], (status, code))
            self.assertTrue(verdict["error_context"]["hook_declines_rotation"], (status, code))
            self.assertEqual(verdict["retryable"], status == 429, (status, code))   # The others may be paid, or fail again, for minutes.

    def test_openclaw_shows_our_sentence_for_a_refused_payment(self):
        """With the status 402, OpenClaw says "billing problem". It also replaces functions of the stream after we did."""
        code = f"""
            const {{ default: timp }} = await import('{(ROOT / 'openclaw/provider.js').as_uri()}');
            const error = {{ stopReason: 'error', errorStatus: 402, errorMessage: '402 daily limit of 1000000 micro-USDC reached: 960000 used' }};
            const inner = {{ async *[Symbol.asyncIterator]() {{ yield {{ type: 'error', error }}; }}, result: async () => error }};
            const stream = await timp.wrapStreamFn({{ streamFn: () => inner }})();
            const result = stream.result.bind(stream);
            stream.result = () => result();
            for await (const event of stream);
            const last = await stream.result();
            console.log(JSON.stringify([last.errorMessage, last.errorStatus ?? null, timp.classifyFailoverReason(last),
                ['terminated', 'fetch failed', 'Stream ended without finish_reason', 'read ECONNRESET'].map((errorMessage) => timp.classifyFailoverReason({{ errorMessage }}))]));"""
        run = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, timeout=20)
        text, status, reason, broken = json.loads(run.stdout or "[0,0,0,0]")
        self.assertEqual(broken, ["format"] * 4)       # After a broken connection, a repeated request could be a second payment.
        self.assertIn("type `openclaw timp limit 5`", str(text), run.stderr)
        self.assertEqual((status, reason), (None, "format"))

    def test_a_prompt_never_goes_to_an_http_proxy(self):
        """HTTP_PROXY must not get requests to 127.0.0.1. dsh must repeat a call that it prepared before the proxy ran."""
        code = f"""
            const {{ NOWHERE }} = await import('{(ROOT / 'shared/timp.mjs').as_uri()}');
            const {{ apply }} = await import('{(ROOT / 'dsh/index.js').as_uri()}');
            let hook, address, skill;
            apply({{ piAiProviders: {{ register: (_, r) => (address = r.baseURL, {{ replace: (r) => (address = r.baseURL) }}) }},
                on: (_, f) => (hook = f), commands: {{ register() {{}} }}, skills: {{ register: (s) => (skill = s) }} }});
            const llm = {{ stream(o) {{ const used = address; return hook.call(llm, o, async function* () {{ yield {{ type: used }}; }}); }} }};
            for (const key of ["name", "description", "source", "content"]) if (!skill[key]?.trim) throw new Error("dsh cannot load a skill without " + key);
            const used = [];
            for (let i = 0; i < 2; i++) for await (const chunk of llm.stream({{ provider: 'timp' }})) used.push(chunk.type);
            console.log(JSON.stringify([process.env.NO_PROXY, process.env.no_proxy, NOWHERE, used]));
            process.exit();"""
        with tempfile.TemporaryDirectory() as bin:      # A python3 that answers like the bridge.
            fake = Path(bin, "python3")
            stamp = json.dumps({"base_url": "http://127.0.0.1:5/v1", "api_key": "k", "config": __file__,
                                "settings": str(Path(__file__).stat().st_mtime_ns)})
            fake.write_text(f"#!/bin/sh\necho '{stamp}'\ncat\n")
            fake.chmod(0o755)
            env = {**os.environ, "PATH": f"{bin}:{os.environ['PATH']}", "NO_PROXY": "corp.example", "no_proxy": "lab.example"}
            run = subprocess.run(["node", "--input-type=module", "-e", code], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(json.loads(run.stdout or "null"), ["corp.example,lab.example,127.0.0.1", "corp.example,lab.example,127.0.0.1", "https://127.0.0.1:1/v1",
                         ["http://127.0.0.1:5/v1"] * 2], run.stderr)


if __name__ == "__main__":
    unittest.main()

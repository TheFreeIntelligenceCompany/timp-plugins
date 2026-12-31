#!/usr/bin/env python3
"""TIMP bridge: the one program behind every TIMP harness plugin.

  timp_bridge.py setup | status | proof | verify | limit USD | withdraw 0xADDRESS [--confirm] | help
  timp_bridge.py proxy --owner PID     run the verifying proxy until stdin closes (for plugins)

Standard library only, Python 3.9 or later. It drives the `timp` program and never reads, prints or
passes on the wallet key itself: `timp` gets the path of the key file.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import io
import fcntl
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
MODEL = "Jaython/Qwen4-35B-A3B-FP8-Uncensored"
CHAIN_ID = "8453"
RPC_URL = "https://base-rpc.publicnode.com"
POLICY = HERE / "policy.json"
STATE = HOME / ".timp" / "agent"          # config.json, wallet.key, proxy.log, run/PID.json, proofs/PID.json
VENV = HOME / ".timp-demo" / "protocol" / ".venv" / "bin"
# The installer is pinned: this commit of the TIMP repository, and this content.
TIMP_COMMIT = "69d802dfc205683a6678b0305c75f67201b313d9"
INSTALLER_SHA256 = "31d46eb59e4d69e1ee2f9b6366b5c576955d64c741432c14109389423ed16ea8"
INSTALLER = ("https://raw.githubusercontent.com/TheFreeIntelligenceCompany/"
             f"tee-inference-marketplace-protocol/{TIMP_COMMIT}/install.sh")
DEFAULT_LIMIT_USD = 1.0
DRAIN_SECONDS = 600             # The longest that an agent waits for one answer.
MAX_PRICE_USD = "1.20"                    # per million tokens. A machine that asks more is refused.
MIN_ETH_WEI = 10**13                      # about 5 deposits at December 2026 prices
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")


class Problem(Exception):
    """Something the user has to act on. `next` is the one thing to do."""

    def __init__(self, text: str, next: str = ""):
        super().__init__(text)
        self.next = next


# ---- settings, wallet, verifier ----------------------------------------------------------------

def config() -> dict:
    try:
        data = json.loads((STATE / "config.json").read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise Problem(f"Cannot read {STATE / 'config.json'}: {exc}", "Correct or delete that file.")
    if not isinstance(data, dict):
        raise Problem(f"{STATE / 'config.json'} is not a JSON object.", "Correct or delete that file.")
    return data


def save_private(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent)   # mkstemp makes it 0600
    with os.fdopen(handle, "w") as out:
        out.write(text)
    os.replace(name, path)


def change_config(**changes) -> None:
    """Two commands at the same time must not undo each other, so a limit that was lowered stays low."""
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(STATE / "config.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        save_private(STATE / "config.json", json.dumps({**config(), **changes}, indent=2) + "\n")


def limit_usd() -> float:
    value = config().get("limit_usd", DEFAULT_LIMIT_USD)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1000:
        raise Problem("limit_usd in config.json is not an amount.", "Run `/timp limit 1`.")
    return float(value)


def wallet_key() -> Path | None:
    """The wallet that setup chose. Nothing is used before the user has run setup."""
    chosen = config().get("wallet")
    return Path(chosen).expanduser() if isinstance(chosen, str) and chosen else None


def timp_bin() -> Path | None:
    found = shutil.which("timp")
    for path in (VENV / "timp", Path(found) if found else None):
        if path and path.is_file():
            return path.resolve()
    return None


def verifier_missing() -> str:
    """What is missing for full verification, or an empty string."""
    timp = timp_bin()
    if timp is None:
        return "the TIMP verifier is not installed"
    if not shutil.which("nvattest", path=clean_env()["PATH"]):
        return "NVIDIA's verifier (nvattest) is not installed"
    python = timp.with_name("python")
    if python.is_file() and subprocess.run([str(python), "-I", "-c", "import dcap_qvl"], capture_output=True, timeout=60).returncode:
        return "Intel's quote verifier (dcap-qvl) is not installed"
    return ""


def clean_env() -> dict:
    """The environment for `timp`. No inherited TIMP_* setting counts, because a project's .env file
    could switch off checks or name another market. Only config.json changes the defaults."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TIMP_", "PYTHON"))}
    timp = timp_bin()
    first = ([str(timp.parent)] if timp else []) + [str(HOME / ".local" / "bin")]
    env["PATH"] = os.pathsep.join(first + [env.get("PATH", os.defpath)])
    env["TIMP_RPC_URL"] = str(config().get("rpc_url") or RPC_URL)
    env["TIMP_EXPECTED_CHAIN_ID"] = CHAIN_ID
    env["TIMP_MAX_PRICE_PER_1M_USD"] = MAX_PRICE_USD
    env["TIMP_MARKET_POLICY"] = str(Path(config().get("policy") or POLICY).expanduser())
    return env


def require_ready() -> Path:
    missing = verifier_missing()
    key = wallet_key()
    if missing or key is None:
        raise Problem("TIMP is not set up yet" + (f": {missing}." if missing else "."), "Run `/timp setup`.")
    if not key.is_file():
        raise Problem(f"The wallet key {key} is gone.", "Put the file back, or remove \"wallet\" from "
                      f"{STATE / 'config.json'} and run `/timp setup` for a new wallet.")
    return key


def timp(*args: str, key: Path | None = None, timeout: float = 180, codes: tuple = (0,)) -> str:
    """Run `timp` and return its output. Its last error line becomes a Problem."""
    command = [str(timp_bin()), *args] + (["--private-key-file", str(key)] if key else [])
    try:
        done = subprocess.run(command, env=clean_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        said = (exc.stdout or b"").decode(errors="replace").strip()
        if args[0] in ("withdraw", "reclaim") and "--dry-run" not in args:   # It can be on its way already.
            raise Problem(f"The network did not answer in time. The money may have been sent. {said}".strip(), "Wait a minute, then look at the balance with `/timp`.")
        raise Problem("The network did not answer in time.", "Try again in a minute.")
    if done.returncode not in codes or not (done.stdout or done.returncode == 0):
        lines = (done.stderr.strip() or done.stdout.strip() or f"exit {done.returncode}").splitlines()
        if "connection to the blockchain node failed" in lines[-1]:
            raise Problem("This computer cannot reach the Base blockchain.", "Check your internet connection, then try again.")
        raise Problem(re.sub(r"^(timp: )?error: ", "", lines[-1]))
    return done.stdout


def usd(micro: int) -> str:
    return f"{micro / 1e6:.6f}".rstrip("0").ljust(len(str(micro // 10**6)) + 3, "0") + " USDC"


def eth(wei: int) -> str:
    return f"{wei / 1e18:.6f} ETH"


# ---- commands -----------------------------------------------------------------------------------

def say(text: str = "") -> None:
    # A plugin whose commands also run in a terminal says how they start there, such as "hermes timp".
    print(text.replace("/timp ", os.environ.get("TIMP_COMMAND", "/timp") + " "), flush=True)


def progress(text: str) -> None:
    """Only `hermes timp` shows lines while a command runs. Elsewhere this line would come late, above the result."""
    if os.environ.get("TIMP_COMMAND") == "hermes timp":
        say(text + "\n")


def install_verifier() -> None:
    system = (platform.system(), platform.machine())
    if system not in (("Darwin", "arm64"), ("Linux", "x86_64")):
        raise Problem(f"TIMP cannot check GPU machines from {system[0]} {system[1]}.",
                      "Use a Mac with Apple silicon, or Linux on x86-64.")
    progress("Installing the verifier (2 to 3 minutes, no sudo)...")
    try:
        with urllib.request.urlopen(INSTALLER, timeout=30) as response:
            script = response.read()
    except OSError as exc:
        raise Problem(f"Cannot download the installer: {exc}", "Check the network and run `/timp setup` again.")
    if hashlib.sha256(script).hexdigest() != INSTALLER_SHA256:
        raise Problem("The downloaded installer is not the expected one, so it was not run.", "Update this plugin.")
    with tempfile.NamedTemporaryFile(suffix=".sh") as file:
        file.write(script)
        file.flush()
        done = subprocess.run(["bash", file.name], env={**clean_env(), "TIMP_REPO_REF": TIMP_COMMIT},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if not done.returncode and not verifier_missing():
        save_private(STATE / "installed", TIMP_COMMIT)
    else:
        save_private(STATE / "install.log", done.stdout + done.stderr)
        raise Problem(f"The verifier did not install. Details: {STATE / 'install.log'}", "Run `/timp setup` again.")


def setup(_args) -> None:
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(STATE / "setup.lock", "w") as lock:       # Two installers at once would break each other's work.
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Problem("Setup is already running. It takes 2 to 3 minutes.", "Wait, then run `/timp`.")
        set_up()
    say(f"Your wallet key: {wallet_key()}")
    say("Keep a copy. Without that file, the money is lost.\n")
    status(None)


def outdated() -> bool:
    """A verifier that somebody else installed stays, if it can do the work."""
    ours = STATE / "installed"
    return ours.read_text() != TIMP_COMMIT if ours.exists() else bool(
        subprocess.run([str(timp_bin()), "key", "address", "--help"], capture_output=True, timeout=60).returncode)


def set_up() -> None:
    if verifier_missing() or outdated():
        install_verifier()
    key = wallet_key()
    if key is None:
        own, typo = STATE / "wallet.key", HOME / ".typo" / "timp" / "wallet.key"
        key = own if own.exists() else typo if typo.exists() else None
        if key is None:
            timp("key", "new", str(own))
            key = own
            say("Made a new wallet.")
        elif key == typo:
            say("Using the wallet that you already have from Typo.")
        address_of(key)                    # An empty or broken file stops here, before it is chosen.
        change_config(wallet=str(key))


def address_of(key: Path) -> str:
    try:
        return timp("key", "address", str(key)).split()[0]
    except Problem:
        raise Problem(f"{key} does not hold a usable key. It was not changed, because it may be a wallet with money.",
                      "Restore it from a backup, or move it away and run `/timp setup` again.")


def wallet_status(key: Path) -> dict:
    # `status` asks the machines for nothing and pays nothing.
    return json.loads(timp("status", "--json", key=key))


def higher(limit: float) -> int:
    """A limit to suggest: enough for a day of work with an agent, and at least twice the old one."""
    return min(1000, max(5, round(2 * limit)))


def cents(micro: float) -> str:
    return f"{micro // 10_000 / 100:.2f}"


def used_today(key: Path, chain: int) -> int:
    """What TIMP counts for the limit: the price of each answer, or its highest price while that is not known."""
    rows = csv.DictReader(io.StringIO(timp("export", "--rpc-url", "http://127.0.0.1:1", key=key)))   # Without the chain: fast.
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))
    return sum(int(row["charge"] or row["ceiling"]) for row in rows
               if row["time"] > since and row["status"] != "expired" and row["chain_id"] == str(chain))


def paid_in(now: dict) -> int:
    return sum(deposit["deposit_micro_usdc"] for deposit in now["active_channels"])


def status(_args) -> None:
    key = require_ready()
    address = address_of(key)
    try:
        now = wallet_status(key)
    except Problem as exc:
        raise Problem(f"Cannot read the balance of {address}. {exc}", exc.next or "Run `/timp` again in a minute.")
    locked = now["total_remaining_micro_usdc"]
    usdc, wei, limit = now["usdc_balance_micro"], now["eth_balance_wei"], limit_usd()
    funds = usdc + locked + (0 if now.get("expired_is_upper_bound") else now["expired_micro_usdc"]) + now["credit_micro_usdc"]
    need = (["1 to 5 USDC"] if funds < 100_000 else []) + (["about 0.0005 ETH (it pays network fees)"] if wei < MIN_ETH_WEI else [])
    # The order is: does it work, how much can I spend, where is my money, what now. At most 78 columns, because
    # Hermes breaks a longer line in the middle of a word. Amounts are rounded down, so no line promises too much.
    today = round(limit * 1e6) - used_today(key, now["chain_id"])
    room = max([round(limit * 1e6) - paid_in(now)] + [deposit["remaining_micro_usdc"] for deposit in now["active_channels"] if deposit["model"] == MODEL])
    left = min(room, today)
    full = left < 80_000                     # One request of an agent can reserve 0.07 USD.
    ends = max([int(deposit["seconds_remaining"]) for deposit in now["active_channels"]], default=0)
    ends = f"{ends // 3600} h {ends % 3600 // 60:02d} min"
    say("TIMP needs money" if need else "TIMP is ready, but too little of your limit is left" if full else "TIMP is ready")
    say(f"  Limit    {cents(max(0, left))} USD left of {limit:g} USD in 24 hours")
    say(f"  Balance  {cents(usdc)} USDC (1 USDC = 1 USD)" + (f", {eth(wei)} for network fees" if wei < MIN_ETH_WEI else ""))
    if now["active_channels"]:
        say(f"  Deposit  {cents(locked)} USDC free of {cents(paid_in(now))}. The rest paid for answers or is held.")
        say(f"           What is left returns after {ends}, when TIMP runs")
    back = now["expired_micro_usdc"] + now["credit_micro_usdc"]
    if back >= 10_000:                       # TIMP leaves less than a cent until a withdrawal.
        say(f"  Coming   up to {cents(back)} USDC from old deposits, when TIMP runs")
    if need:
        say("  Price    A short question in a new chat costs less than 0.01 USD")
        say(f"\nNext: send {' and '.join(need)}")
        say(f"      to {address}")
        say("      An exchange can send this. Choose the Base network.")
        return say("      Then run /timp again.")
    say(f"  Wallet   {address} on Base\n")
    if full:
        say(f"Next: run /timp limit {higher(limit)}, or wait{f' {ends}' if today >= 80_000 else ''}. Each answer holds its")
        say("      highest price until it is settled. What you spent counts for 24 hours.")
    elif outdated():
        say("Next: run /timp setup to update the verifier.")
    else:
        say("Next: ask something. If another model is selected, choose TIMP with /model.")
        say("      Then /timp proof shows what was checked and what it cost.")


def saved(folder: str, owner: int | None) -> list[dict]:
    """The file of this harness, or all files if the caller is outside a harness."""
    found = []
    for file in (STATE / folder).glob("*.json" if owner is None else f"{owner}-*.json"):
        with contextlib.suppress(OSError, ValueError):   # Another process can delete it at any time.
            found.append(json.loads(file.read_text()))
    return found


def ask_proof(proxy: dict, timeout: float = 20) -> dict | None:
    """What a running proxy knows about its last answer. None before the first answer."""
    request = urllib.request.Request(proxy["base_url"][:-3] + "/timp/proof", headers={"Authorization": "Bearer " + proxy["api_key"]})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as response:
            data = json.load(response)
    except (OSError, ValueError):
        return None
    return data if data.get("last_receipt") else None


def ago(then: float) -> str:
    seconds = max(0, int(time.time() - then))
    return f"{seconds} s ago" if seconds < 120 else f"{seconds // 60} min ago" if seconds < 7200 else f"{seconds // 3600} h ago"


def proof(args) -> None:
    # The proxy ends with the harness and after a setting changes. It leaves its last proof behind.
    found = [data for data in map(ask_proof, saved("run", args.owner)) if data] + saved("proofs", args.owner)
    data = max(found, key=lambda data: data["last_receipt"].get("timestamp") or 0, default=None)
    if not data:
        require_ready()
        raise Problem("No answer has come from TIMP in this session.", "Choose TIMP with /model, ask something, then run `/timp proof`.")
    say(json.dumps(data, indent=2) if args.json else proof_text(data, data["last_receipt"]))


def short(url: str) -> str:
    """The host, with a long random name cut so that it fits on one line."""
    return re.sub(r"^(\w{8})\w{8,}", r"\1...", re.sub(r"^https?://", "", url).rstrip("/"))


def proof_text(data: dict, receipt: dict) -> str:
    url = str(receipt.get("provider_url") or "").rstrip("/")
    pin = next((p for p in data.get("pinned_providers", []) if p["url"] == url), None)
    checked = bool(pin and pin["trust_level"] == "verified_dcap_v4" and pin["policy_current"])
    # Later answers can come from another model, so the first line says which answer this is.
    when = f" ({ago(receipt['timestamp'])})" if receipt.get("timestamp") else ""
    lines = [f"Your last TIMP answer{when} came from a verified machine" if checked
             else f"NOT VERIFIED: the machine of your last TIMP answer{when} has no current check"]
    if checked:
        lines += ["  Private  Only that machine could read the prompt",
                  f"  Checked  {ago(pin['verified_at'])} on this computer: Intel TDX signature,",
                  "           exact software, NVIDIA GPU report"]
    charge = receipt.get("actual_charge_micro_usdc")
    lines.append(f"  Paid     {usd(int(charge)) if charge is not None else 'not known yet'} for the last request")
    lines.append(f"  Model    {receipt.get('model')}")
    lines.append(f"  Machine  {short(url) or 'unknown'}")
    return "\n".join(lines + ["", "Keys, receipt and full address: /timp proof --json"])


def verify(_args) -> None:
    require_ready()
    progress("Checking every machine that sells this model...")
    found = timp("market", "check", "--all", MODEL, codes=(0, 1))   # 1: no machine passed. The table says why.
    rows = [line.split("\t") for line in found.splitlines() if line.count("\t") >= 3]
    good = [row for row in rows if row[-1].strip() == "ok"]
    say(f"{len(good)} of {len(rows)} machine{'s' * (len(rows) != 1)} passed. This check is free")
    for row in rows:
        say(f"  {'passed' if row in good else 'FAILED'}  {short(row[1])}" + ("" if row in good else "\n" + textwrap.fill(row[-1].replace("failed: ", "", 1), 78, initial_indent=" " * 10, subsequent_indent=" " * 10)))
    if good:
        say("The operator of a machine that passed cannot read your chat.")
    say("Checked: Intel TDX signature, exact software, NVIDIA GPU report, price")
    say("\nThe only software that passes, by SHA-256:")
    for image in sorted(set(re.findall(r"image: \S*/(\S+@sha256:[0-9a-f]{64})", Path(clean_env()["TIMP_MARKET_POLICY"]).read_text()))):
        say("  " + image.replace("@sha256:", "\n    "))
    if not good:
        raise Problem("No machine can be used now. No money was spent.",
                      "Update this plugin, then try again." if rows else "Try again later. No machine offers this model.")


def limit(args) -> None:
    if args.value is None:
        return say(f"The limit is {limit_usd():g} USD in 24 hours. To change it: /timp limit {higher(limit_usd())}")
    try:
        value = round(float(args.value.lstrip("$")), 2)
    except ValueError:
        value = 0
    if not 0.01 <= value <= 1000:
        raise Problem(f"{args.value!r} is not an amount from 0.01 to 1000.", "Run `/timp limit 5`, for example.")
    change_config(limit_usd=value)
    say(f"The limit is now {value:g} USD in 24 hours, from your next message on.")


def withdraw(args) -> None:
    key = require_ready()
    if not args.value or not ADDRESS.fullmatch(args.value):
        raise Problem(f"{args.value} is not a Base address." if args.value else "Name the Base address that gets the money.", "Run `/timp withdraw 0x...`. It shows a preview first.")
    if args.value.lower() == address_of(key).lower():
        raise Problem("That is the address of the TIMP wallet itself.", "Run `/timp withdraw 0x...` with the address of another wallet.")
    now = wallet_status(key)
    # Deposits in an older payment contract come back too.
    back = now["expired_micro_usdc"] + now["credit_micro_usdc"] + sum(
        old["unused_micro_usdc"] + (old["credit_micro_usdc"] or 0) for old in now["other_contracts"])
    if not now["usdc_balance_micro"] + back:
        locked = now["total_remaining_micro_usdc"]
        raise Problem("There is no USDC to withdraw now." + (f" {usd(locked)} is still in a deposit." if locked else ""),
                      "Try again after the deposit ends, at most 2 hours from now." if locked else "")
    if now["usdc_balance_micro"]:
        timp("withdraw", args.value, "--dry-run", key=key)   # Finds a mistyped address before anything moves.
    if not args.confirm:
        say("Preview: nothing was sent")
        say(f"  Amount   {usd(now['usdc_balance_micro'])} on Base")
        if back:
            say(f"  Plus     up to {usd(back)} from old deposits")
        say(f"  To       {args.value}")
        if now["active_channels"]:
            say(f"  Stays    up to {usd(paid_in(now))} in deposits. Withdraw again after")
            say("           they end, at most 2 hours from now")
        say(f"  Stays    {eth(now['eth_balance_wei'])}. To move it, import the key file into a wallet app:")
        say(f"           {key}")
        return say(f"\nNext: to send it, run\n/timp withdraw {args.value} --confirm")
    if back:
        say(timp("reclaim", "--all-contracts", key=key, timeout=300).strip())
    say(timp("withdraw", args.value, key=key, timeout=300).strip())


HELP = """/timp                     is it ready, balance, next step
/timp setup               install the verifier, make or find your wallet
/timp verify              check the machines, free
/timp proof               who answered last, what was checked, the cost
/timp limit 5             spend at most 5 USD in 24 hours
/timp withdraw 0xADDRESS  preview of sending your USDC; --confirm sends it"""


def show_help(_args) -> None:
    say(HELP)


# ---- the proxy ----------------------------------------------------------------------------------

def proxy(args) -> None:
    """Run `timp up` as a child until stdin closes, so that it always ends with the harness.

    Prints one JSON line: {"base_url", "api_key", "config", "settings"} or {"error", "next"}. The port is one that the child
    itself has bound, read from its own output, so another program cannot pose as the proxy.
    "config" is the settings file and "settings" the time of its last change: if that differs later, start a new proxy."""
    key = require_ready()
    token = secrets.token_urlsafe(32)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    log = os.open(STATE / "proxy.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    file = STATE / "config.json"
    settings = str(file.stat().st_mtime_ns)  # Read before the limit, so that no later change is missed.
    usd_limit = f"{limit_usd():.6f}"
    child = subprocess.Popen(
        [str(timp_bin()), "up", "--host", "127.0.0.1", "--port", "0", "--private-key-file", str(key),
         "--budget-usd", usd_limit, "--daily-usd", usd_limit],
        env={**clean_env(), "TIMP_PROXY_TOKEN": token}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, text=True)
    # Each proxy has its own files: after a change of settings, a harness has two for a while.
    name = f"{args.owner or os.getpid()}-{os.getpid()}.json"
    run_file = STATE / "run" / name

    def stop(*_):
        try:
            if child.poll() is None and run_file.exists():
                data = ask_proof(json.loads(run_file.read_text()), timeout=3)
                if data:
                    save_private(STATE / "proofs" / name, json.dumps(data))
                    for old in sorted((STATE / "proofs").glob("*.json"), key=lambda f: f.stat().st_mtime)[:-20]:
                        old.unlink(missing_ok=True)
            run_file.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass                             # Another proxy was tidying up too. Ending the child matters more.
        finally:
            if child.poll() is None:
                child.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl-C in the terminal belongs to the harness.

    def end_with_harness():
        while os.read(0, 4096):
            pass
        stop()

    def end_when_settings_change():
        # The harness compares the settings before each request, and then starts a new proxy.
        # This one gets no new requests. An answer that is on its way is paid for, so let it finish.
        with contextlib.suppress(OSError):
            while str(file.stat().st_mtime_ns) == settings:
                time.sleep(1)
        time.sleep(DRAIN_SECONDS)
        stop()
        os._exit(0)

    threading.Thread(target=end_with_harness, daemon=True).start()
    threading.Thread(target=end_when_settings_change, daemon=True).start()
    late = threading.Timer(120, child.kill)   # A node that hangs must not block the harness.
    late.daemon = True
    late.start()
    try:
        url = ""
        for line in child.stdout:
            match = re.match(r"export OPENAI_BASE_URL=(http://127\.0\.0\.1:\d+/v1)$", line.strip())
            if match:
                url = match[1]
                break
        late.cancel()
        if not url:
            child.wait(10)
            lines = (STATE / "proxy.log").read_text(errors="replace").strip().splitlines()
            raise Problem("The TIMP proxy did not start: " + re.sub(r"^(timp: )?error: ", "", lines[-1] if lines else "no message"),
                          "Run `/timp`.")
        save_private(run_file, json.dumps({"base_url": url, "api_key": token}))
        say(json.dumps({"base_url": url, "api_key": token, "config": str(file), "settings": settings}))
        for _ in child.stdout:
            pass
        child.wait()
    finally:
        stop()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="/timp", add_help=False, allow_abbrev=False)
    parser.add_argument("command", nargs="?", default="status")
    parser.add_argument("value", nargs="?")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--owner", type=int)
    commands = {"setup": setup, "status": status, "proof": proof, "verify": verify, "limit": limit,
                "withdraw": withdraw, "help": show_help, "proxy": proxy}
    parser.error = lambda text: (_ for _ in ()).throw(Problem(text + ".", "See /timp help."))
    if {"-h", "--help"} & set(argv):
        argv = ["help"]
    try:
        args = parser.parse_args(argv)
        # The agents start `proxy` themselves, with --owner. Its output holds the token of the proxy.
        if args.command not in commands or (args.command == "proxy" and not args.owner):
            raise Problem(f"There is no /timp {args.command}.", "Run /timp for the status, or /timp help for all commands.")
        try:
            commands[args.command](args)
        except subprocess.TimeoutExpired:
            raise Problem("The TIMP verifier does not answer.", "Try again. If that does not help, run `/timp setup`.")
        return 0
    except Problem as exc:
        if argv[:1] == ["proxy"]:
            say(json.dumps({"error": str(exc), "next": exc.next}))
        else:
            say(str(exc) + (f"\nNext: {exc.next}" if exc.next else ""))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

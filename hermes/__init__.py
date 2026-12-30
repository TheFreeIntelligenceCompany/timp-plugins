"""/timp and `hermes timp`. The provider is in route/, the work is in route/timp_bridge.py."""
import os
import shlex
import subprocess
import sys
from pathlib import Path

from hermes_sdk import CliArgument, CliResult, Plugin

plugin = Plugin()
plugin.skill("timp-private-inference", "skills/timp-private-inference/SKILL.md")
BRIDGE = Path(__file__).with_name("route") / "timp_bridge.py"
LOCAL = {"local", "cli", "tui", "desktop"}   # The surfaces on the owner's computer.
IN_CHATS = {"help", "proof", "verify"}       # Commands that show or move no money.


def bridge(args, echo=None):
    env = {**os.environ, "TIMP_COMMAND": "hermes timp" if echo else "/timp"}
    process = subprocess.Popen([sys.executable, str(BRIDGE), *args], env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = []
    for line in process.stdout:
        lines.append(line)
        if echo:
            echo(line.rstrip("\n"))
    return process.wait(), "".join(lines).rstrip()


@plugin.command("timp", "Private inference: setup, verify, proof, limit, withdraw, help", args_hint="[setup|verify|proof|limit|withdraw|help]")
def timp(ctx, raw_args):
    try:
        args = shlex.split(raw_args)
    except ValueError as exc:
        return f"Cannot read that: {exc}. See /timp help."
    # Other people can type in a messaging chat, and the wallet belongs to the owner.
    # No options either: `proof --json` shows the wallet.
    if ctx.platform not in LOCAL and not (len(args) == 1 and args[0] in IN_CHATS):
        return "Wallet commands work only on the computer that runs Hermes. There, run: hermes timp"
    if args[:1] == ["proof"]:
        args += ["--owner", str(os.getpid())]
    return bridge(args)[1]


def cli(name, *arguments):
    path = f"timp {name}".strip()

    @plugin.cli_command(path, HELP[name], arguments=arguments)
    def run(ctx, values):
        args = [name] if name else []
        for argument in arguments:
            value = values[argument.dest]
            args += [argument.name] if value is True else [str(value)] if value else []
        code, _ = bridge(args, ctx.echo)
        return CliResult("", status=code)


HELP = {
    "": "Private inference: is it ready, balance, next step", "setup": "Install the verifier, make or find your wallet",
    "status": "Is it ready, balance, next step", "verify": "Check the machines, free",
    "proof": "Who answered last, what was checked, what it cost", "limit": "Most USD to spend in 24 hours",
    "withdraw": "Send your USDC to another address",
}
for command in ("", "setup", "status", "verify"):
    cli(command)
cli("proof", CliArgument("--json", "Everything that was checked", flag=True))
cli("limit", CliArgument("value", "USD, for example 5", optional=True))
cli("withdraw", CliArgument("value", "Base address (0x...)"), CliArgument("--confirm", "Send it, not only a preview", flag=True))

---
name: timp-private-inference
user-invocable: false
description: Read this before you answer any question about whether this chat is private, or about TIMP, its wallet, cost or errors. With the `timp` model provider, a chat runs on a verified machine whose operator cannot read it. The skill says what is private, what is not, and how to set up, pay for, check and fix TIMP.
---

# TIMP private inference

TIMP sends the chat to a GPU machine whose operator cannot read it. Before a prompt leaves, this computer checks the machine's Intel TDX and NVIDIA reports. Each answer is paid in USDC on Base from the user's own wallet.

## Commands

The user types these in the chat. In Hermes and OpenClaw they also work in a terminal: `hermes timp setup`, `openclaw timp setup`.

| Command | What it does |
|---|---|
| `/timp` | Is it ready, balance, next step |
| `/timp setup` | Installs the verifier, makes or finds the wallet. Safe to run again |
| `/timp verify` | Checks every machine. Free |
| `/timp proof` | Which machine answered last, what was checked, what it cost |
| `/timp limit 5` | Most USD to spend in 24 hours. The default is 1 |
| `/timp withdraw 0x...` | Shows a preview. `--confirm` sends the money. In OpenClaw only in a terminal: `openclaw timp withdraw 0x...` |

Start with `/timp`. Its last line is the next step.

## First use

1. The user runs `/timp setup`.
2. The user sends 1 to 5 USDC and about 0.0005 ETH, both on Base, to the address it shows.
3. The user selects the model `Jaython/Qwen4-35B-A3B-FP8-Uncensored` from the provider `timp`, with `/model`.
4. After the first answer, `/timp proof` shows the evidence.

Price: 0.30 USD per million input tokens, 0.06 cached, 1.20 output. A short question in a new chat costs less than 0.01 USD. A long chat costs more, because each request sends all of it.

The first answer can take a minute, because a deposit is made and the machine is checked. Later answers start faster.

## What is private

- Private: the prompts, files and answers that go to the `timp` model. The operator of the machine cannot read them.
- Public: payments. Amounts and times are visible on Base.
- Not covered: what a tool sends elsewhere, such as a web search. A messaging app, such as Telegram, only if the chat goes through one. A fallback model, a separate model for titles, summaries or subagents, or an external memory service, if the user configured one. TIMP must be the default model, not only the model of this chat, so that these side tasks use it too.
- If the user switches from TIMP to another model in the same chat, that model gets the earlier messages. Start a new chat instead.

You see what the user types. If you are not the `timp` model, tell the user to switch before they share something private.

## Problems

| Message | What to do |
|---|---|
| TIMP is not set up | `/timp setup` |
| too little USDC | Send USDC on Base to the address in `/timp` |
| no ETH | Send about 0.0005 ETH on Base to the same address |
| TIMP limit reached | `/timp limit` with a higher number. More USDC does not help |
| The TIMP machine is busy | Wait a minute and ask again |
| Do not use this TIMP answer | The text came without the signature of the machine, so nothing proves it. Ask again; that is a new payment |
| No TIMP machine can be used now | `/timp verify` shows why. If no machine passes, update the plugin. The prompt was not sent |
| the answer stops early, or the next step was too long | One answer has at most 4,000 tokens. Ask for smaller pieces |
| images do not work | TIMP takes text only |

A deposit holds at most the limit. The unused part returns by itself after about 2 hours, the next time TIMP runs.

## Rules for you

- Name commands as the user types them in this chat: `/timp`, not `hermes timp`.
- Let the user run `setup`, `limit` and `withdraw`. They change the wallet, so do not run them yourself. In a terminal you may run `hermes timp` or `openclaw timp`, with nothing after it, `verify` or `proof`.
- Never open a key file under `~/.timp` or `~/.typo`.
- Do not say that an answer was private unless `/timp proof` shows a verified machine.

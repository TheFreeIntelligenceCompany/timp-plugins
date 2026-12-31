# TIMP plugins: private inference in your coding agent

Chat with a model whose operator cannot read your prompts, files or answers. Before a prompt leaves your computer, the plugin checks that the machine is a genuine Intel TDX and NVIDIA confidential computer that runs exactly the expected software. You pay per answer in USDC on Base, from your own wallet. No account, no API key.

One repository, five agents:

| Agent | What you get |
|---|---|
| [Hermes](#hermes) | Model provider, `/timp`, `hermes timp`, skill |
| [Pi](#pi) | Model provider, `/timp`, skill |
| [OMP](#omp) | Model provider, `/timp`, skill |
| [OpenClaw](#openclaw) | Model provider, `/timp`, `openclaw timp`, skill |
| [DeepSeek Harness](#deepseek-harness) | Model provider, `/timp`, skill |

## Start

You need a Mac with Apple silicon or Linux on x86-64, Python 3.9 or later, curl and git. For money you need 1 to 5 USDC and about 0.0005 ETH, both on Base. All five agents share one wallet, so you set up once.

1. Install the plugin for your agent, below.
2. Type `/timp setup`. The first time takes 2 to 3 minutes. It ends with your wallet address.
3. Send the USDC and the ETH to that address. An exchange such as Coinbase can send both: withdraw to the address and choose the Base network.
4. Ask something. The first answer can take a minute.
5. Type `/timp proof` to see which machine answered, what was checked, and what it cost.

The model is `Jaython/Qwen4-35B-A3B-FP8-Uncensored`: an open-weight Qwen model with 35 billion parameters, tuned to refuse less. It costs 0.30 USD per million input tokens, 0.06 cached, and 1.20 output. The plugin refuses a machine that asks more than 1.20 for any of them. In our test runs one short answer cost 0.0002 to 0.004 USD.

### Hermes

```sh
hermes plugins install TheFreeIntelligenceCompany/timp-plugins#hermes --enable
```

Make TIMP the default model, so that titles and summaries are private too:

```sh
hermes config set model.provider timp
```

```sh
hermes config set model.default Jaython/Qwen4-35B-A3B-FP8-Uncensored
```

If Hermes was already running, quit it and stop its background service:

```sh
hermes gateway stop
```

If you use fallback models in Hermes, remove them. When a request fails, Hermes sends it to the next one, and that is not private:

```sh
hermes fallback clear
```

If you gave a side task its own model or `fallback_chain`, under `auxiliary` in Hermes' `config.yaml`, remove that too.

Then set up, in the same terminal. It shows its progress, and ends with your wallet address:

```sh
hermes timp setup
```

Send the money to that address, start `hermes`, and ask something.

### Pi

```sh
pi install git:github.com/TheFreeIntelligenceCompany/timp-plugins
```

```sh
pi --provider timp --model Jaython/Qwen4-35B-A3B-FP8-Uncensored
```

### OMP

You need OMP 19.9 or later. An older one can pay twice for one answer, so the plugin does not run there.

```sh
omp plugin install github:TheFreeIntelligenceCompany/timp-plugins
```

Make TIMP the model for chats, and for the titles and commit messages that OMP writes with a small model. This replaces your model roles; `omp config get modelRoles` shows the current ones.

```sh
M=timp/Jaython/Qwen4-35B-A3B-FP8-Uncensored
omp config set modelRoles \
"{\"default\":\"$M\",\"smol\":\"$M\",\"tiny\":\"$M\",\"commit\":\"$M\"}"
```

When a request fails, OMP tries other providers for these roles. Turn that off, so that nothing private goes there:

```sh
omp config set retry.fallbackChains \
'{"default":[],"smol":[],"tiny":[],"commit":[]}'
```

When a chat gets long, OMP summarizes it, and can use another provider for that. This keeps summaries and other side tasks with the provider of the chat:

```sh
omp config set models.offline true
```

Then start `omp`, type `/timp setup`, send the money to the address that it shows, and ask something.

### OpenClaw

```sh
openclaw plugins install git:github.com/TheFreeIntelligenceCompany/timp-plugins
```

OpenClaw asks you to confirm a plugin from GitHub.

```sh
openclaw config set agents.defaults.model.primary timp/Jaython/Qwen4-35B-A3B-FP8-Uncensored
```

When a request fails, OpenClaw tries your fallback models. Turn that off, so that nothing private goes there:

```sh
openclaw config set agents.defaults.model.fallbacks '[]'
```

An agent that has its own `model.fallbacks` in `agents.entries` needs the same.

If you set `agents.defaults.utilityModel`, change it to the same model: OpenClaw sends titles and recaps there. Then set up in the same terminal. It takes 2 to 3 minutes and ends with your wallet address. Send the money there.

```sh
openclaw timp setup
```

```sh
openclaw gateway restart
```

In the chat, type `/new` and ask something. An older chat keeps the model that it had.

`/timp` works in chats that go through the gateway, and only for the owner. `withdraw` works only in a terminal. In a terminal, and with `openclaw tui --local`, use `openclaw timp`.

### DeepSeek Harness

```sh
dsh plugin --profile web add github:TheFreeIntelligenceCompany/timp-plugins
```

Add this to `~/.dsh/profiles/web/cordis.patch.yml`, in place of `[]`:

```yaml
- id: agent-default-model
  config:
    provider: timp
    model: Jaython/Qwen4-35B-A3B-FP8-Uncensored
```

Then start `dsh web`, make a new session, and ask something. The reply says that TIMP is not set up: now type `/timp setup`. Ask first, because dsh shows the result of a command only in a session that has a message. An older session keeps the model that it had.

For scripts (`dsh headless`), do the same install and the same file once more with `headless` in place of `web`.

This computer also needs `pnpm`, which dsh uses to install plugins. The plugin also keeps titles, reports and translations on the model of their own chat; by default dsh sends them to DeepSeek when it can. The result of `/timp` is one line. Click it to open the rest.

## Commands

| Command | What it does |
|---|---|
| `/timp` | Is it ready, balance, next step |
| `/timp setup` | Installs the verifier, makes or finds your wallet. Safe to run again |
| `/timp verify` | Checks the machines, and shows the only software that passes. Free |
| `/timp proof` | Who answered last, what was checked, what it cost. `--json` shows everything |
| `/timp limit 5` | The most USD to spend in 24 hours. The default is 1 |
| `/timp withdraw 0x...` | Shows a preview. Add `--confirm` to send your USDC |

## What is private, and what is not

- **Private:** prompts, files and answers that go to the `timp` model. They go straight from your computer to the checked machine. The makers of your agent and of this plugin do not see them.
- **Public:** payments. Amounts and times are on Base.
- **Not covered:** what a tool sends elsewhere, such as a web search; the messaging app that carries a chat; another model that you choose for fallback, titles, summaries or subagents; an external memory service that you connect to your agent. If you switch models in the middle of a chat, the new model gets the earlier messages.

If a check fails, the prompt is not sent. The plugin never falls back to another model.

The software that must run on the machine is listed by SHA-256 in [`shared/policy.json`](shared/policy.json). Its source is in the [TIMP repository](https://github.com/TheFreeIntelligenceCompany/tee-inference-marketplace-protocol).

## Money

- The key is a file on your computer: `~/.timp/agent/wallet.key`. Back it up. On a new computer, put it in the same place before you run setup. Copy `~/.timp/wallet.db` and `~/.timp/reader.key` too: they belong to the deposits that have not come back yet. If you already have a Typo wallet, setup uses that one, and shows its path.
- To answer, TIMP puts a deposit of at most your limit on Base. The unused part returns after about 2 hours, the next time TIMP runs. Less than 0.01 USDC waits until you withdraw.
- Each answer holds its highest price, 0.02 to 0.07 USD in our tests, until the machine settles it for the real price, often 0.001. That took up to 40 minutes. With the limit of 1 USD, an agent can make about 40 requests in that time. For longer work, use `/timp limit 5`.
- The wallet is a file of yours, and your agent's shell can read your files. Keep in it only what you plan to spend.

## Update

| Agent | Command |
|---|---|
| Hermes | `hermes plugins update timp`, then `hermes gateway stop` |
| Pi | `pi update git:github.com/TheFreeIntelligenceCompany/timp-plugins` |
| OMP | the install command again |
| OpenClaw | `openclaw plugins update timp`, then restart the gateway |
| DeepSeek Harness | the install command again |

Then restart the agent and type `/timp setup`.

## Leave

1. Wait 2 hours after your last answer, so that the deposit ends.
2. Type `/timp withdraw 0x...` and check the preview. Add `--confirm` to send. It sends all USDC, and takes back ended deposits first.
3. The rest of the ETH stays in the wallet. To move it, import the key file into any wallet app.
4. Choose another default model, and remove the plugin with your agent's own command, such as `hermes plugins uninstall timp` or `pi remove git:github.com/TheFreeIntelligenceCompany/timp-plugins`.
5. You can delete the verifier: `~/.timp-demo`, `~/.local/bin/timp` and `~/.local/bin/nvattest`.
6. Keep `~/.timp`, or move it to a backup. It holds your wallet key and the records of your deposits, for all your agents. Without it, money that has not come back is lost.

## Problems

Type `/timp`. Its last line is the next step.

| Message | What to do |
|---|---|
| TIMP is not set up | `/timp setup` |
| too little USDC, or no ETH | Send it on Base to the address in `/timp` |
| TIMP limit reached, or held for recent answers | `/timp limit` with a higher number. Deposits hold the limit for at most 2 hours, and what you spent counts for 24 hours |
| cannot reach the Base blockchain | Check your internet connection |
| No TIMP machine can be used now | `/timp verify` shows why. If no machine passes, update this plugin: it holds the list of accepted software |
| the machine is busy | Wait a minute and ask again |
| the answer was cut off | Ask again. The agent does not repeat it by itself, because each request is a payment |
| Do not use this answer | Ask again. The text came from the machine without its signature, so nothing proves it |
| the answer stops early, or the next step was too long | One answer has at most 4,000 tokens. Ask for smaller pieces |

The model reads text only, not images.

## Development

```
shared/timp_bridge.py   the commands and the proxy process (Python, standard library only)
shared/timp.mjs         starts the proxy from Pi, OMP, OpenClaw and dsh
hermes/ pi/ omp/ openclaw/ dsh/   one thin adapter for each agent
skills/                 the skill, the same for all
```

Hermes installs only its own folder, so it has copies of the shared files. After you change `shared/` or `skills/`:

```sh
sh scripts/sync.sh
```

```sh
python3 -m unittest discover tests
```

[How it was built and tested](docs/how-it-was-built.md)

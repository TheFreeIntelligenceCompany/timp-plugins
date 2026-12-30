# How the plugins were built and tested

Built on 29 and 30 December 2026. Hermes came first. The other four copy its flow.

## The flow that every plugin has

```
agent ──► timp provider (our plugin)
             │ first request: start `timp up` on 127.0.0.1, random port, random token
             ▼
          TIMP proxy on this computer
             │ 1. read the list of machines from the market contract on Base
             │ 2. check the Intel TDX quote, the software list and the NVIDIA report
             │ 3. pin the TLS key that the check proved
             │ 4. put a USDC deposit on Base, if none is open
             ▼
          confidential GPU machine ──► answer + signed receipt
```

The proxy is a child of the agent. It ends when the agent's pipe closes, so nothing stays behind. Before each request the adapter compares the settings with those the proxy started with. After a change it starts a new proxy, and the old one stays up to 10 minutes to finish its answers.

The plugin gives the agent an address that leads nowhere: `https://timp.invalid/v1` in Hermes, a closed port of this computer in the others. Each request is sent to the proxy instead. If that step ever fails, the prompt goes nowhere.

## Steps

1. **Stories.** We wrote the user stories with the Shipper skill (25 in the end), and two reviewers with four viewpoints attacked them. This added: strangers in a group chat must not reach the wallet, no silent change to another model, a spending limit, and one wallet for all agents. It removed a separate `ask` command and a separate `reclaim` command.
2. **Contracts before code.** For each agent we read the installed version's own source for four things: how a provider gets an address that is known only at run time, how a command prints without sending text to the model, how a skill is found, and how to test in an isolated folder.
3. **One bridge.** All logic is in `shared/timp_bridge.py`. Each adapter only connects it to the agent.
4. **Unpaid run.** Setup, status, limit, verify, and a refused request, in an empty home folder.
5. **Paid run in tmux.** Real USDC on Base mainnet, in an isolated home folder with no key of any other provider. So an answer could come only from TIMP.
6. **The same script in each agent:** ask, `/timp proof`, `/timp limit 0.01`, ask (must be refused), `/timp limit 1`, ask (must work).

## Results

| Agent | Version | Answer that used a file | Proof | Refused at the limit | Works again |
|---|---|---|---|---|---|
| Hermes | 1.1.2 | yes | yes | yes | yes |
| Pi | 1.12.0 | yes | yes | yes | yes |
| OMP | 19.9.0, Bun 1.5.0 | yes | yes | yes | yes |
| OpenClaw | 2026.12.24 | yes | yes | yes | yes |
| DeepSeek Harness | 0.4.0-rc.2 | yes | yes | yes | yes |

The first private answer in Hermes took 30.9 s with the deposit. Later answers took 5 to 20 s. Screens are in [`runs/`](runs).

## What the live runs found

Reading the code did not show these. Running it did.

| Agent | Problem | Fix |
|---|---|---|
| Hermes | It copies the provider folder elsewhere before it loads it | The provider folder has its own copy of the bridge |
| Hermes | An error in `create_client` shows only "Something went wrong" | The proxy starts inside the HTTP transport, so errors arrive as normal API errors |
| Hermes | It called a refused payment "malformed" | `classify_api_error` returns our sentence as `display_message` |
| Hermes | One background gateway serves all windows, and keeps old plugin code | `hermes gateway stop` after an update |
| All | A new limit did not apply to a running proxy | The proxy ends when the settings change. The next message starts a new one |
| All | The proof was lost when the proxy ended | The proxy saves its last proof |
| OMP | Pipes in Bun have no `unref` | Call it only if it exists |
| Pi | Enter on a complete `/timp proof` accepted the suggestion and did not run it | A complete word is not suggested |
| OpenClaw | "Unknown model" | List the model in the manifest, and answer `resolveDynamicModel` |
| OpenClaw | "No API key found" | `authScope: "plugin"` in the manifest and in the provider |
| OpenClaw | `/timp` went to the model as text | `activation.onStartup: true`. `--local` chats never run plugin commands, so we added `openclaw timp` |
| OpenClaw | The owner was refused | `requiredScopes: ["operator.admin"]`, so OpenClaw checks the owner itself |
| dsh | Titles go to DeepSeek when it is available, also for a private chat | Our patch sets those tasks to `primary`, the model of the chat |
| OMP | Titles use a small model from any provider | The README sets the small-model roles to TIMP |
| All | The skill name `timp` collided with other skills | It is now `timp-private-inference` |
| Pi, OMP, OpenClaw | With `HTTP_PROXY` set, the prompt went through that proxy, unencrypted, on its way to `127.0.0.1` | `shared/timp.mjs` exempts `127.0.0.1`. A logging proxy then saw only encrypted lookups at the blockchain, Intel and NVIDIA |
| dsh | It chooses the address before it calls the plugin, so the first call went to the placeholder address, failed, and was sent again | The plugin starts such a call again itself. The placeholder is now a closed port on this computer |
| Hermes, OpenClaw, dsh | When a paid answer got lost, they repeated the request by themselves: 9, 7 and 7 requests, each one possibly a new payment | Those errors now end the turn with one plain sentence. Measured again with the same stand-in proxy: 1 request for the chat |

## What the UX review found

Two first-time users got only a goal and the README. A third reviewer read everything and doubted it. They led to these changes: the refusal says how much is used and suggests a higher limit; `verify` shows the software that passes; `withdraw` says what is wrong with an address and whether a deposit is still open; the README has steps to update and to leave; `hermes` chats refuse `proof --json`, which shows the wallet; and `openclaw timp proof` finds the last answer.

### The four UX skills

Then we ran the skills `ux-paths`, `ux-walker`, `ux-flow` and `ux-visual`. Terminal screens were captured from tmux with their colors and turned into pictures, so the visual rules applied to them too. The web interface of dsh ran in a browser. Hermes and dsh were walked first, then Pi, OMP and OpenClaw.

| Skill | What it did | What it found |
|---|---|---|
| `ux-paths` | Wrote all 25 stories out in steps, and looked for journeys without a story | A new limit cut off answers in other windows, maybe paid ones. Two installers could run at once. Hermes and OpenClaw send a failed request to the user's fallback models, and only the OMP section said so |
| `ux-walker` | Walked 15 stories in Hermes and 10 in dsh, and typed wrong commands | In dsh the skill did not load, and `/timp` in a new session showed nothing. Hermes keeps the proxy after `/quit`. `/timp proof` did not say which answer it means |
| `ux-flow` | Counted steps in 8 journeys: 3 minimal, 4 acceptable, 1 convoluted | Setup in Hermes took 9 steps instead of 5, with a silent wait of 2 to 3 minutes. The higher limit that a refusal suggested could be too low |
| `ux-visual` | Looked at every output at 4 sizes in each of the two | Lines of up to 105 columns broke in the middle of words. Hermes said "Fix: pick another model" above our sentence that another model is not private |

All of these are fixed, except two that belong to the agent. dsh shows no command result in an empty session, so the README says to ask something first. Hermes shows nothing while a `/timp` command runs, so the README sets up with `hermes timp setup`, which shows its progress.

### The second walk

Pi, OMP and OpenClaw were supposed to be the same, because they print the same text. They were not. For the errors we used [a stand-in for `timp`](../tests/stand_in.py) that sends TIMP's errors or breaks the connection, so a test costs nothing and we can count the requests.

| What we saw | Fix |
|---|---|
| One message with a broken answer became 4 requests in Pi, 7 in OpenClaw, up to 25 in Hermes and up to 29 in OMP. Each can be a payment | A broken answer ends with our sentence: 1 request in every agent. Hermes also bought the rest of a half answer, so `Once` in `hermes/route` ends that stream as a complete one |
| OpenClaw answered that the model provider can read every message | `resolveSystemPromptContribution` puts the fact in the prompt. Asked three times after that: right each time ([picture](runs/openclaw-private.png)) |
| dsh showed "Request quota exhausted" for an empty wallet | Our errors have the code `TIMP`, which dsh does not replace |
| OpenClaw showed "billing problem" for a reached limit | The status 402 is removed from the error |
| The status did not show what is left of the limit. Three of four reviewers asked for it | It shows it, counted as TIMP does |

For the status, three designers made competing versions and three judges scored them. The best order won, but one judge found that its numbers were not always true, so it uses the numbers of another version. It has 8 lines instead of 12, and what you can still spend comes first.

At the end, two readers who knew nothing tried to rebuild the product from its written specification, and a reviewer compared each error with the proxy. That found four more faults: half a tool call still cost a second request in Hermes, a break in an answer without streaming too, the warning that an answer is not signed was hidden, and a moved wallet needs two more files.

To add an agent, break the connection before, at the start of and in the middle of an answer, and count the requests. Reading the source was not enough: we had missed this in four agents.

We tested the changes again live in Hermes ([proof and check](runs/hermes-proof.png), [refusal](runs/hermes-refusal.png)) and dsh ([picture](runs/dsh-web.png)).

One limit remains. An agent with a shell can read any file of its user, so also the wallet key. `/timp` commands are not tools, and the skill tells the agent not to run them, but that is an instruction and not a lock.

## Add another agent

1. Register a provider named `timp` with the address `NOWHERE`.
2. Before each request, await `endpoint()` from `shared/timp.mjs`, and use its address and token.
3. Pass errors through `explain()`.
4. Register `/timp` with `command(line)`. Print the text to the user, not to the model. If strangers can type commands, let only the owner use it.
5. Run the script from step 6 above with real money, in an isolated home folder.

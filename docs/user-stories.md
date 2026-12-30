# User stories

Every story applies to all five agents unless it names one. 

Persona A: a developer new to TIMP. B: a returning user. C: a careful user who wants evidence. D: a user who already has a TIMP wallet.

## All Stories

### STORY-101: Install with the agent's own command

- **Who:** A
- **Result:** One command per agent. No key, no account.
- **Checked:** Live: Hermes, OpenClaw and Pi from git, OMP and dsh from a folder

### STORY-102: Set up in one command

- **Who:** A, D
- **Result:** Installs the pinned verifier, makes a wallet or finds the one from Typo, and ends with the address and what to send. Safe to run again after it stopped halfway.
- **Checked:** Live in an empty home folder; unsupported computers get one sentence

### STORY-103: Know the price before paying

- **Who:** A
- **Result:** README and skill state the price per million tokens and what one short answer cost in tests.
- **Checked:** Read by the UX testers

### STORY-104: See that the money arrived and what to do next

- **Who:** A, B
- **Result:** `/timp`: ready or not, balance, deposit, limit. The last line is the next step.
- **Checked:** Live in all five

### STORY-105: Get the first private answer

- **Who:** A
- **Result:** Choose the model `timp`, ask. The proxy starts by itself.
- **Checked:** Live in all five

### STORY-106: Work with files and tools

- **Who:** B
- **Result:** The private model reads and writes files with the agent's tools.
- **Checked:** Live in all five (read), Hermes (write and run)

### STORY-107: Keep side tasks private

- **Who:** C
- **Result:** Titles and summaries use TIMP when it is the default model. The README gives the setting for each agent that has one. Pi makes no side requests that TIMP would miss: it has only the model of the chat.
- **Checked:** Live in Hermes, OMP and dsh: titles go to `timp`. Pi and OpenClaw from their source and documents

### STORY-108: See proof of the last answer

- **Who:** C
- **Result:** `/timp proof`: machine, checks, cost, receipt. The last answer of this agent program. A Hermes or OpenClaw gateway shows the last one of any chat. Survives a proxy restart.
- **Checked:** Live in all five; unit tests

### STORY-109: Check the machines for free

- **Who:** C
- **Result:** `/timp verify`.
- **Checked:** Live

### STORY-110: Learn what is private and what is not

- **Who:** C
- **Result:** `skills/` and README: private, public, not covered.
- **Checked:** Asked in all five; answered from the skill. OpenClaw also gets the fact in its prompt

### STORY-111: Never get a non-private answer by surprise

- **Who:** C
- **Result:** If a check or a payment fails, the request fails. The plugin has no fallback, and its address cannot exist.
- **Checked:** Live: refusal in all five, no other model answered

### STORY-112: Set a spending limit

- **Who:** B, C
- **Result:** `/timp limit 5`. Default 1 USD in 24 hours. Applies from the next message. An answer that is on its way in another window still arrives.
- **Checked:** Live in all five; unit tests

### STORY-113: Reach the limit or run out of money, and recover

- **Who:** B
- **Result:** One sentence with the command that fixes it. The same chat continues.
- **Checked:** Live in all five (limit); empty wallet live in the unpaid run

### STORY-114: No machine is free or passes

- **Who:** B
- **Result:** The prompt is not sent. The message says to run `/timp verify`, and that says to update the plugin.
- **Checked:** Live in Pi with no machine that passes; the errors for "no machine" and "busy" in all five with a stand-in

### STORY-115: Try to chat before setup

- **Who:** A
- **Result:** The error says to run `/timp setup`.
- **Checked:** Live in all five

### STORY-116: Ask the agent for help with TIMP

- **Who:** A
- **Result:** The skill `timp-private-inference` in every agent.
- **Checked:** Live in all five

### STORY-117: Strangers in a group chat cannot reach the wallet

- **Who:** C
- **Result:** Hermes: wallet commands only on the owner's computer. OpenClaw: owner or admin only.
- **Checked:** OpenClaw refusal seen live; in Hermes the command was called as Telegram, Discord and Slack

### STORY-118: A model or a hidden instruction cannot move money by a slash command

- **Who:** C
- **Result:** Commands are typed by the user and are not tools. The skill tells the agent not to run them.
- **Checked:** Live in all five: the request to the model has no tool for `/timp`. A shell tool can still read the key file: the limit does not cover that

### STORY-119: Get unused deposits back

- **Who:** B
- **Result:** Automatic after about 2 hours, the next time TIMP runs.
- **Checked:** Live: 0.68 USDC in ended deposits returned with the next message

### STORY-120: Take all money out and leave

- **Who:** B
- **Result:** `/timp withdraw 0x...` shows a preview, `--confirm` sends. Then uninstall.
- **Checked:** Preview live; sending not tested with money

### STORY-121: Keep the wallet safe and move it

- **Who:** B, C
- **Result:** Setup prints the path of the key file and says to keep it. A new computer needs that file, with `~/.timp/wallet.db` and `~/.timp/reader.key` for deposits that are still open.
- **Checked:** Setup in a new home folder with only the key file uses that wallet

### STORY-122: Use several windows or agents with one wallet

- **Who:** B
- **Result:** Each has its own proxy and token. The limit is shared.
- **Checked:** Live: all five agents answered at the same time from one wallet

### STORY-123: Quit, and nothing keeps running

- **Who:** B
- **Result:** The proxy ends with the agent. Hermes itself keeps a background service after `/quit`, and with it the proxy, until `hermes gateway stop`. It spends nothing without a question.
- **Checked:** Live in all five

### STORY-124: Come back after a month, or update

- **Who:** B
- **Result:** Same wallet, same command. Setup updates an old verifier. Hermes needs `hermes gateway stop`.
- **Checked:** Update live in Hermes and OpenClaw; an old verifier from code

### STORY-125: Use it in a script

- **Who:** B
- **Result:** `hermes -z`, `pi -p`, `omp -p`, `openclaw agent`, `dsh headless`.
- **Checked:** Live in all five

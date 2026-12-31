// The JavaScript half of timp_bridge.py: starts the proxy on first use and runs the /timp commands.
import { spawn } from "node:child_process";
import { statSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const MODEL = "Jaython/Qwen4-35B-A3B-FP8-Uncensored";
export const CONTEXT = 131_072;
export const MAX_TOKENS = 4_000; // The most that the proxy sells for one answer.
export const COST = { input: 0.3, output: 1.2, cacheRead: 0.06, cacheWrite: 0 }; // USD per million tokens
// A closed port. A request that misses the proxy fails and never leaves this computer.
export const NOWHERE = "https://127.0.0.1:1/v1";
export const DESCRIPTION = "Private inference: setup, verify, proof, limit, withdraw, help";

// With HTTP_PROXY set, agents would send the prompt to that proxy, unencrypted, on its way to 127.0.0.1.
const direct = [...new Set([process.env.NO_PROXY, process.env.no_proxy, "127.0.0.1"])].filter(Boolean).join();
process.env.NO_PROXY = process.env.no_proxy = direct;

const BRIDGE = fileURLToPath(new URL("./timp_bridge.py", import.meta.url));
const NO_PYTHON = "TIMP needs Python 3.9 or later as `python3`.";
let running;
const children = new Set(); // Keeps the pipes open. A proxy ends when its stdin closes.

/** The local proxy of this process, as { baseUrl, apiKey }. Starts it if needed. Throws text for the user. */
export async function endpoint() {
	const mine = (running ??= start());
	const forget = () => {
		if (running === mine) running = undefined; // Another request can already have started a newer one.
	};
	try {
		const { child, answer } = await mine;
		// After a change of the limit, the old proxy finishes its answers and gets no new requests.
		if (child.exitCode === null && child.signalCode === null && String(statSync(answer.config, { bigint: true, throwIfNoEntry: false })?.mtimeNs) === answer.settings)
			return { baseUrl: answer.base_url, apiKey: answer.api_key };
	} catch (error) {
		forget();
		throw error;
	}
	forget();
	return endpoint();
}

function start() {
	return new Promise((resolve, reject) => {
		// The proxy ends when its stdin closes, so it always ends with this process.
		const child = spawn("python3", [BRIDGE, "proxy", "--owner", String(process.pid)], { stdio: ["pipe", "pipe", "ignore"] });
		children.add(child);
		let text = "";
		child.on("error", () => reject(new Error(NO_PYTHON)));
		child.on("exit", () => {
			children.delete(child);
			reject(new Error("The TIMP proxy stopped. Run `/timp`."));
		});
		child.stdout.on("data", (data) => {
			text += data;
			if (!text.includes("\n")) return;
			let answer;
			try {
				answer = JSON.parse(text.slice(0, text.indexOf("\n")));
			} catch {
				child.kill();
				return reject(new Error("The TIMP proxy did not start. Run `/timp`."));
			}
			if (answer.error) return reject(new Error(`${answer.error} ${answer.next}`));
			for (const part of [child, child.stdin, child.stdout]) part.unref?.(); // Let the harness exit. Bun has no unref on pipes.
			resolve({ child, answer });
		});
	});
}

/** Run one /timp command. `line` is what the user typed after /timp. In a terminal, `inHarness` is false. */
export function command(line = "", inHarness = true) {
	const args = line.trim().split(/\s+/).filter(Boolean);
	if (args[0] === "proof" && inHarness) args.push("--owner", String(process.pid));
	return new Promise((resolve) => {
		const child = spawn("python3", [BRIDGE, ...args], { stdio: ["ignore", "pipe", "pipe"] });
		let text = "";
		child.stdout.on("data", (data) => (text += data));
		child.stderr.on("data", (data) => (text += data));
		child.on("error", () => resolve({ ok: false, text: NO_PYTHON }));
		child.on("close", (code) => resolve({ ok: code === 0, text: text.trimEnd() }));
	});
}

const COMMANDS = {
	setup: "install the verifier, make or find your wallet",
	status: "is it ready, balance, next step",
	verify: "check the machines, free",
	proof: "who answered last, what was checked, the cost",
	limit: "show or change the most to spend in 24 hours",
	withdraw: "send your USDC to an address, preview first",
	help: "all commands",
};

/** The menu of Pi and OMP after "/timp ". */
export const complete = (prefix) =>
	Object.entries(COMMANDS).filter(([c]) => c.startsWith(prefix) && c !== prefix).map(([c, description]) => ({ value: c, label: c, description }));

const CUT_OFF = "The TIMP answer was cut off, and you may have paid for it. If you ask again, you pay for a new answer.";

/** TIMP's money errors, as one plain sentence with the thing to do. Keep the same as in hermes/route/__init__.py. */
export function explain(message = "") {
	const daily = message.match(/daily limit of (\d+) micro-USDC reached: (\d+) used/);
	if (daily) {
		const [limit, used] = daily.slice(1).map((micro) => micro / 1e6);
		const wait = message.includes("never fits") ? "" : ", or wait: what is set aside is usually free within 2 hours"; // Too large for the whole limit.
		return `TIMP limit reached: ${used.toFixed(2)} of ${limit} USD used or set aside in 24 hours. To continue, type \`/timp limit ${Math.min(1000, Math.max(5, Math.ceil(used + limit)))}\`${wait}.`;
	}
	if (message.includes("exceeds configured budget")) return "Your TIMP limit is too low for this message. Raise it with `/timp limit 5`.";
	// These errors name a job, and TIMP may already have paid for it. The words that agents take as "try again" are left out.
	if (message.includes("is busy")) return "The TIMP machine is busy. Wait a minute and ask again.";
	if (message.includes("did not sign")) return "Do not use this TIMP answer: the machine did not sign it. If you ask again, you pay for a new one.";
	if (message.includes("job 0x") || message.includes("streaming inference failed") || message.includes("internal proxy error")) return CUT_OFF;
	if (message.includes("USDC balance")) return "Your message was not sent, because the TIMP wallet has too little USDC. Run `/timp` to see how much to add, and where.";
	if (message.includes("may still be locked"))
		return "Your TIMP limit is held in deposits, for at most 2 hours. Wait, or raise it: `/timp limit` shows how.";
	if (/no (\w+ )*provider (offers|available)/.test(message))
		return "No TIMP machine can be used now, so your message was not sent. `/timp verify` shows why.";
	if (message.includes("no ETH")) return "The TIMP wallet has no ETH for network fees. Run `/timp` to see where to send some.";
	// Agents repeat a request by themselves after a broken connection. Here each request is a payment.
	const broken = /without finish_reason|stream (ended|stalled|closed)|terminated|socket|ECONN|connection (error|closed|reset|lost)|other side closed|fetch failed|network error|did not get a response|timed? ?out|premature/i;
	return broken.test(message) && !/\bTIMP\b/.test(message) ? CUT_OFF : message;
}

/** Send every event of `inner` to `outer`, both pi-ai event streams, with errors explained. */
export async function relay(inner, outer) {
	for await (let event of inner) {
		// OMP repeats a request after an empty answer, and that one is paid for too.
		if (event.type === "done" && event.reason === "stop" && !event.message.content.some((part) => part.type === "toolCall" || part.text?.trim()))
			event = { type: "error", reason: "error", error: { ...event.message, stopReason: "error", errorMessage: "TIMP sent an empty answer. If you ask again, you pay for a new one." } };
		if (event.type === "error") {
			const text = explain(event.error.errorMessage);
			// OMP decides by these fields whether to repeat a request.
			if (text !== event.error.errorMessage)
				Object.assign(event.error, { errorStatus: undefined, errorId: undefined, errorClassificationMessage: undefined });
			event.error.errorMessage = text;
		}
		outer.push(event);
	}
	outer.end();
}

import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { AssistantMessageEventStream, streamSimple } from "@oh-my-pi/pi-ai";
import { CONTEXT, COST, DESCRIPTION, MAX_TOKENS, MODEL, NOWHERE, command, complete, endpoint, relay } from "../shared/timp.mjs";

// Each request is a payment, so OMP must not repeat one by itself: not after an error, and not after an empty answer.
const ONCE = { maxHttpAttempts: 1, acceptEmptyResponse: true };

export default function (pi: ExtensionAPI) {
	pi.registerProvider("timp", {
		baseUrl: NOWHERE,
		apiKey: "local", // The real token exists only while the proxy runs.
		api: "timp", // Our own name, so that OMP calls streamSimple below.
		streamSimple: (model, context, options) => {
			const outer = new AssistantMessageEventStream();
			endpoint()
				.then(({ baseUrl, apiKey }) =>
					relay(streamSimple({ ...model, api: "openai-completions", baseUrl } as any, context, { ...options, apiKey, ...ONCE }), outer),
				)
				.catch((error) => outer.fail(error));
			return outer;
		},
		models: [{
			id: MODEL, name: "Qwen4 35B (TIMP, private)", input: ["text"], cost: COST, reasoning: true, contextWindow: CONTEXT, maxTokens: MAX_TOKENS,
			compat: { supportsStore: false, supportsDeveloperRole: false, supportsReasoningEffort: false, maxTokensField: "max_tokens" },
		}],
	});
	pi.registerCommand("timp", {
		description: DESCRIPTION,
		getArgumentCompletions: complete,
		handler: async (line, ctx) => {
			if (line.trim() === "setup") ctx.ui.notify("Setting up TIMP. The first time takes 2 to 3 minutes...", "info");
			const { text } = await command(line);
			// Shown in the chat for the user, and left out of what the model gets.
			if (ctx.hasUI) pi.sendMessage({ customType: "timp", content: `${`/timp ${line}`.trim()}\n\n${text}`, display: true, excludeFromContext: true } as any);
			else process.stderr.write(`${text}\n`);
		},
	});
}

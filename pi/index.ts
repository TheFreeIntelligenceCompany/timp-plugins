import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { createAssistantMessageEventStream } from "@earendil-works/pi-ai";
import { Text } from "@earendil-works/pi-tui";
import { openAICompletionsApi } from "@earendil-works/pi-ai/compat";
import { CONTEXT, COST, DESCRIPTION, MAX_TOKENS, MODEL, NOWHERE, command, complete, endpoint, relay } from "../shared/timp.mjs";

// Each request is a payment, so a retry setting of the user must not repeat one.
const ONCE = { maxRetries: 0 };

export default function (pi: ExtensionAPI) {
	const api = openAICompletionsApi();
	const model = {
		id: MODEL, name: "Qwen4 35B (TIMP, private)", api: "openai-completions" as const, provider: "timp", baseUrl: NOWHERE,
		input: ["text" as const], cost: COST, reasoning: true, contextWindow: CONTEXT, maxTokens: MAX_TOKENS,
		compat: { supportsStore: false, supportsDeveloperRole: false, supportsReasoningEffort: false, maxTokensField: "max_tokens" as const },
	};
	const explained = (inner: ReturnType<typeof api.stream>) => {
		const outer = createAssistantMessageEventStream();
		void relay(inner, outer);
		return outer;
	};
	pi.registerProvider({
		id: "timp",
		name: "TIMP (private)",
		auth: {
			apiKey: {
				name: "TIMP wallet",
				check: async () => ({ type: "api_key" as const, source: "TIMP wallet" }), // Listing models starts nothing.
				resolve: async () => ({ auth: await endpoint(), source: "TIMP wallet" }), // Pi calls this for every request.
			},
		},
		getModels: () => [model],
		stream: (m, context, options) => explained(api.stream(m, context, { ...options, ...ONCE })),
		streamSimple: (m, context, options) => explained(api.streamSimple(m, context, { ...options, ...ONCE })),
	});

	// Pi does not show the command that you typed, so the first line does.
	pi.registerEntryRenderer<{ line: string; text: string }>("timp", (entry, _, theme) =>
		new Text(`${theme.fg("dim", `/timp ${entry.data?.line ?? ""}`.trim())}\n${entry.data?.text ?? ""}`, 1, 0));
	pi.registerCommand("timp", {
		description: DESCRIPTION,
		getArgumentCompletions: complete,
		handler: async (line, ctx) => {
			if (line.trim() === "setup") ctx.ui.notify("Setting up TIMP. The first time takes 2 to 3 minutes...", "info");
			const result = await command(line);
			// An entry stays in the chat and is not sent to the model. A notification disappears with the next one.
			if (ctx.mode === "tui") pi.appendEntry("timp", { line, text: result.text });
			else if (ctx.hasUI) ctx.ui.notify(result.text, result.ok ? "info" : "warning");
			else process.stderr.write(`${result.text}\n`);
		},
	});
}

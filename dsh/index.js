import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { CONTEXT, DESCRIPTION, MAX_TOKENS, MODEL, NOWHERE, command, endpoint, explain } from "../shared/timp.mjs";

export const name = "timp";
export const inject = ["piAiProviders", "commands", "skills"];

const route = {
	api: "openai-completions",
	baseURL: NOWHERE,
	displayName: "TIMP (private)",
	headers: { authorization: "Bearer local" }, // The real token exists only while the proxy runs.
	models: [{
		id: MODEL, name: "Qwen4 35B (TIMP, private)", contextWindow: CONTEXT, maxTokens: MAX_TOKENS, input: ["text"], reasoningEfforts: false,
		compat: { supportsStore: false, supportsDeveloperRole: false, supportsReasoningEffort: false, maxTokensField: "max_tokens" },
	}],
	streamIdleTimeoutMs: 600_000,
	retryPolicy: { mode: "normal", maxRetries: 0 }, // Each request is a payment, so only the user repeats one.
};

export function apply(ctx) {
	const registration = ctx.piAiProviders.register("timp", route);
	let current; // The address that dsh has now.
	ctx.on("llm/stream", async function* (options, next) {
		if (options.provider !== "timp") return yield* next();
		const before = current;
		const { baseUrl, apiKey } = await endpoint();
		if (before !== baseUrl) {
			// dsh chose the address before it called us. Now that the proxy runs, start this call again.
			current = baseUrl;
			registration.replace({ ...route, baseURL: baseUrl, headers: { authorization: `Bearer ${apiKey}` } });
			return yield* this.stream(options);
		}
		for await (const chunk of next()) {
			const failure = chunk.type === "finish" && chunk.reason?.failure;
			const message = failure && explain(failure.message);
			// For the code QUOTA, dsh shows "Request quota exhausted" in place of our sentence.
			const code = /\bTIMP\b/.test(message) ? "TIMP" : failure?.code;
			yield failure ? { ...chunk, reason: { ...chunk.reason, failure: { ...failure, code, message } } } : chunk;
		}
	});
	ctx.commands.register({
		name: "timp",
		description: DESCRIPTION,
		input: { hint: "setup | verify | proof | limit | withdraw | help" },
		handler: async ({ rawInput }) => {
			const { ok, text } = await command(rawInput);
			return { kind: ok ? "success" : "error", text };
		},
	});
	const path = fileURLToPath(new URL("../skills/timp-private-inference/SKILL.md", import.meta.url));
	const [, head, content] = readFileSync(path, "utf8").split(/^---$/m);
	ctx.skills.register({ name: "timp-private-inference", source: "runtime", description: head.match(/^description: (.*)$/m)[1], content: content.trim(), path });
}

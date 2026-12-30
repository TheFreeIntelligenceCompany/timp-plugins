import { CONTEXT, COST, MAX_TOKENS, MODEL, NOWHERE, endpoint, explain } from "../shared/timp.mjs";

const model = {
	id: MODEL, name: "Qwen4 35B (TIMP, private)", input: ["text"], cost: COST, reasoning: true, contextWindow: CONTEXT, maxTokens: MAX_TOKENS,
	compat: { supportsStore: false, supportsDeveloperRole: false, supportsReasoningEffort: false, maxTokensField: "max_tokens" },
};

export default {
	id: "timp",
	label: "TIMP (private)",
	auth: [],
	authScope: "plugin", // The credential is the TIMP wallet. OpenClaw then never looks for an API key.
	resolveSyntheticAuth: () => ({ apiKey: "timp-local", source: "TIMP wallet", mode: "api-key" }),
	catalog: {
		order: "simple",
		run: async () => ({
			provider: {
				baseUrl: NOWHERE, apiKey: "timp-local", api: "openai-completions", timeoutSeconds: 600,
				models: [model],
			},
		}),
	},
	resolveDynamicModel: ({ modelId }) =>
		modelId === MODEL ? { ...model, provider: "timp", api: "openai-completions", baseUrl: NOWHERE } : undefined,
	// OpenClaw calls this before each request. The proxy starts with the first one.
	prepareRuntimeAuthV2: () => endpoint(),
	formatUserFacingError: ({ errorMessage }) => {
		const text = explain(errorMessage);
		return text === errorMessage ? undefined : text; // Undefined keeps OpenClaw's own wording.
	},
};

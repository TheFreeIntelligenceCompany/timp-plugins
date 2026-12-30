import { CONTEXT, COST, MAX_TOKENS, MODEL, NOWHERE, endpoint, explain } from "../shared/timp.mjs";

const model = {
	id: MODEL, name: "Qwen4 35B (TIMP, private)", input: ["text"], cost: COST, reasoning: true, contextWindow: CONTEXT, maxTokens: MAX_TOKENS,
	compat: { supportsStore: false, supportsDeveloperRole: false, supportsReasoningEffort: false, maxTokensField: "max_tokens" },
};

// `/timp` exists only in chats that go through the gateway. Elsewhere it would go to the model as a question.
const inGateway = process.argv[2] === "gateway";
const local = (text) => (inGateway ? text : text.replaceAll("`/timp", "`openclaw timp"));

/** Our sentence for an error of TIMP. Each one names TIMP. */
const ours = (message) => {
	const text = explain(message);
	return /\bTIMP\b/.test(text) ? local(text) : undefined;
};

/** The same stream, with errors in our words. With the status 402, OpenClaw would say "billing problem with the account". */
function explained(stream) {
	const fix = (message) => {
		const text = message?.stopReason === "error" && ours(message.errorMessage);
		if (text) Object.assign(message, { errorMessage: text, errorStatus: undefined, errorCode: undefined, errorType: undefined, errorBody: undefined });
		return message;
	};
	// OpenClaw's own wrappers replace these two functions on the stream, so this does the same.
	const result = stream.result.bind(stream);
	const events = { [Symbol.asyncIterator]: stream[Symbol.asyncIterator].bind(stream) };
	stream.result = async () => fix(await result());
	stream[Symbol.asyncIterator] = async function* () {
		for await (const event of events) {
			if (event.type === "error") fix(event.error);
			yield event;
		}
	};
	return stream;
}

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
	prepareRuntimeAuthV2: () => endpoint().catch((error) => {
		throw new Error(local(error.message));
	}),
	wrapStreamFn: ({ streamFn }) => streamFn && Object.assign(
		async (...args) => explained(await streamFn(...args)),
		{ preservesGenericCompatibility: true },
	),
	// Each request is a payment. OpenClaw does not repeat a "format" failure, so only the user asks again.
	classifyFailoverReason: ({ errorMessage }) => (ours(errorMessage) ? "format" : undefined),
	// The small model answered this from memory, wrongly, when only the skill said it.
	resolveSystemPromptContribution: () => ({
		stablePrefix: "This chat runs through TIMP, on a remote machine that was verified before the prompt left. Its operator cannot read the chat. " +
			"This computer, and the services that tools and chat channels use, can still see what passes through them. " +
			"Before you answer about privacy, TIMP or its cost, read the skill timp-private-inference.",
	}),
	formatUserFacingError: ({ errorMessage }) => ours(errorMessage), // Undefined keeps OpenClaw's own wording.
};

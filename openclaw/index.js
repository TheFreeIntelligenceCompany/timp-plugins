import { definePluginEntry } from "openclaw/plugin-sdk/plugin-entry";
import { DESCRIPTION, command } from "../shared/timp.mjs";
import provider from "./provider.js";

export default definePluginEntry({
	id: "timp",
	name: "TIMP",
	description: "Private inference: a model whose operator cannot read your chat.",
	register(api) {
		api.registerProvider(provider);
		// `openclaw timp ...` works in a terminal, without the Gateway.
		api.registerCli(({ program }) => {
			program.command("timp [args...]").description(DESCRIPTION).allowUnknownOption().action(async (args) => {
				process.env.TIMP_COMMAND = "openclaw timp";
				const { ok, text } = await command(args.join(" "), false);
				console.log(text);
				process.exitCode = ok ? 0 : 1;
			});
		}, { descriptors: [{ name: "timp", description: DESCRIPTION, hasSubcommands: false }] });
		api.registerCommand({
			name: "timp",
			description: DESCRIPTION,
			acceptsArgs: true,
			requireAuth: true,
			requiredScopes: ["operator.admin"], // The wallet belongs to the owner. OpenClaw refuses everyone else in a chat.
			// A messaging account can be taken over, so a chat cannot send the money away.
			handler: async ({ args }) => ({
				text: /(^|\s)withdraw(\s|$)/.test(args ?? "") ? `In a terminal, run: openclaw timp withdraw ${args.match(/\b0x[0-9a-fA-F]{40}\b/)?.[0] ?? "0x..."}` : (await command(args)).text,
			}),
		});
	},
});

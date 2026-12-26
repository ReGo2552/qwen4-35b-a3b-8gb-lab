import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readFileSync } from "node:fs";

export default function (pi: ExtensionAPI) {
  const path = process.env.QWEN_DAY_CONFIG;
  if (!path) throw new Error("Run qwen-day or qwen-day-lora first.");
  const config = JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
  const base = config.models[0];
  const provider = "qwen-day";
  pi.registerProvider(provider, {
    name: "Basalt Windows",
    baseUrl: `http://127.0.0.1:${config.server.port}/v1`,
    apiKey: "basalt-local",
    api: "openai-completions",
    models: config.models.map(({ alias, adapter }: { alias: string; adapter?: string }) => ({
      type: "chat",
      id: alias,
      name: adapter ? "Qwen4 + OpenUncensored" : "Qwen4 base",
      input: base.vision === "dynamic" ? ["text", "image"] : ["text"],
      reasoning: true,
      contextWindow: base["max-context"],
      maxTokens: 16384,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      compat: { supportsDeveloperRole: false, supportsReasoningEffort: true }
    }))
  });
  pi.registerCommand("day", {
    description: "Switch Basalt model with /day base or /day open",
    handler: async (args, ctx) => {
      const mode = args.trim().toLowerCase();
      const id = mode === "base" ? "qwen4-local" : mode === "open" ? "qwen4-open" : "";
      if (!id) {
        ctx.ui.notify(`${ctx.model?.id}   /day base   /day open`, "info");
        return;
      }
      const model = ctx.modelRegistry.find(provider, id);
      if (!model || !(await pi.setModel(model))) {
        ctx.ui.notify(`Unavailable in current profile: ${id}`, "error");
        return;
      }
      ctx.ui.notify(id, "info");
    }
  });
  pi.on("before_provider_request", (event, ctx) => {
    if (ctx.model?.provider !== provider) return;
    // The local fork extension may add a legacy LoRA field. Upstream selects by model.
    const body = { ...(event.payload as Record<string, unknown>), model: ctx.model.id };
    delete (body as Record<string, unknown>).lora;
    if (pi.getThinkingLevel() === "off") {
      return { ...body, enable_thinking: false };
    }
    return body;
  });
}

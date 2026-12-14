import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  let overrideLora: string | undefined = process.env.BASALT_LORA?.trim() || undefined;
  let lastSelected: string | undefined;

  pi.registerCommand("lora", {
    description: "Set or clear Basalt runtime LoRA adapter (e.g. /lora OpenUncensored, /lora nchapman, /lora off)",
    handler: async (args, ctx) => {
      const value = (args || "").trim();
      if (!value) {
        ctx.ui.notify(`Current /lora override: ${overrideLora ?? "off (uses @Adapter suffix in model ID if present)"}`, "info");
        return;
      }
      if (value === "off" || value === "none" || value === "base") {
        overrideLora = undefined;
        ctx.ui.setStatus("basalt-lora", undefined);
        ctx.ui.notify("Basalt LoRA override cleared", "info");
        return;
      }
      overrideLora = value;
      ctx.ui.setStatus("basalt-lora", `lora: ${overrideLora}`);
      ctx.ui.notify(`Basalt LoRA set to "${overrideLora}"`, "info");
    },
  });

  pi.on("before_provider_request", (event) => {
    const payload = event.payload as Record<string, unknown> | undefined;
    if (!payload || typeof payload.model !== "string") return;

    const rawModel = payload.model;
    const atIdx = rawModel.indexOf("@");
    let model = rawModel;
    let adapter = overrideLora;

    if (atIdx > 0) {
      model = rawModel.slice(0, atIdx);
      if (!adapter) adapter = rawModel.slice(atIdx + 1).trim() || undefined;
    }

    lastSelected = adapter;
    if (!adapter && model === rawModel) return;

    const next: Record<string, unknown> = { ...payload, model };
    if (adapter) next.lora = adapter;
    return next;
  });

  pi.on("after_provider_response", (event, ctx) => {
    const gen = event.headers?.["x-lora-generation"];
    if (gen) {
      ctx.ui.setStatus("basalt-lora", `lora: ${lastSelected ?? "active"} (gen=${gen})`);
    } else if (lastSelected && event.status >= 200 && event.status < 300) {
      ctx.ui.setStatus("basalt-lora", `lora: ${lastSelected} (NO X-LoRA-Generation!)`);
    } else if (!lastSelected) {
      ctx.ui.setStatus("basalt-lora", undefined);
    }
  });
}

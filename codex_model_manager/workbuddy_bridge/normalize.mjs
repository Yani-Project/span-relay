export const CLIENT_TOOL_TYPES = new Set([
  "function",
  "custom",
  "namespace",
]);

export function prepareRoutedRequest(body, modelId) {
  const routed = { ...body, model: modelId };
  if (!Array.isArray(routed.tools)) return routed;
  const unsupported = routed.tools.filter(
    (tool) => !tool || !CLIENT_TOOL_TYPES.has(tool.type)
  );
  if (!unsupported.length) return routed;
  if (
    routed.tool_choice &&
    typeof routed.tool_choice === "object" &&
    !CLIENT_TOOL_TYPES.has(routed.tool_choice.type)
  ) {
    const error = new Error(
      "This WorkBuddy model does not support server-hosted tools such as web_search; use a client or MCP tool instead"
    );
    error.code = "unsupported_tool_choice";
    throw error;
  }
  routed.tools = routed.tools.filter(
    (tool) => tool && CLIENT_TOOL_TYPES.has(tool.type)
  );
  const types = [
    ...new Set(
      unsupported
        .map((tool) => tool && tool.type)
        .filter((value) => typeof value === "string" && value)
    ),
  ];
  const webSearch =
    types.includes("web_search") ||
    types.includes("web_search_preview");
  const otherTypes = types.filter(
    (type) => type !== "web_search" && type !== "web_search_preview"
  );
  const notes = [];
  if (webSearch) {
    notes.push(
      "OpenAI-hosted server-side web_search is unavailable on this WorkBuddy route. Use a client or MCP search tool if supplied. Never claim to have performed an unavailable search."
    );
  }
  if (otherTypes.length) {
    notes.push(
      `Server-hosted tools are unavailable on this WorkBuddy route: ${otherTypes.join(", ")}. Use client or MCP tools if supplied.`
    );
  }
  if (notes.length) {
    const capability = "Provider capabilities: " + notes.join(" ");
    if (
      typeof routed.instructions === "string" &&
      routed.instructions.trim()
    ) {
      routed.instructions += "\n\n" + capability;
    } else if (Array.isArray(routed.instructions)) {
      routed.instructions = [
        ...routed.instructions,
        { type: "input_text", text: capability },
      ];
    } else {
      routed.instructions = capability;
    }
  }
  if (
    routed.tools.length === 0 &&
    routed.tool_choice === "required"
  ) {
    delete routed.tool_choice;
  }
  return routed;
}

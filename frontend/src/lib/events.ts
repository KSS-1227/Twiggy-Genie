export type EventFrame = { id: string; event: string; data: unknown };
export async function readEvents(
  body: ReadableStream<Uint8Array>,
  receive: (frame: EventFrame) => void,
) {
  const reader = body.getReader(),
    decoder = new TextDecoder(),
    seen = new Set<string>();
  let buf = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buf += decoder.decode(value, { stream: !done });
      let match;
      while ((match = /\r?\n\r?\n/.exec(buf))) {
        const block = buf.slice(0, match.index);
        buf = buf.slice(match.index + match[0].length);
        const lines = block.split(/\r?\n/);
        const field = (k: string) =>
          lines
            .filter((l) => l.startsWith(k + ":"))
            .map((l) => l.slice(k.length + 1).replace(/^ /, ""))
            .join("\n");
        const data = field("data"),
          id = field("id");
        if (!data || seen.has(id)) continue;
        seen.add(id);
        receive({ id, event: field("event"), data: JSON.parse(data) });
      }
      if (done) break;
    }
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
}
export const labels: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Checking available dishes",
  add_to_cart: "Adding to your cart",
  preview_order: "Verifying your order",
  place_order: "Placing your order",
  track_order: "Checking delivery status",
};

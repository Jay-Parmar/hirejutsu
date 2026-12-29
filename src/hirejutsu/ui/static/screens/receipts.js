import { card, h, outside } from "../parts.js";

export function receipts(items) {
  if (!items?.length) return null;
  const attempts = items.slice().reverse().map((item, index) => {
    const files = Object.entries(item.attachments);
    const label = item.confirmed ? "Documents confirmed" : files.length ? "Planned only" : "No documents recorded";
    return h("details", { open: index === 0 },
      h("summary", {}, `Attempt ${item.attempt} · ${item.at} · ${label}`),
      h("dl", { class: "details" },
        item.channel && [h("dt", {}, "Source"), h("dd", {}, item.channel)],
        item.url !== "#" && [h("dt", {}, "Posting"), h("dd", {}, outside(item.url, item.url))],
        files.map(([kind, file]) => [
          h("dt", {}, kind === "resume" ? "Resume" : "Cover letter"),
          h("dd", {}, file.name, h("br"), h("small", {}, "SHA-256 ", file.sha256)),
        ]),
      ),
    );
  });
  return h("div", { class: "wide" }, card("Application receipts", attempts));
}

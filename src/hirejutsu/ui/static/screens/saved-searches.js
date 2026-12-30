// A saved search follows new discoveries until the user marks the matches seen.
import { get, post } from "../api.js";
import { ask, button, fill, h, toast } from "../parts.js";

const endpoint = "/api/jobs/searches";

function address(id, through = 0) {
  const path = `#/jobs?scope=all&view=${id}`;
  return through ? `${path}&fresh=1&through=${through}` : path;
}

export function savedFilters(searches, filter) {
  const element = h("section", { class: "saved-searches", "aria-label": "Saved filters" });
  const changed = () => window.dispatchEvent(new Event("saved-searches"));

  async function save() {
    const name = await ask({
      title: "Save search", field: "Name", value: filter.q.slice(0, 60), confirm: "Save",
      text: "Keep these filters and count matching jobs discovered from now on. Alerts stay on this device.",
    });
    if (name === null || !element.isConnected) return;
    const { id } = await post(endpoint, { name, ...filter });
    toast("Search saved");
    if (element.isConnected) location.hash = address(id);
  }

  async function remove(item) {
    const sure = await ask({ title: "Remove search?", confirm: "Remove",
      text: `Remove “${item.name}” and its alerts? All jobs and their statuses stay in place.` });
    if (!sure || !element.isConnected) return;
    await post(`${endpoint}/${item.id}/remove`);
    changed();
    if (element.isConnected) location.replace("#/jobs?scope=all");
  }

  async function seen(item) {
    await post(`${endpoint}/${item.id}/seen`, { through: item.through });
    changed();
    toast(item.new === 1 ? "1 match marked seen" : `${item.new} matches marked seen`);
    if (element.isConnected) location.replace(address(item.id));
  }

  function draw() {
    const item = searches.find((entry) => entry.id === filter.view);
    const updates = searches.filter((entry) => entry.new);
    if (!filter.scope) {
      fill(element, updates.length > 0 && h("strong", {}, "New matches"),
        updates.map((entry) => h("a", { href: address(entry.id, entry.through) }, entry.name, h("span", {}, entry.new))));
      return;
    }
    const title = updates.length ? `Saved searches · ${updates.length} updated` : "Saved searches";
    const select = h("select", { "aria-label": "Choose saved filters",
      onChange: (event) => { location.hash = event.target.value ? address(event.target.value) : "#/jobs?scope=all"; } },
      h("option", { value: "" }, title),
      searches.map((entry) => h("option", { value: entry.id, selected: entry.id === filter.view },
        entry.name, entry.new ? ` · ${entry.new} new` : "")));
    fill(element, searches.length > 0 && select,
      !item && button("Save search", save, { icon: "search" }),
      item && !filter.fresh && (item.new
        ? h("a", { href: address(item.id, item.through) }, `View ${item.new} new`)
        : h("span", {}, "No new matches")),
      item && filter.fresh && h("a", { href: address(item.id) }, "All matches"),
      item && filter.fresh && item.new > 0 && button("Mark all seen", () => seen(item), { icon: "check" }),
      item && button("Remove search", () => remove(item), { kind: "remove-search" }));
  }

  async function update() {
    // Keep the mark-seen boundary tied to the new matches on screen.
    if (filter.fresh) return;
    const data = await get(endpoint);
    if (element.isConnected) {
      searches = data.searches;
      draw();
    }
  }

  draw();
  window.addEventListener("focus", update);
  return { element, reset: draw, stop: () => window.removeEventListener("focus", update) };
}

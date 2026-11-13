// Companies: the career pages hirejutsu reads, built-in and your own, as hirejutsu companies lists them, with a
// filter and a search.
import { get } from "../api.js";
import { badge, empty, fill, h, head, keys, outside, table } from "../parts.js";

export async function show(root, { query }) {
  // What the list shows: the companies of one ATS or your own ones, and a search. The address keeps both, so Back
  // shows the same list.
  const filter = { show: query.get("show") || "", q: query.get("q") || "" };
  const data = await get("/api/companies");
  const choice = h("select", { "aria-label": "Show" }, options(data));
  choice.value = filter.show;
  // An ATS the address names that has no companies now shows them all.
  filter.show = choice.value;
  const search = h("input", { type: "search", "aria-label": "Search", placeholder: "Search name or board" });
  search.value = filter.q;
  const count = h("span", {});
  const list = h("div", { class: "companies" });
  const refresh = () => {
    Object.assign(filter, { show: choice.value, q: search.value.trim() });
    const wanted = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
    history.replaceState(null, "", wanted.size ? `#/companies?${wanted}` : "#/companies");
    showCompanies(data, filter, count, list);
  };
  choice.addEventListener("change", refresh);
  search.addEventListener("input", refresh);
  fill(root, head("Companies", count), h("div", { class: "toolbar" }, choice, search), list);
  showCompanies(data, filter, count, list);
  return keys({ "/": () => search.focus() });
}

// The choices of the filter: every company, your own ones, or those of one ATS, each with how many there are.
function options(data) {
  const counted = (wanted) => data.companies.filter(wanted).length;
  const atses = data.atses
    .map(([ats, name]) => [ats, name, counted((company) => company.ats === ats)])
    .filter(([, , number]) => number > 0)
    .map(([ats, name, number]) => h("option", { value: ats }, `${name} (${number})`));
  return [
    h("option", { value: "" }, `All companies (${data.companies.length})`),
    h("option", { value: "yours" }, `Yours (${counted((company) => company.own)})`),
    ...atses,
  ];
}

function showCompanies(data, filter, count, list) {
  const names = new Map(data.atses);
  const columns = [
    ["Company", (company) => (company.own ? [company.name, " ", badge("yours")] : company.name)],
    ["ATS", (company) => names.get(company.ats), "short"],
    // A board opens its careers page in your own browser, to see for yourself what it lists.
    ["Board", (company) => (company.page === "#" ? company.board : outside(company.page, company.board))],
  ];
  const shown = matching(data.companies, filter);
  count.textContent = shown.length === 1 ? "1 company" : `${shown.length} companies`;
  if (shown.length) {
    fill(list, table(columns, shown), h("p", { class: "keys" }, h("span", {}, h("kbd", {}, "/"), " search")));
  } else {
    fill(list, empty("No companies match", "Try another choice or search."));
  }
}

// The companies the filter and the search leave, as companies list finds them with --ats and --search.
function matching(companies, filter) {
  const text = filter.q.toLowerCase();
  return companies.filter((company) => {
    const kind = !filter.show || (filter.show === "yours" ? company.own : company.ats === filter.show);
    return kind && (company.name.toLowerCase().includes(text) || company.board.toLowerCase().includes(text));
  });
}

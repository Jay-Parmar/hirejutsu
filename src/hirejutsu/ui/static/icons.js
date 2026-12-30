// Line icons for the navigation and a few buttons, drawn on a 24 by 24 grid, and the brushed ring that is the
// app's mark and shows a score.

// What each icon is drawn with.
const ICONS = {
  pipeline: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v16M3 10h6M9 14h6M15 8h6"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>',
  arrow: '<path d="M4 12h16m-7-7 7 7-7 7"/>',
  pin: '<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.6"/>',
  pay: '<rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M6 12h.1m11.8 0h.1"/>',
  today: '<circle cx="12" cy="12" r="4"/>'
    + '<path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5"/>'
    + '<path d="M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
  jobs: '<rect x="3" y="7" width="18" height="13" rx="2.5"/>'
    + '<path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18"/>',
  people: '<circle cx="9" cy="8.5" r="3.5"/>'
    + '<path d="M2.5 20c.7-3.5 3.3-5.8 6.5-5.8s5.8 2.3 6.5 5.8"/>'
    + '<path d="M15.5 5.2a3.5 3.5 0 0 1 0 6.6M17.5 14.6c2 .8 3.4 2.8 4 5.4"/>',
  followups: '<path d="M9 14.5 4 9.5l5-5"/><path d="M4 9.5h9.5a6.5 6.5 0 0 1 6.5 6.5v4"/>',
  run: '<circle cx="12" cy="12" r="9"/><path d="M10 8.6v6.8l5.6-3.4z"/>',
  schedule: '<rect x="3" y="5" width="18" height="16" rx="2.5"/><path d="M3 10h18M8 3v4M16 3v4M8 14.5h3"/>',
  companies: '<path d="M4 21V5.5A2.5 2.5 0 0 1 6.5 3h7A2.5 2.5 0 0 1 16 5.5V21M2 21h20"/>'
    + '<path d="M16 9h2.5a1.5 1.5 0 0 1 1.5 1.5V21M8 7.5h4M8 11.5h4M8 15.5h4"/>',
  insights: '<path d="M3 20.5h18M6 17v-5M11 17V6M16 17v-8"/>',
  settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/>'
    + '<circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  details: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="9" cy="11" r="2.5"/>'
    + '<path d="M5.5 16.5c.6-1.7 1.9-2.8 3.5-2.8s2.9 1.1 3.5 2.8M15 10h3M15 13.5h3"/>',
  health: '<path d="M3 12h4l2.5-6.5 4 13 2.5-6.5H21"/>',
  setup: '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="5"/>',
  quit: '<path d="M12 3v8"/><path d="M6.3 6.6a8 8 0 1 0 11.4 0"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  later: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
  skip: '<path d="m7 7 10 10M17 7 7 17"/>',
  tailor: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h4M14 3l5 5M14 3v5h5M8.5 12.5h5M8.5 16h2"/>'
    + '<path d="m14.5 21 .6-2.6 4.7-4.7a1.4 1.4 0 0 1 2 2l-4.7 4.7z"/>',
  fill: '<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M8 8h8M8 12h8M8 16h4"/>',
  prep: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5zM4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/>'
    + '<path d="M9 8h7"/>',
};

// An icon by its name, for an element that also has a text of its own, so the icon itself is left unread.
export function icon(name) {
  return made(`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`);
}

// How many rings the page has had, so each has a mask of its own.
let rings = 0;

// The ring a brush draws in one stroke, open at the top left: heavy where the brush lands and thinning to its
// tail. value from 0 to 1 says how far round it goes, as for a score. The ghost of the whole stroke stays behind
// it, so a short stroke still reads as part of a ring.
export function enso(value, { size = 48 } = {}) {
  const share = Math.max(0, Math.min(value, 1));
  const id = `reveal-${++rings}`;
  const ring = made(
    `<svg class="enso" viewBox="0 0 48 48" aria-hidden="true">
       <mask id="${id}"><path class="reveal" pathLength="1"/></mask>
       <path class="ghost"/><path class="ink" mask="url(#${id})"/></svg>`,
  );
  ring.setAttribute("width", size);
  ring.setAttribute("height", size);
  ring.querySelector(".ghost").setAttribute("d", line(1));
  if (share > 0) {
    ring.querySelector(".reveal").setAttribute("d", line(share));
    ring.querySelector(".ink").setAttribute("d", stroke(share));
  } else {
    ring.querySelector(".ink").remove();
  }
  return ring;
}

// Where the stroke is a share of the way round its 330 degrees, from its start at the top left.
function angle(share) {
  return ((-115 + 330 * share) * Math.PI) / 180;
}

// The middle of the stroke: a circle, with a little of the hand's wobble in it.
function radius(t) {
  return 18 + 0.55 * Math.sin(t * Math.PI * 2.3);
}

function point(a, r) {
  return `${(24 + r * Math.cos(a)).toFixed(2)} ${(24 + r * Math.sin(a)).toFixed(2)}`;
}

// The line along the middle of a stroke that goes a share of the way round.
function line(share) {
  return `M ${point(angle(0), 18)} A 18 18 0 ${share * 330 > 180 ? 1 : 0} 1 ${point(angle(share), 18)}`;
}

// The outline of the brush stroke: out along one edge and back along the other, with round ends.
function stroke(share) {
  const steps = Math.max(8, Math.round(48 * share));
  const outer = [];
  const inner = [];
  for (let step = 0; step <= steps; step += 1) {
    const t = step / steps;
    const a = angle(share * t);
    const half = (2.5 + 3.1 * (1 - t) ** 0.8) / 2;
    outer.push(point(a, radius(t) + half));
    inner.push(point(a, radius(t) - half));
  }
  const first = (2.5 + 3.1) / 2;
  return `M ${outer.join(" L ")} A 1.25 1.25 0 0 1 ${inner.at(-1)} L ${inner.reverse().join(" L ")} `
    + `A ${first} ${first} 0 0 1 ${outer[0]} Z`;
}

// An element from markup of the app's own, never from text that came from elsewhere.
function made(markup) {
  const template = document.createElement("template");
  template.innerHTML = markup.trim();
  return template.content.firstElementChild;
}

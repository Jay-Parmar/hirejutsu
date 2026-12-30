export const STATES = {
  changed: "Plan changed",
  unsupported: "Unsupported",
  assisted: "Assisted fill",
  unprepared: "Not prepared",
  prepared: "Prepared",
  filling: "Filling",
  needs_input: "Needs input",
  needs_user: "Needs your attention",
  blocked: "Blocked",
  ready_for_review: "Ready for review",
};

export const STAGES = [
  ["prepare", "To prepare"],
  ["fill", "To fill"],
  ["attention", "Needs attention"],
  ["changed", "Changed"],
  ["review", "To review"],
  ["manual", "Manual"],
];

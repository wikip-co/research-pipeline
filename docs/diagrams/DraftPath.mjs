export const state = ({stage}) => ({
  "start": "Resolve source",
  "no": "Hold for review",
  "yes": "Verify identity",
  "work": "Inspect evidence",
  "check": "Validate plan",
  "done": "Return candidate",
  "failed": "Check unsuccessful"
})[stage];
export const group = ({stage}) => stage === "done" ? "Complete" :
  ["no","failed"].includes(stage) ? "Other path" : "In progress";
export const colors = {"In progress":"blue","Other path":"orange",Complete:"teal"};
export const step = (action, from, to) => ({
  Conflict: "Conflicting evidence",
  Gate: to.verifiedSource ? "verifiedSource" : "otherwise",
  Work: "proceed", Check: "check result",
  Finish: to.checked ? "pass" : "fail", Stop: "end",
})[action];

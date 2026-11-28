"use strict";

const byId = (id) => document.getElementById(id);
const tabs = [...document.querySelectorAll('[role="tab"]')];
const method = byId("method");

function openMethodFromLink() {
  if (location.hash === "#method") method.open = true;
}

document.querySelector('nav a[href="#method"]').addEventListener("click", () => {
  method.open = true;
});
window.addEventListener("hashchange", openMethodFromLink);
openMethodFromLink();

function selectTab(selected) {
  for (const tab of tabs) {
    const active = tab === selected;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    const panel = byId(tab.getAttribute("aria-controls"));
    panel.hidden = !active;
    panel.classList.toggle("active", active);
  }
}

for (const [index, tab] of tabs.entries()) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    const next = {
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      ArrowRight: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    selectTab(tabs[next]);
    tabs[next].focus();
  });
}

const primary = pipelineEvidence.primary;
const repairButton = byId("p-fix");
const repairFinding = byId("p-finding");
const routeLabel = (prediction) => prediction.recommend_automation ? "Automatic handling" : "Human review";
const initialErrors = primary.errors.observed;
const repairedErrors = primary.errors.restored;
let restored = false;

byId("p-message").textContent = `“${primary.message}”`;
byId("p-finding-summary").textContent =
  `The defect made ${primary.invalid_issue_ids} valid labels unusable. Restoring the original preprocessing recovered all ${primary.routes_restored} changed recommendations and reduced total errors by ${initialErrors - repairedErrors}.`;

function renderRepair() {
  const ticket = primary.ticket[restored ? "restored" : "candidate"];
  const errors = restored ? repairedErrors : initialErrors;
  byId("p-feature").textContent = ticket.feature_issue_id;
  byId("p-feature-note").textContent = restored ? "Recognized issue ID" : "The routing model does not recognize this format";
  byId("p-feature-icon").textContent = restored ? "✓" : "!";
  byId("p-feature-icon").className = restored ? "stateicon good" : "stateicon bad";
  byId("p-route").textContent = routeLabel(ticket);
  byId("p-route-pill").textContent = restored ? "Original route" : "Changed route";
  byId("p-route-pill").classList.toggle("good", restored);
  byId("p-result-count").textContent = errors;
  byId("p-result-total").textContent = `/ ${primary.tickets}`;
  byId("p-result").className = restored ? "resultnum safe" : "resultnum danger";
  byId("p-result-label").textContent = restored ? "Original preprocessing restored" : "With defective preprocessing";
  byId("p-bar").style.width = `${errors / primary.tickets * 100}%`;
  byId("p-bar").classList.toggle("restored", restored);
  repairButton.textContent = restored ? "Reintroduce the defect" : "Restore original preprocessing";
  repairButton.classList.toggle("secondary", restored);
  if (restored) repairFinding.hidden = false;
  byId("p-fixed-caption").textContent = restored
    ? `${primary.routes_restored} routes recovered and ${initialErrors - repairedErrors} fewer errors.`
    : "Try the restoration to see what changes.";
}

repairButton.addEventListener("click", () => {
  restored = !restored;
  renderRepair();
});
renderRepair();

const scenarioLabels = [
  "Preprocessing with an LLM decoy", "LLM changes only", "Both stages changed",
  "Different labels, same routes", "Missing replay", "Two overlapping failures",
];
const findings = {
  preprocessing_supported: "Only preprocessing changed routing recommendations.",
  extraction_supported: "Only the LLM change affected routing recommendations.",
  both_supported: "Both stages affected routing. Check each comparison to see how errors changed.",
  no_routing_cause_supported: "The changes had no observed effect on routing.",
  inconclusive: "The LLM restoration replay is missing, so the diagnosis is inconclusive.",
};
const llmControl = byId("s-llm");
const prepControl = byId("s-prep");

function makeComparison(label, value) {
  const cell = document.createElement("span");
  const name = document.createElement("div");
  const result = document.createElement("strong");
  name.textContent = label;
  result.textContent = value ?? "Unavailable";
  cell.append(name, result);
  return cell;
}

const scenarioButtons = pipelineEvidence.cases.map((_, index) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "scenario-btn";
  button.textContent = scenarioLabels[index];
  button.addEventListener("click", () => {
    selectedScenario = index;
    llmControl.checked = false;
    prepControl.checked = false;
    renderScenario();
  });
  return button;
});
let selectedScenario = 0;
byId("scenarios").append(...scenarioButtons);

function renderScenario() {
  const scenario = pipelineEvidence.cases[selectedScenario];
  llmControl.disabled = !Object.hasOwn(scenario.errors, "restore_extraction");
  const phase = llmControl.checked && prepControl.checked ? "reference"
    : llmControl.checked ? "restore_extraction" : prepControl.checked ? "restore_preprocessing" : "incident";
  const errors = scenario.errors[phase];
  const delta = errors - scenario.errors.incident;
  byId("scenario-title").textContent = scenario.title;
  byId("scenario-desc").textContent = llmControl.disabled
    ? "The saved replay only tested restoring preprocessing."
    : "Restore either stage to test its effect on routing.";
  byId("s-errors").textContent = `${errors} routing errors`;
  byId("s-explanation").textContent = phase === "incident" ? "Showing the saved incident results."
    : delta === 0 ? "The total error count stayed the same."
    : `${Math.abs(delta)} ${delta < 0 ? "fewer" : "more"} errors than the incident.`;
  byId("s-finding").textContent = findings[scenario.finding];
  byId("s-compare").replaceChildren(
    makeComparison("Before", scenario.errors.reference),
    makeComparison("Incident", scenario.errors.incident),
    makeComparison("Fix LLM", scenario.errors.restore_extraction),
    makeComparison("Fix handoff", scenario.errors.restore_preprocessing),
  );
  for (const [index, button] of scenarioButtons.entries()) {
    button.classList.toggle("active", index === selectedScenario);
    button.setAttribute("aria-pressed", String(index === selectedScenario));
  }
}

llmControl.addEventListener("change", renderScenario);
prepControl.addEventListener("change", renderScenario);
renderScenario();

const percent = (rate) => `${(rate * 100).toFixed(1)}%`;
const weights = { as_sampled: 1, performance_heavy: 3 };
const promptNames = { A: "Original", B: "Updated" };
const mixNames = { as_sampled: "Usual ticket mix", performance_heavy: "More performance tickets" };
const explanations = {
  B_performance_heavy: "Change either setting to see what happens to the error rate.",
  A_performance_heavy: "Restoring the original prompt slightly raised the measured error rate.",
  B_as_sampled: "Keeping the updated prompt and restoring the usual mix lowered the measured error rate.",
  A_as_sampled: "Both settings match the reference comparison.",
};

function routingRate(prompt, mix) {
  let totalWeight = 0;
  let errors = 0;
  for (const ticket of evidence.tickets) {
    const weight = ticket.performance_ticket ? weights[mix] : 1;
    totalWeight += weight;
    errors += Number(ticket[prompt].decision_error) * weight;
  }
  return errors / totalWeight;
}

const incidentRate = routingRate("B", "performance_heavy");
const promptButtons = [...document.querySelectorAll("[data-prompt]")];
const mixButtons = [...document.querySelectorAll("[data-mix]")];
let prompt = "B";
let mix = "performance_heavy";

function renderRouting() {
  const rate = routingRate(prompt, mix);
  const delta = (rate - incidentRate) * 100;
  byId("r-head").textContent = `${promptNames[prompt]} prompt · ${mixNames[mix]}`;
  byId("r-result").textContent = percent(rate);
  byId("r-change").textContent = delta === 0 ? "The simulated incident setting"
    : `${Math.abs(delta).toFixed(2)} percentage points ${delta < 0 ? "below" : "above"} the incident`;
  byId("r-bar").style.width = percent(rate);
  byId("r-interp").textContent = explanations[`${prompt}_${mix}`];
  for (const button of [...promptButtons, ...mixButtons]) {
    const active = button.dataset.prompt === prompt || button.dataset.mix === mix;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  }
}

for (const button of [...promptButtons, ...mixButtons]) {
  button.addEventListener("click", () => {
    prompt = button.dataset.prompt ?? prompt;
    mix = button.dataset.mix ?? mix;
    renderRouting();
  });
}
byId("r-reset").addEventListener("click", () => {
  prompt = "B";
  mix = "performance_heavy";
  renderRouting();
});
renderRouting();

for (const [mixKey, mixName] of Object.entries(mixNames)) {
  for (const [promptKey, promptName] of Object.entries(promptNames)) {
    byId("r-matrix").append(makeComparison(`${promptName} · ${mixName}`, percent(routingRate(promptKey, mixKey))));
  }
}

const example = evidence.tickets.find((ticket) => ticket.ticket_id === 56064);
byId("r-example").textContent = `“${example.rewritten_description}”`;
byId("r-example-a").textContent = routeLabel(example.A);
byId("r-example-b").textContent = routeLabel(example.B);

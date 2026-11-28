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

const linkedTab = tabs.find((tab) => `#${tab.getAttribute("aria-controls")}` === location.hash);
if (linkedTab) selectTab(linkedTab);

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

const scenarioCopy = [
  ["A misleading clue", "Both components look suspicious", "Routing errors increased. Can you tell which change affected routing?"],
  ["The AI changed its answers", "Did the change make things worse?", "The AI returned different issue labels. Test whether its new answers helped or hurt routing."],
  ["Two changes at once", "Which one explains the increase?", "The AI answers and the handoff both changed. Test what happened when each was restored."],
  ["Changes without damage", "Different labels, identical routes", "The total error count stayed flat. Check whether either restoration changes the result."],
  ["Not enough evidence", "A necessary replay is missing", "Errors rose after two changes. Can the available replays support a conclusion?"],
  ["Overlapping failures", "Two changes affect some of the same tickets", "Errors rose after two changes. Measure each repair before checking where their effects overlap."],
];

const findings = {
  preprocessing_supported: ["Preprocessing explains this increase.", "Restoring the AI answers left routing unchanged. Restoring the handoff recovered the original routing results."],
  extraction_supported: ["The AI change improved routing.", "Only restoring the AI answers changed recommendations. It brought back an error the updated answers had corrected on net."],
  both_supported: ["Both stages changed routing.", "Compare each repair with the incident to see whether that stage helped or hurt. The full evidence shows where effects overlapped."],
  no_routing_cause_supported: ["Routing stayed the same.", "The AI returned different labels, but neither change affected the routing recommendations in this case."],
  inconclusive: ["The diagnosis is inconclusive.", "We can see what happened after restoring preprocessing. The missing AI replay prevents a complete attribution."],
};
const repairButtons = [...document.querySelectorAll("[data-repair]")];
const reveal = byId("s-reveal");
const caseProgress = pipelineEvidence.cases.map(() => ({ tested: new Set(), revealed: false }));
let selectedScenario = 0;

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
  const [title, hint] = scenarioCopy[index];
  const button = document.createElement("button");
  const number = document.createElement("span");
  const heading = document.createElement("strong");
  const description = document.createElement("small");
  button.type = "button";
  button.className = "scenario-btn";
  number.className = "scenario-number";
  number.textContent = String(index + 1).padStart(2, "0");
  number.setAttribute("aria-hidden", "true");
  heading.textContent = title;
  description.textContent = hint;
  button.append(number, heading, description);
  button.addEventListener("click", () => {
    selectedScenario = index;
    byId("s-evidence").open = false;
    renderScenario();
  });
  return button;
});
byId("scenarios").append(...scenarioButtons);
byId("s-run").textContent = pipelineEvidence.run_id;

function renderScenarioImpact(impact) {
  byId("s-impact").hidden = !impact;
  byId("s-impact-missing").hidden = Boolean(impact);
  if (!impact) return;

  const rows = [
    ["Preprocessing only", impact.preprocessing.reference_extraction],
    ["LLM extraction only", impact.extraction.reference_preprocessing],
    ["Both changes together", impact.overall],
  ];
  byId("s-impact-rows").replaceChildren(...rows.map(([label, counts]) => {
    const row = document.createElement("tr");
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = label;
    row.append(name);
    for (const count of [counts.routes_changed, counts.errors_introduced, counts.errors_corrected]) {
      row.insertCell().textContent = count;
    }
    const net = counts.net_error_change;
    row.insertCell().textContent = net > 0 ? `+${net}` : net < 0 ? `−${Math.abs(net)}` : "0";
    return row;
  }));

  const overlap = impact.overlap_with_other_stage_at_reference.length;
  const interaction = impact.interaction_net_errors;
  const overlapText = overlap
    ? `${overlap} tickets changed routes under both individual changes.`
    : "No tickets changed routes under both individual changes.";
  const interactionText = interaction === 0
    ? "The joint net error change equaled the sum of the two individual changes."
    : `Together, the changes produced ${Math.abs(interaction)} ${interaction < 0 ? "fewer" : "more"} net errors than adding their individual effects would predict.`;
  byId("s-overlap").textContent = `${overlapText} ${interactionText}`;
}

function renderTests(scenario) {
  const progress = caseProgress[selectedScenario];
  for (const button of repairButtons) {
    const phase = button.dataset.repair;
    const output = byId(`${phase}-result`);
    const tested = progress.tested.has(phase);
    button.classList.toggle("tested", tested);
    if (!tested) {
      output.textContent = "Ready to test";
      continue;
    }
    const errors = scenario.errors[phase];
    if (errors === undefined) {
      output.textContent = "Replay unavailable. This repair was not recorded.";
      continue;
    }
    const delta = errors - scenario.errors.incident;
    const count = document.createElement("strong");
    count.textContent = `${errors} routing errors`;
    const change = document.createElement("span");
    change.textContent = delta === 0 ? "Same error count as the incident"
      : `${Math.abs(delta)} ${delta < 0 ? "fewer" : "more"} errors than the incident`;
    output.replaceChildren(count, change);
  }
  const ready = progress.tested.size === repairButtons.length;
  reveal.disabled = !ready;
  reveal.hidden = progress.revealed;
  reveal.setAttribute("aria-expanded", String(progress.revealed));
  const progressText = byId("s-progress");
  progressText.hidden = progress.revealed;
  progressText.textContent = ready ? "Compare the two results, then reveal what the evidence supports."
    : progress.tested.size ? "Test the other repair to compare the results."
      : "Test both repairs to unlock the diagnosis.";
  byId("s-diagnosis").hidden = !progress.revealed;
  if (progress.revealed) {
    const [finding, explanation] = findings[scenario.finding];
    byId("s-finding").textContent = finding;
    byId("s-diagnosis-why").textContent = explanation;
  }
}

function renderScenario() {
  const scenario = pipelineEvidence.cases[selectedScenario];
  const [title, , description] = scenarioCopy[selectedScenario];
  byId("scenario-title").textContent = title;
  byId("scenario-desc").textContent = description;
  byId("lab-ticket-count").textContent = scenario.tickets;
  byId("s-reference").textContent = scenario.errors.reference;
  byId("s-incident").textContent = scenario.errors.incident;
  renderTests(scenario);
  renderScenarioImpact(scenario.impact);
  byId("s-compare").replaceChildren(
    makeComparison("Before", scenario.errors.reference),
    makeComparison("Incident", scenario.errors.incident),
    makeComparison("Restore AI", scenario.errors.restore_extraction),
    makeComparison("Restore preprocessing", scenario.errors.restore_preprocessing),
  );
  for (const [index, button] of scenarioButtons.entries()) {
    button.setAttribute("aria-pressed", String(index === selectedScenario));
  }
}

for (const button of repairButtons) {
  button.addEventListener("click", () => {
    caseProgress[selectedScenario].tested.add(button.dataset.repair);
    renderTests(pipelineEvidence.cases[selectedScenario]);
  });
}
reveal.addEventListener("click", () => {
  caseProgress[selectedScenario].revealed = true;
  renderTests(pipelineEvidence.cases[selectedScenario]);
  byId("s-diagnosis").focus();
});
renderScenario();

const percent = (rate) => `${(rate * 100).toFixed(1)}%`;
const weights = { as_sampled: 1, performance_heavy: 3 };
const promptNames = { A: "Original", B: "Updated" };
const mixNames = { as_sampled: "Usual ticket mix", performance_heavy: "More performance tickets" };
const explanations = {
  B_performance_heavy: "This is the simulated incident. Choose a cell in the same row or column to isolate one change.",
  A_performance_heavy: "With the performance-heavy mix fixed, restoring the original instructions slightly raised the measured error rate.",
  B_as_sampled: "Keeping the updated instructions and restoring the usual mix lowered the measured error rate.",
  A_as_sampled: "This is the reference run. It uses the original instructions and the usual ticket mix.",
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

const matrixCells = [...document.querySelectorAll(".matrix-cell")];
const incidentCell = matrixCells.find((cell) => cell.getAttribute("aria-pressed") === "true");
const incidentRate = routingRate(incidentCell.dataset.prompt, incidentCell.dataset.mix);

function selectRoutingCell(selected) {
  const { prompt, mix } = selected.dataset;
  const rate = routingRate(prompt, mix);
  const delta = (rate - incidentRate) * 100;
  const comparison = delta === 0 ? "" :
    ` This is ${Math.abs(delta).toFixed(2)} percentage points ${delta < 0 ? "below" : "above"} the incident.`;

  for (const cell of matrixCells) {
    cell.setAttribute("aria-pressed", String(cell === selected));
  }
  byId("r-head").textContent = `${promptNames[prompt]} instructions · ${mixNames[mix]}`;
  byId("r-result").textContent = percent(rate);
  byId("r-interp").textContent = explanations[`${prompt}_${mix}`] + comparison;
}

for (const cell of matrixCells) {
  const { prompt, mix } = cell.dataset;
  const rate = percent(routingRate(prompt, mix));
  const label = cell.querySelector("span").textContent;
  cell.querySelector("strong").textContent = rate;
  cell.setAttribute("aria-label", `${promptNames[prompt]} instructions, ${mixNames[mix]}, ${rate}, ${label}`);
  cell.addEventListener("click", () => selectRoutingCell(cell));
}
selectRoutingCell(incidentCell);

const example = evidence.tickets.find((ticket) => ticket.ticket_id === 56064);
byId("r-example").textContent = `“${example.rewritten_description}”`;
byId("r-example-a").textContent = routeLabel(example.A);
byId("r-example-b").textContent = routeLabel(example.B);

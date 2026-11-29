"use strict";

const byId = (id) => document.getElementById(id);
const method = byId("method");

function openMethodFromLink() {
  if (location.hash === "#method") method.open = true;
}

document.querySelector('nav a[href="#method"]').addEventListener("click", () => {
  method.open = true;
});
window.addEventListener("hashchange", openMethodFromLink);
openMethodFromLink();

const routeLabel = (prediction) => prediction.recommend_automation ? "Automatic handling" : "Human review";

const scenarioCopy = [
  ["A misleading clue", "The AI looked suspicious. Was it really the cause?", "Routing errors increased. Can you tell which change affected routing?"],
  ["The AI changed its answers", "The AI changed its labels. Did routing get worse?", "The AI returned different issue labels. Test whether its new answers helped or hurt routing."],
  ["Two changes at once", "Two stages changed. Did both affect routing?", "The AI answers and the handoff both changed. Test what happened when each was restored."],
  ["Changes without damage", "Different AI labels. Did any routes change?", "The total error count stayed flat. Check whether either restoration changes the result."],
  ["Not enough evidence", "Can we diagnose a case without both replays?", "Errors rose after two changes. Can the available replays support a conclusion?"],
  ["Overlapping failures", "What happens when two failures affect the same tickets?", "Errors rose after two changes. Measure each repair before checking where their effects overlap."],
];

const findings = {
  preprocessing_supported: ["Preprocessing explains this increase.", "Restoring the AI answers left routing unchanged. Restoring the handoff recovered the original routing results."],
  extraction_supported: ["The AI change improved routing.", "The extraction change altered 3 routes. It introduced 1 error and corrected 2, for one fewer error overall."],
  both_supported: ["Both stages changed routing.", "Compare each repair with the incident to see whether that stage helped or hurt. The full evidence shows where effects overlapped."],
  no_routing_cause_supported: ["Routing stayed the same.", "The AI returned different labels, but neither change affected the routing recommendations in this case."],
  inconclusive: ["The diagnosis is inconclusive.", "We can see what happened after restoring preprocessing. The missing AI replay prevents a complete attribution."],
};
const repairButtons = [...document.querySelectorAll("[data-repair]")];
const reveal = byId("s-reveal");
const caseProgress = pipelineEvidence.cases.map(() => ({ tested: new Set(), revealed: false }));
let selectedScenario = 0;

const scenarioPicker = byId("scenario-select");
const tracePicker = byId("trace-ticket");
const traceReset = byId("trace-reset");
const causeButtons = [...document.querySelectorAll("[data-cause]")];
let tracePhase = "incident";

function ticketOption(value, label) {
  const option = document.createElement("option");
  option.value = String(value);
  option.textContent = label;
  return option;
}

scenarioPicker.replaceChildren(...scenarioCopy.map(([title], index) =>
  ticketOption(index, `${String(index + 1).padStart(2, "0")} · ${title}`),
));
byId("s-run").textContent = pipelineEvidence.run_id;
byId("s-checks").textContent = `${pipelineEvidence.diagnoses_passed} diagnosis checks and ${pipelineEvidence.impact_checks_passed} impact checks verified`;

function selectScenario(index) {
  selectedScenario = index;
  tracePhase = "incident";
  scenarioPicker.value = String(index);
  byId("s-evidence").open = false;
  renderScenario();
}

function selectCause(cause) {
  const showMix = cause === "ticket-mix";
  for (const button of causeButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.cause === cause));
  }
  byId("case-pipeline").hidden = showMix;
  byId("case-routing").hidden = !showMix;
  byId("case-pipeline").classList.toggle("active", !showMix);
  byId("case-routing").classList.toggle("active", showMix);
  if (!showMix) selectScenario(cause === "ai-extraction" ? 1 : 0);
}

for (const button of causeButtons) {
  button.addEventListener("click", () => {
    const cause = button.dataset.cause;
    selectCause(cause);
    history.replaceState(null, "", `#${cause}`);
  });
}
scenarioPicker.addEventListener("change", () => selectScenario(Number(scenarioPicker.value)));

const tracePhases = {
  incident: "Incident",
  restore_extraction: "After restoring AI",
  restore_preprocessing: "After restoring preprocessing",
};

function writeTicketState(column, state) {
  const issue = state?.extracted_issue_id;
  byId(`trace-${column}-issue`).textContent = issue && issue !== "unknown"
    ? issue.replace(/^[^_]+_/, "").replaceAll("_", " ")
    : state ? issue === "unknown" ? "Uncertain" : "No issue ID" : "Unavailable";
  byId(`trace-${column}-feature`).textContent = state?.feature_issue_id ?? (state ? "No feature ID" : "Unavailable");
  byId(`trace-${column}-route`).textContent = state ? routeLabel(state) : "Unavailable";
}

function renderTicketTrace(scenario) {
  const ticket = scenario.examples.find((entry) => String(entry.ticket_id) === tracePicker.value);
  if (!ticket) return;
  const current = ticket.states[tracePhase];
  byId("trace-message").textContent = `“${ticket.message}”`;
  byId("trace-phase").textContent = tracePhases[tracePhase];
  writeTicketState("original", ticket.states.reference);
  writeTicketState("current", current);
  byId("trace-current-route").classList.toggle("route-changed",
    Boolean(current && current.recommend_automation !== ticket.states.reference.recommend_automation));
  traceReset.hidden = tracePhase === "incident";
  const traceNotes = {
    incident: "Test a repair to compare it with the original pipeline.",
    restore_extraction: "Original LLM outputs restored. Incident preprocessing and the classifier stay fixed.",
    restore_preprocessing: "Original preprocessing restored. Incident LLM outputs and the classifier stay fixed.",
  };
  byId("trace-instructions").textContent = current ? traceNotes[tracePhase] : "This repair replay was not recorded.";
  byId("trace-outcome").textContent = current
    ? (ticket.auto_resolved ? "Simulated outcome: automatic handling." : "Simulated outcome: human review.")
    : "This repair replay was not recorded.";
}

tracePicker.addEventListener("change", () => renderTicketTrace(pipelineEvidence.cases[selectedScenario]));
traceReset.addEventListener("click", () => {
  tracePhase = "incident";
  renderTests(pipelineEvidence.cases[selectedScenario]);
  renderTicketTrace(pipelineEvidence.cases[selectedScenario]);
  tracePicker.focus();
});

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
    button.setAttribute("aria-pressed", String(phase === tracePhase));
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
    const metric = document.createElement("span");
    metric.className = "repair-metric";
    const count = document.createElement("strong");
    count.dataset.direction = delta === 0 ? "unchanged" : delta < 0 ? "fewer" : "more";
    count.textContent = errors;
    metric.append(count, " routing errors");
    const change = document.createElement("span");
    change.className = "repair-change";
    change.textContent = delta === 0 ? "Unchanged vs. incident"
      : `${Math.abs(delta)} ${delta < 0 ? "fewer" : "more"} vs. incident`;
    output.replaceChildren(metric, change);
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
  const [, title, description] = scenarioCopy[selectedScenario];
  byId("scenario-title").textContent = title;
  byId("scenario-desc").textContent = description;
  byId("lab-ticket-count").textContent = scenario.tickets;
  byId("s-reference").textContent = scenario.errors.reference;
  byId("s-incident").textContent = scenario.errors.incident;
  renderTests(scenario);
  renderScenarioImpact(scenario.impact);
  for (const phase of ["reference", "incident", "restore_extraction", "restore_preprocessing"]) {
    byId(`replay-${phase}`).textContent = scenario.errors[phase] ?? "Unavailable";
  }
  const delta = scenario.errors.incident - scenario.errors.reference;
  byId("s-difference").textContent = delta === 0 ? "No net error change"
    : `${delta > 0 ? "+" : "−"}${Math.abs(delta)} net routing errors`;
  tracePicker.replaceChildren(...scenario.examples.map((ticket, index) =>
    ticketOption(ticket.ticket_id, `Ticket ${index + 1} · ${ticket.ticket_id}`),
  ));
  renderTicketTrace(scenario);
}

for (const button of repairButtons) {
  button.addEventListener("click", () => {
    tracePhase = button.dataset.repair;
    caseProgress[selectedScenario].tested.add(tracePhase);
    const scenario = pipelineEvidence.cases[selectedScenario];
    renderTests(scenario);
    renderTicketTrace(scenario);
  });
}
reveal.addEventListener("click", () => {
  caseProgress[selectedScenario].revealed = true;
  renderTests(pipelineEvidence.cases[selectedScenario]);
  byId("s-diagnosis").focus();
});
const initialCause = {
  "#case-routing": "ticket-mix",
  "#ticket-mix": "ticket-mix",
  "#ai-extraction": "ai-extraction",
}[location.hash] ?? "preprocessing";
selectCause(initialCause);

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
byId("r-reference-rate").textContent = percent(routingRate("A", "as_sampled"));
byId("r-incident-rate").textContent = percent(incidentRate);

function selectRoutingCell(selected) {
  const { prompt, mix } = selected.dataset;
  const rate = routingRate(prompt, mix);
  const delta = (rate - incidentRate) * 100;
  const difference = Math.abs(delta).toFixed(2);
  const comparison = delta === 0 ? "Incident baseline" :
    `${difference} percentage points ${delta < 0 ? "below" : "above"} the incident`;

  for (const cell of matrixCells) {
    cell.setAttribute("aria-pressed", String(cell === selected));
  }
  byId("r-head").textContent = `${promptNames[prompt]} instructions · ${mixNames[mix]}`;
  byId("r-result").textContent = percent(rate);
  byId("r-interp").textContent = explanations[`${prompt}_${mix}`];
  const indicator = byId("r-delta");
  indicator.dataset.direction = delta === 0 ? "baseline" : delta < 0 ? "fewer" : "more";
  indicator.title = comparison;
  byId("r-delta-display").textContent = delta === 0 ? comparison : `${delta < 0 ? "↓" : "↑"} ${difference} pts`;
  byId("r-delta-description").textContent = comparison;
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

const changedTickets = evidence.tickets.filter((ticket) =>
  ticket.A.recommend_automation !== ticket.B.recommend_automation,
);
const originalExtraction = evidence.extraction.find((summary) => summary.prompt === "A");
const updatedExtraction = evidence.extraction.find((summary) => summary.prompt === "B");
byId("r-extraction").textContent =
  `Original instructions matched ${originalExtraction.exact_issue_matches} of ${originalExtraction.tickets} issue labels. Updated instructions matched ${updatedExtraction.exact_issue_matches} of ${updatedExtraction.tickets}. Changing the instructions changed ${changedTickets.length} routing recommendations.`;
byId("r-ambiguity").textContent =
  `Changing the instructions changed ${evidence.ambiguity.routing_changes} routes on ${evidence.ambiguity.tickets} deliberately ambiguous tickets. The original simulation assigned no ideal routes to these edited messages.`;
byId("r-run").textContent = evidence.replay_run_id;
const routingTicketPicker = byId("r-ticket");
routingTicketPicker.replaceChildren(...changedTickets.map((ticket, index) =>
  ticketOption(ticket.ticket_id, `Ticket ${index + 1} · ${ticket.ticket_id}`),
));

function renderRoutingExample() {
  const example = changedTickets.find((ticket) => String(ticket.ticket_id) === routingTicketPicker.value);
  if (!example) return;
  byId("r-example").textContent = `“${example.rewritten_description}”`;
  byId("r-example-a").textContent = routeLabel(example.A);
  byId("r-example-b").textContent = routeLabel(example.B);
}

routingTicketPicker.addEventListener("change", renderRoutingExample);
renderRoutingExample();

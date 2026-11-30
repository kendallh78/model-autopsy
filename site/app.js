"use strict";

const byId = (id) => document.getElementById(id);
const routeLabel = (prediction) => prediction.recommend_automation ? "Automatic handling" : "Human review";

const scenarioNames = [
  "Was the AI falsely blamed?",
  "Did the AI affect routing?",
  "Did both components matter?",
  "Did anything actually break?",
  "What if a test is missing?",
  "What if failures overlap?",
];
const replayLabels = {
  reference: "Original",
  incident: "Incident",
  restore_extraction: "Restore AI",
  restore_preprocessing: "Restore preprocessing",
};
const findings = {
  preprocessing_supported: "Restoring the handoff recovered the original routing decisions. Restoring the LLM labels had zero effect on routing.",
  extraction_supported: "Only the LLM change affected routing. It introduced one error and corrected two, leaving one fewer error overall.",
  both_supported: "Both stages affected routing. Compare each restoration with the incident to see how the stages contributed.",
  no_routing_cause_supported: "The LLM labels changed while every routing decision stayed the same.",
  inconclusive: "The diagnosis is inconclusive. A missing AI restoration replay prevents complete attribution.",
};

const scenarioPicker = byId("scenario-select");
const tracePicker = byId("trace-ticket");
const replayPicker = byId("trace-replay");

function ticketOption(value, label) {
  const option = document.createElement("option");
  option.value = String(value);
  option.textContent = label;
  return option;
}

const ticketTopics = {
  16606: "Update company name",
  56064: "Response-time question",
  61992: "Locked account",
  95269: "Mobile account recovery",
  145034: "Changes won’t save",
  240387: "SOC 2 request",
  795436: "API account recovery",
  1048396: "CSV export help",
  1117989: "Security documentation",
  1154510: "Data storage location",
  1417376: "Response-time question",
  1490879: "Add an admin",
};

function exampleTicketOption({ ticket_id }) {
  return ticketOption(ticket_id, ticketTopics[ticket_id] ?? `Ticket ${ticket_id}`);
}

scenarioPicker.replaceChildren(...scenarioNames.map((title, index) =>
  ticketOption(index, `${String(index + 1).padStart(2, "0")} · ${title}`),
));
byId("s-run").textContent = pipelineEvidence.run_id;
byId("s-checks").textContent = `${pipelineEvidence.diagnoses_passed} diagnosis checks and ${pipelineEvidence.impact_checks_passed} impact checks verified`;

function selectedScenario() {
  return pipelineEvidence.cases[Number(scenarioPicker.value)];
}

function issueLabel(issue) {
  if (!issue) return "No issue ID";
  if (issue === "unknown") return "Uncertain";
  return issue.replace(/^[^_]+_/, "").replaceAll("_", " ");
}

function renderTicketTrace() {
  const ticket = selectedScenario().examples.find((entry) => String(entry.ticket_id) === tracePicker.value);
  for (const option of replayPicker.options) {
    option.disabled = !ticket.states[option.value];
    option.textContent = replayLabels[option.value] + (option.disabled ? " (unavailable)" : "");
  }
  if (!ticket.states[replayPicker.value]) replayPicker.value = "incident";
  const state = ticket.states[replayPicker.value];
  byId("trace-message").textContent = `“${ticket.message}”`;
  byId("trace-ticket-id").textContent = ticket.ticket_id;
  byId("trace-issue").textContent = issueLabel(state.extracted_issue_id);
  byId("trace-feature").textContent = state.feature_issue_id ?? "No feature ID";
  byId("trace-route").textContent = routeLabel(state);
}

const signedCount = (count) => count > 0 ? `+${count}` : count < 0 ? `−${Math.abs(count)}` : "0";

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
    row.insertCell().textContent = signedCount(net);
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

function renderScenario() {
  const scenario = selectedScenario();
  for (const phase of Object.keys(replayLabels)) {
    const output = byId(`replay-${phase}`);
    const errors = scenario.errors[phase];
    output.textContent = errors ?? "Unavailable";
    output.classList.toggle("replay-missing", errors == null);
  }

  byId("s-diagnosis").textContent = scenario.id === "comparison-03"
    ? "Both stages affected routing. The preprocessing change increased errors, and the LLM change corrected more errors than it introduced."
    : scenario.id === "comparison-06"
      ? "Both changes contributed to the increase in routing errors. Their effects overlapped on some tickets."
      : findings[scenario.finding];
  const impact = scenario.impact;
  if (impact) {
    const { routes_changed, errors_introduced, errors_corrected, net_error_change } = impact.overall;
    const overlap = impact.overlap_with_other_stage_at_reference.length;
    byId("diagnostic-impact").textContent = `Overall: ${routes_changed} changed routes · ${errors_introduced} errors introduced · ${errors_corrected} corrected · net ${signedCount(net_error_change)} errors. ${overlap} tickets changed routes under both standalone changes.`;
  } else {
    byId("diagnostic-impact").textContent = "Combined routing impact is unavailable for this case.";
  }
  renderScenarioImpact(impact);
  tracePicker.replaceChildren(...scenario.examples.map(exampleTicketOption));
  replayPicker.value = "incident";
  renderTicketTrace();
}

replayPicker.replaceChildren(...Object.entries(replayLabels).map(([phase, label]) => ticketOption(phase, label)));
scenarioPicker.addEventListener("change", renderScenario);
tracePicker.addEventListener("change", renderTicketTrace);
replayPicker.addEventListener("change", renderTicketTrace);
renderScenario();

const factorForm = byId("factor-settings");
const comparisons = factorialEvidence.results;
const rateFor = (result) => result.errors / result.total;
const percent = (rate) => `${(rate * 100).toFixed(2)}%`;
const lookup = (prompt, preprocessing, mix) =>
  comparisons.find((row) => row.prompt === prompt && row.preprocessing === preprocessing && row.mix === mix);
const originalComparison = lookup("A", "original", "usual");
const incidentComparison = lookup("B", "defective", "performance-heavy");
const incidentRate = rateFor(incidentComparison);
const factorInputs = [...factorForm.querySelectorAll("input")];
const factorMatrix = byId("factor-rows").closest("table");
const matrixFilters = [...document.querySelectorAll('input[name="matrix-preprocessing"]')];
const changeButtons = [...document.querySelectorAll("[data-flip]")];
const alternativeActions = {
  prompt: { A: "Update AI instructions", B: "Restore original instructions" },
  preprocessing: { original: "Introduce formatting defect", defective: "Restore preprocessing" },
  mix: { usual: "Weight performance complaints", "performance-heavy": "Restore usual ticket mix" },
};
const direction = (delta) => delta < 0 ? "fewer" : delta > 0 ? "more" : "same";

function setMatrixView(preprocessing) {
  factorMatrix.dataset.preprocessing = preprocessing;
  for (const input of matrixFilters) input.checked = input.value === preprocessing;
}

function applyFactors(result) {
  for (const input of factorInputs) input.checked = result[input.name] === input.value;
  renderFactorial();
}

byId("factor-original").textContent = percent(rateFor(originalComparison));
byId("factor-incident").textContent = percent(incidentRate);

const factorButtons = new Map();
for (const prompt of ["A", "B"]) {
  const row = byId("factor-rows").insertRow();
  const heading = document.createElement("th");
  heading.scope = "row";
  heading.textContent = prompt === "A" ? "Original" : "Updated";
  row.append(heading);

  for (const result of comparisons.filter((entry) => entry.prompt === prompt)) {
    const cell = row.insertCell();
    cell.dataset.preprocessing = result.preprocessing;
    const button = document.createElement("button");
    button.type = "button";
    const rate = percent(rateFor(result));
    const preprocessing = result.preprocessing === "original" ? "original preprocessing" : "formatting defect";
    const mix = result.mix === "usual" ? "usual ticket mix" : "3× performance ticket mix";
    const count = `${result.errors} weighted errors out of ${result.total} total weight`;
    button.textContent = rate;
    button.title = count;
    button.setAttribute("aria-label", `${heading.textContent} instructions, ${preprocessing}, ${mix}, ${rate}, ${count}`);
    button.addEventListener("click", () => applyFactors(result));
    factorButtons.set(result, button);
    cell.append(button);
  }
}

for (const input of matrixFilters) {
  input.addEventListener("change", () => setMatrixView(input.value));
}

function renderAlternatives(selected, rate) {
  let bestDifference = 0;
  let bestAction = "";
  for (const button of changeButtons) {
    const factor = button.dataset.flip;
    const next = comparisons.find((result) =>
      result[factor] !== selected[factor] &&
      Object.keys(alternativeActions).every((key) => key === factor || result[key] === selected[key]),
    );
    const action = alternativeActions[factor][selected[factor]];
    const delta = (rateFor(next) - rate) * 100;
    const difference = Math.abs(delta).toFixed(2);
    const change = delta === 0 ? "No change" : `${difference} pts ${delta < 0 ? "lower" : "higher"} if switched`;
    button.querySelector("span").textContent = action;
    button.querySelector("strong").textContent = percent(rateFor(next));
    button.querySelector("small").textContent = change;
    button.dataset.direction = direction(delta);
    button.setAttribute("aria-label", `${action}, ${percent(rateFor(next))}, ${delta === 0 ? "no change" : `${difference} percentage points ${delta < 0 ? "lower" : "higher"}`}`);
    button.onclick = () => applyFactors(next);
    if (delta < bestDifference) {
      bestDifference = delta;
      bestAction = action;
    }
  }
  byId("factor-finding").textContent = bestDifference < 0
    ? `Of the three changes, “${bestAction}” lowers the rate most in this replay (${Math.abs(bestDifference).toFixed(2)} percentage points).`
    : "From these settings, changing any one factor leaves the error rate the same or raises it.";
}

function renderFactorial() {
  const settings = new FormData(factorForm);
  const selected = lookup(settings.get("prompt"), settings.get("preprocessing"), settings.get("mix"));
  const rate = rateFor(selected);
  const delta = (rate - incidentRate) * 100;
  const difference = Math.abs(delta).toFixed(2);
  const comparison = delta === 0 ? "Incident baseline" :
    `${difference} percentage points ${delta < 0 ? "below" : "above"} the incident`;

  byId("r-result").textContent = percent(rate);
  byId("factor-count").textContent = selected.mix === "usual"
    ? `${selected.errors} of ${selected.total} routing decisions disagreed with simulated outcomes.`
    : `${selected.errors} weighted errors / ${selected.total} total weight.`;
  const indicator = byId("r-delta");
  indicator.dataset.direction = delta === 0 ? "baseline" : delta < 0 ? "fewer" : "more";
  indicator.title = comparison;
  byId("r-delta-display").textContent = delta === 0 ? "Simulated incident" : `${delta < 0 ? "↓" : "↑"} ${difference} pts vs. incident`;
  byId("r-delta-description").textContent = comparison;
  for (const [result, button] of factorButtons) {
    button.setAttribute("aria-pressed", String(result === selected));
  }
  setMatrixView(selected.preprocessing);
  renderAlternatives(selected, rate);
}
factorForm.addEventListener("change", renderFactorial);
factorForm.addEventListener("reset", () => requestAnimationFrame(renderFactorial));
renderFactorial();

for (const [group, performance] of [["performance", true], ["other", false]]) {
  const tickets = evidence.tickets.filter((ticket) => ticket.performance_ticket === performance);
  const errors = tickets.filter((ticket) => ticket.B.decision_error).length;
  const rate = `${(errors * 100 / tickets.length).toFixed(1)}%`;
  byId(`r-${group}-rate`).textContent = rate;
  byId(`r-${group}-count`).textContent = `${errors} errors among ${tickets.length} tickets`;
  byId(`r-${group}-bar`).style.width = rate;
}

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
routingTicketPicker.replaceChildren(...changedTickets.map(exampleTicketOption));

function renderRoutingExample() {
  const example = changedTickets.find((ticket) => String(ticket.ticket_id) === routingTicketPicker.value);
  if (!example) return;
  byId("r-example").textContent = `“${example.rewritten_description}”`;
  byId("r-example-ticket-id").textContent = example.ticket_id;
  byId("r-example-outcome").textContent = `Simulated outcome: ${example.simulated_auto_resolved ? "automatic handling" : "human review"}.`;
  for (const prompt of ["a", "b"]) {
    const prediction = example[prompt.toUpperCase()];
    byId(`r-example-${prompt}-issue`).textContent = issueLabel(prediction.issue_type_id);
    byId(`r-example-${prompt}`).textContent = routeLabel(prediction);
  }
}

routingTicketPicker.addEventListener("change", renderRoutingExample);
renderRoutingExample();

const evidenceTabs = [...document.querySelectorAll(".evidence-tabs button")];

function selectEvidenceTab(selectedTab) {
  for (const tab of evidenceTabs) {
    const selected = tab === selectedTab;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    byId(tab.getAttribute("aria-controls")).hidden = !selected;
  }
}

for (const [index, tab] of evidenceTabs.entries()) {
  tab.addEventListener("click", () => selectEvidenceTab(tab));
  tab.addEventListener("keydown", (event) => {
    const nextIndexes = {
      ArrowLeft: (index - 1 + evidenceTabs.length) % evidenceTabs.length,
      ArrowRight: (index + 1) % evidenceTabs.length,
      Home: 0,
      End: evidenceTabs.length - 1,
    };
    if (!Object.hasOwn(nextIndexes, event.key)) return;
    event.preventDefault();
    const next = evidenceTabs[nextIndexes[event.key]];
    selectEvidenceTab(next);
    next.focus();
  });
}

const legacyExperimentLinks = new Set(["#case-routing", "#ticket-mix", "#ai-extraction", "#preprocessing", "#lab"]);

function openInvestigationLink() {
  if (legacyExperimentLinks.has(location.hash)) {
    byId("investigations").scrollIntoView({ behavior: "instant", block: "start" });
    return;
  }
  const target = location.hash.slice(1);
  const tab = evidenceTabs.find((entry) => entry.getAttribute("aria-controls") === target);
  if (tab) {
    selectEvidenceTab(tab);
    byId(target).scrollIntoView({ behavior: "instant", block: "start" });
  }
}

openInvestigationLink();
window.addEventListener("hashchange", openInvestigationLink);

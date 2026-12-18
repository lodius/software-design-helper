"use strict";

const $ = (id) => document.getElementById(id);
let report = null;
let token = "";
let connectionCheckGeneration = 0;
let requirementGeneration = 0;
let revisionGeneration = 0;
let knowledgeGeneration = 0;
let loadedProject = "";

async function responseJson(response) {
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.toLowerCase().includes("application/json")) {
    if (response.status === 404) {
      throw new Error("The pilot server does not recognize this endpoint (HTTP 404). Restart the pilot server and refresh the page.");
    }
    throw new Error(`Pilot server returned a non-JSON response (HTTP ${response.status}). Check the server and refresh the page.`);
  }
  try {
    return await response.json();
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    throw new Error(`Pilot server returned invalid JSON (HTTP ${response.status}). Check the server logs.`);
  }
}

async function ensureSession() {
  if (token) return;
  const session = await fetch("/api/session");
  const data = await responseJson(session);
  if (!session.ok) throw new Error(data.error || `Could not establish a local session (HTTP ${session.status}).`);
  token = data.token;
}

async function post(path, body) {
  await ensureSession();
  const response = await fetch(path, {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Review-Token": token},
    body: JSON.stringify(body)
  });
  const data = await responseJson(response);
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

async function documentData(file) {
  if (!file) throw new Error("Choose both requirements and guidelines files.");
  return {name: file.name, text: await file.text()};
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], {type}));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

function showResults() {
  $("results").hidden = false;
  $("save-review").disabled = false;
  $("summary").textContent = `${report.scope.length} of ${report.total_identified} identified rows reviewed; ${report.findings.length} findings.`;
  $("coverage").replaceChildren();
  for (const item of report.coverage) {
    const p = document.createElement("p");
    p.textContent = `${item.requirement_id} / ${item.criterion || "Overall (legacy)"}: ${item.result} — ${item.reason}`;
    $("coverage").append(p);
  }
  $("retrieval").replaceChildren();
  if (!report.project) {
    $("retrieval").textContent = "No project knowledge was selected.";
  } else {
    for (const batch of report.retrieval) {
      const p = document.createElement("p");
      const refs = batch.excerpts.map((e) => `${e.source}:${e.line_start}-${e.line_end}`).join("; ");
      p.textContent = `${batch.requirement_ids.join(", ")}: ${refs || "No matching excerpts found."}`;
      $("retrieval").append(p);
    }
  }
  $("findings").replaceChildren();
  if (!report.findings.length) $("findings").textContent = "No findings generated; this does not establish that no issues exist.";
  for (const finding of report.findings) {
    $("findings").append(findingCard(finding,
      `${finding.id} — ${finding.requirement_id} (${finding.severity}, ${finding.confidence} confidence)`,
      [["Criterion", finding.criterion]]));
  }
  $("set-findings").replaceChildren();
  const setFindings = report.set_findings || [];
  if (!report.set_analysis) $("set-findings").textContent = "Set-level analysis was not run for this review.";
  else if (!setFindings.length) $("set-findings").textContent = "No set-level findings generated; this does not establish that no relationship issues exist.";
  for (const finding of setFindings) {
    $("set-findings").append(findingCard(finding,
      `${finding.id} — ${finding.category}: ${finding.requirement_ids.join(", ")} (${finding.severity}, ${finding.confidence} confidence)`, []));
  }
}

function findingCard(finding, titleText, extraFields) {
  const card = document.createElement("article");
  const title = document.createElement("h4");
  title.textContent = titleText;
  card.append(title);
  for (const [label, value] of [
    ...extraFields, ["Issue", finding.issue],
    ["Consequence", finding.consequence], ["Recommendation", finding.recommendation],
    ["Evidence", finding.evidence.map((e) => `${e.source}:${e.line_start}-${e.line_end}`).join("; ")]
  ]) {
    const p = document.createElement("p");
    const strong = document.createElement("strong");
    strong.textContent = `${label}: `;
    p.append(strong, document.createTextNode(value));
    card.append(p);
  }
  const label = document.createElement("label");
  label.textContent = "Disposition ";
  const select = document.createElement("select");
  for (const status of ["open", "accepted", "resolved", "rejected", "deferred"]) {
    const option = document.createElement("option");
    option.value = status;
    option.textContent = status;
    option.selected = finding.status === status;
    select.append(option);
  }
  select.addEventListener("change", () => { finding.status = select.value; });
  label.append(select);
  card.append(label);
  return card;
}

function updateRequirementCount() {
  const all = $("requirement-list").querySelectorAll('input[type="checkbox"]');
  const selected = $("requirement-list").querySelectorAll('input:checked');
  $("requirement-count").textContent = `${selected.length} of ${all.length} requirements selected.`;
}

let revisionChanges = null;

function applyRevisionChanges() {
  const summary = $("revision-summary");
  $("select-changed").hidden = !revisionChanges;
  if (!revisionChanges) {
    summary.textContent = "";
    return;
  }
  const status = new Map();
  for (const key of ["added", "changed", "unchanged"]) {
    for (const id of revisionChanges[key]) status.set(id.toUpperCase(), key);
  }
  $("requirement-list").querySelectorAll("label").forEach((label) => {
    const input = label.querySelector("input");
    label.dataset.change = status.get(input.value.toUpperCase()) || "";
  });
  const removed = revisionChanges.removed.length ? ` Removed since previous: ${revisionChanges.removed.join(", ")}.` : "";
  summary.textContent = `Compared with previous revision: ${revisionChanges.added.length} added, ${revisionChanges.changed.length} changed, ${revisionChanges.unchanged.length} unchanged.${removed}`;
}

async function compareRevisions() {
  const generation = ++revisionGeneration;
  revisionChanges = null;
  applyRevisionChanges();
  const previous = $("previous-requirements").files[0];
  const current = $("requirements").files[0];
  if (!previous || !current) return;
  $("revision-summary").textContent = "Comparing revisions...";
  try {
    const result = await post("/api/requirements/compare", {
      previous: await documentData(previous), current: await documentData(current)
    });
    if (generation !== revisionGeneration) return;
    revisionChanges = result;
    applyRevisionChanges();
  } catch (error) {
    if (generation === revisionGeneration) $("revision-summary").textContent = `Comparison failed: ${error.message}`;
  }
}

$("requirements").addEventListener("change", async () => {
  const generation = ++requirementGeneration;
  $("requirement-selector").hidden = true;
  $("requirement-list").replaceChildren();
  $("requirement-message").textContent = "Detecting requirements...";
  try {
    const data = await post("/api/requirements", await documentData($("requirements").files[0]));
    if (generation !== requirementGeneration) return;
    for (const item of data.requirements) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = item.id;
      input.checked = true;
      input.addEventListener("change", updateRequirementCount);
      label.append(input, document.createTextNode(` ${item.id} (line ${item.line}): ${item.text}`));
      $("requirement-list").append(label);
    }
    updateRequirementCount();
    $("requirement-selector").hidden = false;
    $("requirement-message").textContent = "Check the detected scope before reviewing.";
    await compareRevisions();
  } catch (error) {
    if (generation === requirementGeneration) $("requirement-message").textContent = `Detection failed: ${error.message}`;
  }
});

$("previous-requirements").addEventListener("change", compareRevisions);

$("select-changed").addEventListener("click", () => {
  $("requirement-list").querySelectorAll("label").forEach((label) => {
    label.querySelector("input").checked = label.dataset.change === "added" || label.dataset.change === "changed";
  });
  updateRequirementCount();
});

for (const [button, checked] of [["select-all", true], ["clear-all", false]]) {
  $(button).addEventListener("click", () => {
    $("requirement-list").querySelectorAll('input[type="checkbox"]').forEach((input) => { input.checked = checked; });
    updateRequirementCount();
  });
}

function showKnowledge(project, documents) {
  loadedProject = project;
  $("knowledge-list").replaceChildren();
  for (const doc of documents) {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = doc.id;
    label.append(input, document.createTextNode(` ${doc.name} v${doc.version}${doc.current ? " (current)" : ""} — ${doc.sha256.slice(0, 12)} (${doc.created_at} UTC)`));
    label.dataset.current = doc.current ? "1" : "";
    $("knowledge-list").append(label);
  }
  $("knowledge-message").textContent = `${documents.length} saved versions. Select up to 20 to search; review which versions you select.`;
}

async function deleteKnowledge(ids) {
  if (!ids.length) {
    $("knowledge-message").textContent = "Nothing to delete.";
    return;
  }
  if (!confirm(`Permanently delete ${ids.length} saved version(s) from this computer? Saved reviews are not affected.`)) return;
  const generation = ++knowledgeGeneration;
  try {
    const data = await post("/api/knowledge/delete", {project: loadedProject, ids});
    if (generation === knowledgeGeneration) showKnowledge(loadedProject, data.documents);
  } catch (error) {
    if (generation === knowledgeGeneration) $("knowledge-message").textContent = `Delete failed: ${error.message}`;
  }
}

const knowledgeBoxes = (selector) => Array.from($("knowledge-list").querySelectorAll(selector));
$("select-current-knowledge").addEventListener("click", () => {
  knowledgeBoxes("label").forEach((label) => { label.querySelector("input").checked = label.dataset.current === "1"; });
});
$("delete-knowledge").addEventListener("click", () => deleteKnowledge(knowledgeBoxes("input:checked").map((input) => Number(input.value))));
$("prune-knowledge").addEventListener("click", () => deleteKnowledge(
  knowledgeBoxes("label").filter((label) => label.dataset.current !== "1").map((label) => Number(label.querySelector("input").value))));

$("project").addEventListener("input", () => {
  knowledgeGeneration++;
  loadedProject = "";
  $("knowledge-list").replaceChildren();
  $("knowledge-message").textContent = "";
});

async function updateKnowledge(add) {
  const generation = ++knowledgeGeneration;
  const project = $("project").value.trim();
  $("knowledge-message").textContent = add ? "Saving local files..." : "Loading project...";
  try {
    const payload = {project};
    if (add) payload.documents = await Promise.all(Array.from($("knowledge-files").files, documentData));
    const data = await post(add ? "/api/knowledge/add" : "/api/knowledge/list", payload);
    if (generation === knowledgeGeneration) showKnowledge(project, data.documents);
  } catch (error) {
    if (generation === knowledgeGeneration) $("knowledge-message").textContent = `Knowledge operation failed: ${error.message}`;
  }
}
$("load-knowledge").addEventListener("click", () => updateKnowledge(false));
$("add-knowledge").addEventListener("click", () => updateKnowledge(true));

for (const id of ["url", "model"]) {
  $(id).addEventListener("input", () => {
    connectionCheckGeneration++;
    $("connection-message").textContent = "";
  });
}

$("check-ollama").addEventListener("click", async () => {
  const generation = ++connectionCheckGeneration;
  $("check-ollama").disabled = true;
  $("connection-message").textContent = "Checking Ollama and model availability...";
  try {
    const result = await post("/api/check-ollama", {
      ollama_url: $("url").value.trim(),
      model: $("model").value.trim()
    });
    if (generation === connectionCheckGeneration) {
      $("connection-message").textContent = `Connected to Ollama ${result.version}; model ${result.model} is available and not reported as remote. This does not verify inference or prove the server keeps data local.`;
    }
  } catch (error) {
    if (generation === connectionCheckGeneration) {
      $("connection-message").textContent = `Connection check failed: ${error.message}`;
    }
  } finally {
    $("check-ollama").disabled = false;
  }
});

async function reviewPayload() {
  const ids = Array.from($("requirement-list").querySelectorAll('input:checked'), (input) => input.value);
  if (!ids.length) throw new Error("Select at least one detected requirement.");
  return {
    ollama_url: $("url").value.trim(),
    model: $("model").value.trim(),
    requirements: await documentData($("requirements").files[0]),
    guidelines: await documentData($("guidelines").files[0]),
    evidence: await Promise.all(Array.from($("evidence").files, documentData)),
    ids,
    project: loadedProject,
    knowledge_ids: Array.from($("knowledge-list").querySelectorAll('input:checked'), (input) => Number(input.value)),
    local_confirmed: $("local-confirmed").checked,
    set_analysis: $("set-analysis").checked
  };
}

$("preview").addEventListener("click", async () => {
  $("preview").disabled = true;
  $("message").textContent = "Building preview. Nothing is sent to the model.";
  try {
    const preview = await post("/api/review", {...await reviewPayload(), dry_run: true});
    const lines = [`${preview.model_calls} model call(s) to ${preview.ollama_url}. Retries can add up to two more per call.`];
    preview.prompts.forEach((p, i) => {
      lines.push(`\n--- ${p.requirement_ids.join(", ")}: ${p.bytes} bytes; sources: ${p.sources.join(", ")}`);
      if (p.prompt) lines.push(p.prompt);
      else if (i === 3) lines.push("(prompt text shown for the first three only)");
    });
    if (preview.set_analysis_prompt) lines.push("\n--- Set-level analysis\n" + preview.set_analysis_prompt);
    $("preview-output").textContent = lines.join("\n");
    $("preview-section").hidden = false;
    $("message").textContent = "Preview ready. Nothing has been sent.";
  } catch (error) {
    $("message").textContent = `Preview failed: ${error.message}`;
  } finally {
    $("preview").disabled = false;
  }
});

$("review-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("submit").disabled = true;
  $("message").textContent = "Review running. Each batch can take several minutes; keep this page open.";
  try {
    const payload = await reviewPayload();
    const newReport = await post("/api/review", payload);
    report = newReport;
    showResults();
    $("message").textContent = "Review complete. Verify the results before use.";
  } catch (error) {
    $("message").textContent = `Review failed: ${error.message}`;
  } finally {
    $("submit").disabled = false;
  }
});

$("download-md").addEventListener("click", async () => {
  try {
    const data = await post("/api/markdown", report);
    download("requirements-review.md", data.markdown, "text/markdown;charset=utf-8");
  } catch (error) {
    $("message").textContent = `Export failed: ${error.message}`;
  }
});

$("download-json").addEventListener("click", () => {
  download("requirements-review.json", JSON.stringify(report, null, 2) + "\n", "application/json;charset=utf-8");
});

$("save-review").addEventListener("click", async () => {
  $("save-review").disabled = true;
  $("review-history-message").textContent = "Saving review locally...";
  try {
    const result = await post("/api/review-history/save", {report});
    await refreshReviewHistory();
    $("review-history-message").textContent = `Review ${result.id} saved on this computer.`;
  } catch (error) {
    $("review-history-message").textContent = `Could not save review: ${error.message}`;
  } finally {
    $("save-review").disabled = false;
  }
});

async function refreshReviewHistory() {
  $("review-history-message").textContent = "Loading saved reviews...";
  try {
    const data = await post("/api/review-history/list", {});
    const list = $("review-history-list");
    list.replaceChildren();
    if (!data.reviews.length) {
      $("review-history-message").textContent = "No saved reviews.";
      return;
    }
    for (const saved of data.reviews) {
      const row = document.createElement("div");
      const summary = document.createElement("span");
      summary.textContent = `#${saved.id} — ${saved.saved_at} UTC — ${saved.model} — ${saved.scope_count} of ${saved.total_identified} requirements`;
      const load = document.createElement("button");
      load.type = "button";
      load.textContent = "Load";
      load.addEventListener("click", async () => {
        load.disabled = true;
        try {
          const result = await post("/api/review-history/load", {id: saved.id});
          report = result.report;
          showResults();
          $("message").textContent = "Saved review loaded. Check the findings before use.";
        } catch (error) {
          $("review-history-message").textContent = `Could not load review: ${error.message}`;
        } finally {
          load.disabled = false;
        }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Delete";
      remove.addEventListener("click", async () => {
        if (!window.confirm(`Delete saved review #${saved.id}? This cannot be undone.`)) return;
        remove.disabled = true;
        try {
          await post("/api/review-history/delete", {id: saved.id});
          await refreshReviewHistory();
        } catch (error) {
          $("review-history-message").textContent = `Could not delete review: ${error.message}`;
          remove.disabled = false;
        }
      });
      row.append(summary, document.createTextNode(" "), load, document.createTextNode(" "), remove);
      list.append(row);
    }
    $("review-history-message").textContent = `${data.reviews.length} saved review${data.reviews.length === 1 ? "" : "s"}.`;
  } catch (error) {
    $("review-history-message").textContent = `Could not load saved reviews: ${error.message}`;
  }
}

$("load-review-history").addEventListener("click", refreshReviewHistory);

$("load-json").addEventListener("click", async () => {
  try {
    const file = $("import-json").files[0];
    if (!file || file.size > 1_500_000) throw new Error("Choose a review JSON file under 1.5 MB.");
    const candidate = JSON.parse(await file.text());
    await post("/api/markdown", candidate);
    if (!Array.isArray(candidate.coverage) || !Array.isArray(candidate.findings) || !Array.isArray(candidate.scope)) {
      throw new Error("Invalid review JSON.");
    }
    report = candidate;
    showResults();
    $("message").textContent = "Review loaded. Check the findings before use.";
  } catch (error) {
    $("message").textContent = `Import failed: ${error.message}`;
  }
});

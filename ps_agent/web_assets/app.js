"use strict";

const byId = (id) => document.getElementById(id);
const incomingText = byId("incoming-text");
const replyText = byId("reply-text");
const methodSelect = byId("generation-method");
const dialog = byId("evidence-dialog");
const languageButtons = [...document.querySelectorAll("[data-language]")];
const otherLanguage = (language) => language === "original" ? "english" : "original";

function newWorkspace() {
  return {
    runId: null,
    method: "agent",
    phase: "idle",
    classification: null,
    metrics: null,
    incoming: null,
    evidence: null,
    saved: null,
    copies: null,
    revision: 0,
    languages: { incoming: "original", reply: "original" },
    editing: false,
    syncing: false,
  };
}

let state = newWorkspace();
const runUrl = (runId) => "/api/runs/" + runId;

function rememberRun(runId) {
  const hash = runId ? "#" + runId : "";
  history.replaceState(null, "", location.pathname + location.search + hash);
}

function status(message, error = false) {
  byId("status").textContent = message;
  byId("status").dataset.error = error;
}

async function api(path, body) {
  const options = body === undefined ? { signal: AbortSignal.timeout(8000) } : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error);
    error.status = response.status;
    error.metrics = result.metrics;
    throw error;
  }
  return result;
}

function isDirty(language) {
  return state.copies?.[language] !== state.saved?.[language];
}

function showMetrics() {
  byId("run-details").hidden = !state.runId;
  const seconds = state.metrics?.elapsed_seconds;
  const rounded = Math.round(seconds);
  byId("run-time").textContent = seconds == null ? "—" : rounded < 60
    ? rounded + "s" : Math.floor(rounded / 60) + "m " + rounded % 60 + "s";
  const cost = state.metrics?.estimated_cost_usd;
  const partial = state.metrics?.partial_cost;
  const costLabel = byId("run-cost");
  costLabel.textContent = cost == null ? "—" : "$" + cost.toFixed(4) + (partial ? " (partial)" : "");
  costLabel.title = partial ? "Some charges were unavailable for this run." : "Based on recorded API usage.";
}

function updateControls() {
  const ready = state.phase === "complete";
  const pending = state.phase === "generating";
  const language = state.languages.reply;
  const labels = state.classification;
  const emptyLabel = pending ? "Pending" : state.phase === "failed" ? "Unavailable" : "Awaiting email";
  byId("request-class").textContent = labels?.request_class ?? emptyLabel;
  byId("service-match").textContent = labels
    ? labels.ps_services.join(" · ") || "No matching service"
    : emptyLabel;

  incomingText.readOnly = pending || ready;
  incomingText.hidden = ready;
  byId("incoming-preview").hidden = !ready;
  byId("incoming-caption").textContent = pending
    ? "Email locked for this run."
    : ready ? "Read-only · " + state.incoming.language +
      (state.incoming.english === null ? " · English unavailable" : "")
      : "Include the subject line if available.";
  byId("reply-placeholder").hidden = ready;
  byId("reply-placeholder").textContent = pending
    ? "Generating a reply…"
    : "Your generated reply will appear here.";
  byId("reply-preview").hidden = !ready || state.editing;
  replyText.hidden = !ready || !state.editing;
  replyText.readOnly = state.syncing;
  byId("reply-actions").hidden = !ready;
  byId("edit").textContent = state.editing ? "Done editing" : "Edit reply";
  byId("edit").disabled = state.syncing;
  byId("sync").textContent = state.syncing ? "Syncing…" : "Sync languages";
  byId("sync").disabled = !ready || state.syncing || !isDirty(language) ||
    !state.copies[language].trim();

  const caption = byId("reply-caption");
  caption.hidden = !ready;
  const languageName = language === "english" ? "English" : state.evidence?.reply_language;
  caption.textContent = isDirty(language) ? languageName + " · Unsynced edits" : languageName ?? "";

  methodSelect.disabled = pending || ready;
  byId("generate").hidden = ready;
  byId("generate").disabled = pending || !incomingText.value.trim();
  byId("reset").hidden = !ready;
  byId("reset").disabled = state.syncing;
  byId("run-id").textContent = state.runId ?? "";
  showMetrics();

  for (const button of languageButtons) {
    const pane = button.parentElement.dataset.pane;
    button.hidden = pane === "reply" && button.dataset.language === "english" &&
      state.method === "skill-pure" && state.evidence?.reply_translation_status === "not_needed";
    const unavailable = pane === "incoming" && button.dataset.language === "english" &&
      state.incoming?.english === null;
    button.disabled = !ready || unavailable || (pane === "reply" && state.syncing);
    button.setAttribute("aria-pressed", String(state.languages[pane] === button.dataset.language));
  }
}

function occurrences(text, excerpt) {
  const offsets = [];
  if (!excerpt) return offsets;
  let start = text.indexOf(excerpt);
  while (start !== -1) {
    offsets.push(start);
    start = text.indexOf(excerpt, start + excerpt.length);
  }
  return offsets;
}

function highlightRange(text, span, anchor = 0) {
  const offset = Number.isInteger(span.start_offset)
    ? Array.from(text).slice(0, span.start_offset).join("").length
    : text.indexOf(span.quote);
  if (offset < 0 || !text.startsWith(span.quote, offset)) return null;
  const start = anchor + offset;
  return { start, end: start + span.quote.length };
}

function showHighlights(container, text, ranges, showEvidence) {
  const fragment = document.createDocumentFragment();
  let cursor = 0;
  for (const range of ranges.sort((left, right) => left.start - right.start)) {
    if (range.start < cursor) continue;
    fragment.append(text.slice(cursor, range.start));
    const mark = document.createElement("mark");
    mark.textContent = text.slice(range.start, range.end);
    mark.dataset.tone = String(range.tone);
    mark.tabIndex = 0;
    mark.setAttribute("role", "button");
    mark.title = "View evidence";
    const open = () => showEvidence(range);
    mark.addEventListener("click", open);
    mark.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open();
      }
    });
    fragment.append(mark);
    cursor = range.end;
  }
  fragment.append(text.slice(cursor));
  container.replaceChildren(fragment);
}

function quoteBlock(label, text, color) {
  const section = document.createElement("section");
  const heading = document.createElement("h4");
  const quote = document.createElement("blockquote");
  heading.textContent = label;
  quote.textContent = text;
  quote.dataset.tone = String(color);
  section.append(heading, quote);
  return section;
}

function quoteEvidence(quote, color) {
  const parts = [quoteBlock("Original email", quote.original.quote, color)];
  if (quote.english && quote.english.quote !== quote.original.quote) {
    parts.push(quoteBlock("Email in English", quote.english.quote, color));
  }
  return parts;
}

function sourcesList(sources) {
  const list = document.createElement("ul");
  for (const source of sources) {
    const item = document.createElement("li");
    if (/^https?:\/\//i.test(source.url)) {
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = source.title || source.url;
      item.append(link);
    } else {
      item.textContent = source.title || source.url;
    }
    list.append(item);
  }
  return list;
}

function showDialog(title, rationale, sources, excerpts) {
  const comment = document.createElement("section");
  const paragraph = document.createElement("p");
  const label = document.createElement("strong");
  label.textContent = "Comment:";
  paragraph.append(label, " ", rationale);
  comment.append(paragraph);
  if (sources?.length) comment.append(sourcesList(sources));

  const evidence = document.createElement("section");
  const heading = document.createElement("h3");
  heading.textContent = "Evidence:";
  evidence.append(heading, ...excerpts);
  if (!excerpts.length) {
    const empty = document.createElement("p");
    empty.textContent = "No linked email excerpts.";
    evidence.append(empty);
  }
  byId("evidence-title").textContent = title;
  byId("evidence-content").replaceChildren(comment, evidence);
  dialog.showModal();
}

function renderIncoming() {
  const language = state.languages.incoming;
  const text = state.incoming[language];
  if (state.method === "skill-pure") {
    byId("incoming-preview").textContent = text;
    return;
  }
  // Saved runs predating phrase highlights still have the original insight quotes.
  const highlights = state.evidence.incoming_highlights ?? (state.evidence.insights ?? []).flatMap((insight) => {
    const quote = state.incoming.quotes.find((item) => item.id === insight.quote_id);
    return quote && quote[language]?.quote.length <= 72 ? [{ ...quote, rationale: insight.rationale }] : [];
  }).slice(0, 6);
  const ranges = highlights.flatMap((quote, color) => {
    const span = quote[language];
    const range = span && highlightRange(text, span);
    return range ? [{ ...range, tone: color, evidence: quote }] : [];
  });
  showHighlights(byId("incoming-preview"), text, ranges, ({ evidence: quote, tone: color }) => {
    showDialog("Incoming email", quote.rationale, quote.sources, quoteEvidence(quote, color));
  });
}

function renderReply() {
  const language = state.languages.reply;
  const text = state.copies[language];
  if (state.method === "skill-pure") {
    byId("reply-preview").textContent = text;
    return;
  }
  const key = language === "english" ? "statement_en" : "statement";
  const statements = state.evidence.statements;
  const isGenerated = text === state.generated?.[language];
  // The generated statements occur in order, following the subject and greeting.
  let cursor = text.indexOf("\n\n", text.indexOf("\n\n") + 2) + 2;
  const ranges = [];
  let color = 0;
  for (const statement of statements) {
    const anchor = statement[key];
    const span = Object.hasOwn(statement, "highlight")
      ? statement.highlight?.[language]
      : anchor.length <= 72 ? { quote: anchor } : null;
    const markColor = span ? color++ : null;
    let start;
    if (isGenerated) {
      // Move past every statement so repeated text resolves to the intended statement.
      start = text.indexOf(anchor, cursor);
      if (start < 0) continue;
      cursor = start + anchor.length;
    } else {
      if (!span) continue;
      const matches = occurrences(text, anchor).filter((offset) =>
        (offset === 0 || text[offset - 1] === "\n") &&
        (offset + anchor.length === text.length || text[offset + anchor.length] === "\n")
      );
      // Keep annotations only for unchanged, unambiguous statements.
      if (matches.length !== 1 || statements.some((item) => item !== statement && item[key] === anchor)) {
        continue;
      }
      [start] = matches;
    }
    const range = span && markColor < 4 && highlightRange(anchor, span, start);
    if (range) ranges.push({ ...range, tone: markColor, evidence: statement });
  }
  showHighlights(byId("reply-preview"), text, ranges, ({ evidence: statement, tone: color }) => {
    const excerpts = statement.email_evidence.flatMap(({ quote_id }) => {
      const quote = state.incoming.quotes.find((item) => item.id === quote_id);
      return quote ? quoteEvidence(quote, color) : [];
    });
    showDialog("Draft reply", statement.rationale, statement.sources, excerpts);
  });
}

function receiveDraft(result) {
  state.phase = "complete";
  state.incoming = result.incoming;
  state.evidence = result.evidence;
  state.saved = result.reply.copies;
  state.generated = result.reply.revision === 0 ? result.reply.copies : null;
  state.copies = { ...state.saved };
  state.revision = result.reply.revision;
  const review = result.evidence.remaining_weak_points;
  const notes = [...review, ...(result.evidence.notices ?? [])];
  byId("review").hidden = notes.length === 0;
  byId("review-points").replaceChildren(...notes.map((point) => {
    const item = document.createElement("li");
    item.textContent = point;
    return item;
  }));
  renderIncoming();
  renderReply();
  status(review.length ? "Draft ready for review." : "Draft ready.");
}

async function checkRun() {
  byId("retry").hidden = true;
  let failures = 0;
  while (state.phase === "generating") {
    let result;
    try {
      result = await api(runUrl(state.runId));
    } catch (error) {
      if (error.status === 404) {
        state = newWorkspace();
        rememberRun(null);
        status("This run could not be found.", true);
        updateControls();
        return;
      }
      failures++;
      if (failures < 3) {
        status("Reconnecting to the run…");
        await new Promise((resolve) => setTimeout(resolve, 750 * failures));
        continue;
      }
      status("Could not check the run. Resume checking to reconnect.", true);
      byId("retry").hidden = false;
      return;
    }
    failures = 0;
    state.method = result.method ?? "agent";
    methodSelect.value = state.method;
    state.classification = result.classification;
    state.metrics = result.metrics ?? null;
    if (result.status === "complete") {
      receiveDraft(result);
    } else if (result.status === "failed") {
      state.phase = "failed";
      if (!incomingText.value && result.original) incomingText.value = result.original;
      status(result.error, true);
    } else {
      status(result.classification ? "Drafting and reviewing reply…" : "Analyzing and classifying email…");
    }
    updateControls();
    if (state.phase === "generating") {
      await new Promise((resolve) => setTimeout(resolve, 750));
    }
  }
}

async function generate() {
  if (incomingText.readOnly || !incomingText.value.trim()) return;
  state = newWorkspace();
  state.phase = "generating";
  status("Analyzing and classifying email…");
  updateControls();
  try {
    const result = await api("/api/runs", {
      email: incomingText.value,
      method: methodSelect.value,
    });
    state.runId = result.run_id;
    rememberRun(state.runId);
    updateControls();
    await checkRun();
  } catch (error) {
    state.phase = "failed";
    status(error.message, true);
    updateControls();
  }
}

async function sync() {
  if (byId("sync").disabled) return;
  const source = state.languages.reply;
  const target = otherLanguage(source);
  const sameLanguage = state.evidence.reply_translation_status === "not_needed" ||
    state.evidence.reply_language.toLowerCase() === "english";
  if (isDirty(target) && !window.confirm("Replace the unsynced edits in the other copy?")) return;
  state.syncing = true;
  updateControls();
  status(sameLanguage ? "Saving English edits…" : "Syncing changes to the other language…");
  try {
    const result = await api(runUrl(state.runId) + "/sync", {
      source,
      text: state.copies[source],
      revision: state.revision,
    });
    state.saved = result.copies;
    state.copies = { ...result.copies };
    state.revision = result.revision;
    state.metrics = result.metrics ?? state.metrics;
    status(sameLanguage ? "English edits saved." : "Both language versions are up to date.");
  } catch (error) {
    state.metrics = error.metrics ?? state.metrics;
    status(error.message, true);
    if (error.status === 409) {
      try {
        const run = await api(runUrl(state.runId));
        const latest = run.reply;
        for (const language of ["original", "english"]) {
          if (!isDirty(language)) state.copies[language] = latest.copies[language];
        }
        state.saved = latest.copies;
        state.revision = latest.revision;
        state.metrics = run.metrics ?? state.metrics;
        if (state.editing) replyText.value = state.copies[source];
        status("Loaded the latest saved copies. Review your edits and sync again.");
      } catch {
        status("Could not load the latest copies. Try syncing again.", true);
      }
    }
  } finally {
    state.syncing = false;
    renderReply();
    updateControls();
  }
}

incomingText.addEventListener("input", updateControls);
replyText.addEventListener("input", () => {
  state.copies[state.languages.reply] = replyText.value;
  updateControls();
});
byId("generate").addEventListener("click", generate);
byId("retry").addEventListener("click", checkRun);
byId("reset").addEventListener("click", () => {
  if (["original", "english"].some(isDirty) && !window.confirm("Discard your unsynced edits?")) return;
  state = newWorkspace();
  rememberRun(null);
  incomingText.value = "";
  byId("review").hidden = true;
  byId("review").open = false;
  status("");
  updateControls();
  incomingText.focus();
});
byId("edit").addEventListener("click", () => {
  state.editing = !state.editing;
  updateControls();
  if (state.editing) {
    replyText.value = state.copies[state.languages.reply];
    replyText.focus();
  } else {
    renderReply();
  }
});
byId("sync").addEventListener("click", sync);
for (const button of languageButtons) {
  button.addEventListener("click", () => {
    const pane = button.parentElement.dataset.pane;
    const language = button.dataset.language;
    state.languages[pane] = language;
    if (pane === "incoming") {
      renderIncoming();
    } else if (state.editing) {
      replyText.value = state.copies[language];
    } else {
      renderReply();
    }
    updateControls();
  });
}

const savedRunId = location.hash.slice(1);
if (/^run-[a-zA-Z0-9_]+$/.test(savedRunId)) {
  state.runId = savedRunId;
  state.phase = "generating";
  status("Loading the saved run…");
  checkRun();
}
updateControls();

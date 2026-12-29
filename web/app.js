// Support Assistant browser client.
//
// The server owns all state and decisions.  This page keeps only the session
// id, the visible transcript and local edits to support drafts (which are
// never sent anywhere).  All text is rendered with textContent; links are
// accepted only as https URLs supplied by the server.

"use strict";

const state = { sessionId: null, status: null, busy: false };

const $ = (id) => document.getElementById(id);

function el(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text !== undefined && options.text !== null) node.textContent = String(options.text);
  if (options.attrs) {
    for (const [key, value] of Object.entries(options.attrs)) node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.appendChild(child);
  return node;
}

function safeHref(url) {
  try {
    // Keep the exact server-supplied string so the published URL is preserved.
    return new URL(url).protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

function externalLink(url, text, className) {
  const href = safeHref(url);
  if (!href) return el("span", { text });
  return el("a", {
    className,
    text,
    attrs: { href, target: "_blank", rel: "noopener noreferrer" },
  });
}

function formatDate(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!match) return iso || "unknown date";
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${Number(match[3])} ${months[Number(match[2]) - 1]} ${match[1]}`;
}

// --- API ------------------------------------------------------------------

async function api(path, body) {
  const options = body === undefined
    ? { method: "GET" }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let response;
  try {
    response = await fetch(path, { ...options, credentials: "same-origin", cache: "no-store" });
  } catch {
    return { ok: false, status: 0, data: { error: { kind: "network", message: "The local server could not be reached." } } };
  }
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  return { ok: response.ok, status: response.status, data };
}

// --- Status ---------------------------------------------------------------

function renderStatus(status) {
  const model = status.model;
  const search = status.search;
  const directory = status.directory;

  const pillModel = $("pill-model");
  pillModel.dataset.tone = model.mode;
  $("pill-model-v").textContent = model.mode === "live" ? `Live · ${model.model}` : "Offline · scripted";

  const pillSearch = $("pill-search");
  const liveSearch = search.mode === "live";
  pillSearch.dataset.tone = liveSearch ? "live" : search.synthetic ? "synthetic" : "off";
  $("pill-search-v").textContent = search.label;

  $("st-model-label").textContent = model.label;
  $("st-model-id").textContent = model.mode === "live"
    ? "Message text is sent to Anthropic for interpretation."
    : "No model is called.  Only scripted messages are recognised.";

  $("st-search-label").textContent = search.label;
  $("st-search-note").textContent = liveSearch
    ? "Searches My OpenText for product documentation. The temporary connection closes after 30 minutes without a lookup."
    : search.mode === "synthetic"
    ? "Question-driven search over an offline fixture.  Results are synthetic, not OpenText data."
    : search.synthetic
      ? "Simulated outcome for demonstration.  Not a live search."
      : "No knowledge base articles are searched or read.";

  $("st-directory").textContent =
    `Snapshot observed ${formatDate(directory.observed)} · ${directory.product_count} products`;
  const link = $("st-directory-link");
  const href = safeHref(directory.source || "");
  if (href) link.setAttribute("href", href); else link.hidden = true;

  $("live-banner").hidden = !model.sends_text_to_provider;
  $("data-notice").textContent = "Anthropic interprets your messages." +
    (liveSearch ? " My OpenText receives the product and keywords." : "") +
    (model.synthesis ? " Anthropic may also receive public manual passages for an answer." : "");
  if (model.synthesis) {
    $("st-model-id").textContent = "Public manual answers use " + model.synthesis +
      ". Each answer can require a second API call.";
  }
  const check = status.portal_check;
  $("portal-panel").hidden = !check && !liveSearch;
  $("portal-result").textContent = check?.message || "";
  if (liveSearch) {
    $("portal-heading").textContent = "My OpenText connection";
    $("portal-result").textContent = "The first search opens Chrome.";
    $("portal-instructions").textContent =
      "Sign in there and leave the window open. Refreshing this tab starts a new chat and keeps the temporary sign-in. Disconnect to close the window.";
    $("portal-continue").onclick = () => updatePortal("continue");
    $("portal-disconnect").onclick = () => updatePortal("disconnect");
  }
  $("portal-guide").replaceChildren();
  if (check?.url) {
    $("portal-guide").appendChild(externalLink(check.url, check.title, "small"));
  }
  const tryStarTeam = $("try-starteam");
  tryStarTeam.hidden = !liveSearch && model.mode !== "live";
  tryStarTeam.onclick = () => {
    const field = $("message");
    if (!field.value && !state.busy) {
      field.value = "How do I compare two folders in StarTeam before merging them?";
      updateCounter();
    }
    field.focus();
  };
  $("message").maxLength = status.limits.max_message_chars;
  updateCounter();

  const panel = $("script-panel");
  const container = $("script");
  container.replaceChildren();
  if (status.examples && status.examples.length) {
    panel.hidden = false;
    const groups = new Map();
    for (const example of status.examples) {
      if (!groups.has(example.group)) groups.set(example.group, []);
      groups.get(example.group).push(example);
    }
    for (const [group, examples] of groups) {
      const section = el("div", { className: "script-group" }, [el("h3", { text: group })]);
      for (const example of examples) {
        const button = el("button", {
          className: "script-btn" + (group === "Failure simulation" ? " failure"
            : group === "Synthetic retrieval" ? " synthetic" : ""),
          attrs: { type: "button" },
        }, [el("span", { className: "script-label", text: example.label }), el("span", { text: example.text })]);
        button.addEventListener("click", () => send(example.text));
        section.appendChild(button);
      }
      container.appendChild(section);
    }
  } else {
    panel.hidden = true;
  }
}

function setLastRequest(text, tone) {
  const node = $("st-last");
  node.textContent = text;
  node.className = tone === "error" ? "status-err" : tone === "ok" ? "status-ok" : "muted";
  $("pill-model").dataset.tone = tone === "error" ? "error" : state.status.model.mode;
}

// --- Transcript -------------------------------------------------------------

function appendToLog(node) {
  const empty = $("empty");
  if (empty) empty.remove();
  const log = $("log");
  log.appendChild(node);
  // Show the start of a long answer, keeping short exchanges together.
  const top = node.getBoundingClientRect().top - log.getBoundingClientRect().top + log.scrollTop;
  log.scrollTop = Math.max(0, top - 12);
}

function addUserMessage(text) {
  appendToLog(el("div", { className: "msg msg-user" }, [
    el("span", { className: "msg-who", text: "You" }),
    el("div", { className: "bubble", text }),
  ]));
}

function resourceCard(resource, source) {
  const badges = [el("span", { className: "badge badge-ok", text: "✓ Verified directory link" })];
  if (resource.access_note) {
    badges.push(el("span", { className: "badge badge-warn", text: resource.access_note }));
  }
  if (resource.general_support) {
    badges.push(el("span", { className: "badge badge-info", text: "General support" }));
  }
  const title = source && source.product_name
    ? `${source.product_name} · ${resource.label}`
    : resource.label;
  const card = el("div", { className: "card" }, [
    el("div", { className: "card-head" }, [el("span", { className: "card-title", text: title }), ...badges]),
    el("div", { className: "url", text: resource.url }),
    el("div", { className: "card-actions" }, [externalLink(resource.url, "Open link ↗", "link-btn")]),
  ]);
  if (source) card.appendChild(attribution(source));
  return card;
}

function attribution(source) {
  const line = el("div", { className: "attribution" });
  line.appendChild(document.createTextNode("Source: "));
  if (source.product_page) {
    line.appendChild(externalLink(source.product_page, `${source.product_name} product page (${source.product_id})`));
  } else {
    line.appendChild(document.createTextNode(source.product_name || ""));
  }
  line.appendChild(document.createTextNode(` · ${source.label}, observed ${formatDate(source.observed)}.  Not a live directory check.`));
  return line;
}

function callout(kind, label, text) {
  return el("div", { className: `callout callout-${kind}` }, [
    el("strong", { text: label }),
    el("span", { text }),
  ]);
}

function handoffEditor(text) {
  const textarea = el("textarea", { attrs: { "aria-label": "Editable support summary", spellcheck: "true" } });
  textarea.value = text;
  const copy = el("button", { className: "btn btn-small", text: "Copy", attrs: { type: "button" } });
  const reset = el("button", { className: "btn btn-small", text: "Reset draft", attrs: { type: "button" } });
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(textarea.value);
      copy.textContent = "Copied";
    } catch {
      textarea.select();
      copy.textContent = "Press Ctrl+C";
    }
    setTimeout(() => { copy.textContent = "Copy"; }, 1600);
  });
  reset.addEventListener("click", () => { textarea.value = text; });
  return el("div", { className: "card handoff" }, [
    el("div", { className: "card-head" }, [
      el("span", { className: "card-title", text: "Support summary" }),
      el("span", { className: "badge badge-info", text: "Editable draft" }),
      el("span", { className: "badge badge-warn", text: "Not submitted" }),
    ]),
    textarea,
    el("div", { className: "card-actions" }, [copy, reset]),
    el("div", { className: "handoff-foot", text: "Edits stay in this browser.  The assistant has no submit action; send the summary through your normal support channel." }),
  ]);
}

function metaLine(meta) {
  if (!meta) return null;
  const parts = [meta.mode === "live" ? (meta.model || "live model") : "Offline scripted extractor", `${meta.latency_ms} ms`];
  if (meta.usage && meta.usage.input_tokens != null) {
    parts.push(`${meta.usage.input_tokens} in / ${meta.usage.output_tokens} out tokens`);
  }
  return el("div", { className: "meta", text: parts.join(" · ") });
}

function publicExample(ref) {
  const citation = el("div", { className: "attribution" }, [
    externalLink(ref.url, ref.label),
    document.createTextNode(` · Reviewed ${formatDate(ref.reviewed)}`),
  ]);
  return el("div", { className: "card public-reference" }, [
    el("div", { className: "card-head" }, [
      el("span", { className: "badge badge-info", text: ref.evidence || "Public example" }),
      el("span", { className: "card-title", text: ref.title }),
    ]),
    el("p", { text: ref.summary }),
    citation,
  ]);
}

// Outgoing search terms and how the search went.  Synthetic and live are
// labelled separately. Only plain text is rendered from documentation matches.
function retrievalLine(retrieval) {
  const label = retrieval.synthetic ? "Synthetic search" : "Live search";
  const parts = [el("span", { className: `badge ${retrieval.synthetic ? "badge-synthetic" : "badge-info"}`, text: label })];
  parts.push(el("span", {
    text: retrieval.query
      ? `Search sent: "${retrieval.query}"`
      : "No search was sent.",
  }));
  return el("div", { className: "retrieval" }, parts);
}

// Steps come only from reviewed or synthetic guidance configuration,
// selected by exact URL.  Each card names its source and applicability.
function guidanceCard(guide) {
  const reviewed = guide.evidence === "reviewed";
  const steps = el("ol", { className: "steps" }, guide.steps.map((s) => el("li", { text: s })));
  const children = [
    el("div", { className: "card-head" }, [
      el("span", {
        className: `badge ${reviewed ? "badge-ok" : "badge-synthetic"}`,
        text: reviewed ? "Reviewed guidance" : "Synthetic guidance",
      }),
      el("span", { className: "card-title", text: guide.title }),
    ]),
    steps,
  ];
  for (const note of guide.notes) children.push(callout("warn", "Note", note));
  children.push(el("p", { className: "applicability", text: guide.applicability }));
  const cite = el("div", { className: "attribution" }, [
    document.createTextNode("Source: "),
    externalLink(guide.citation.url, guide.citation.label),
    document.createTextNode(reviewed
      ? ` · Reviewed ${formatDate(guide.citation.reviewed)}`
      : " · Synthetic test data, not an OpenText document"),
  ]);
  children.push(cite);
  return el("div", { className: `card guidance${reviewed ? "" : " guidance-synthetic"}` }, children);
}

function answerCard(answer) {
  const items = answer.points.map(point => {
    const evidence = el("details", { className: "evidence" }, [
      el("summary", { text: "Supporting passage" }),
      el("blockquote", { text: point.quote }),
    ]);
    return el("li", {}, [
      answer.outcome === "answer" ? el("div", { text: point.text }) : null,
      externalLink(point.url, point.title, "small"), evidence,
    ]);
  });
  return el("div", { className: "card ai-answer" }, [
    el("div", { className: "card-head" }, [
      el("span", { className: "badge badge-info", text: "AI synthesis" }),
      el("span", { className: "muted small", text: "Check the cited passages for your release." }),
    ]),
    el(answer.outcome === "answer" ? "ol" : "ul", { className: "steps" }, items),
  ]);
}

function manualCard(item) {
  const children = [
    el("div", { className: "card-head" }, [
      el("span", { className: "badge badge-info", text: "OpenText documentation" }),
      el("span", { className: "small muted", text: new URL(item.url).hostname }),
    ]),
    externalLink(item.url, item.title, "card-title"),
  ];
  if (item.excerpt) {
    children.push(el("p", { className: "small", text: item.excerpt }));
    children.push(el("span", { className: "muted small", text: "Search excerpt · Check the full manual before applying changes." }));
  }
  return el("div", { className: "card guidance" }, children);
}

// A reviewed source awaiting a version match.
function citationCard(cite) {
  const reviewed = cite.evidence === "reviewed";
  return el("div", { className: `card guidance${reviewed ? "" : " guidance-synthetic"}` }, [
    el("div", { className: "card-head" }, [
      el("span", {
        className: `badge ${reviewed ? "badge-ok" : "badge-synthetic"}`,
        text: reviewed ? "Reviewed source" : "Synthetic source",
      }),
      el("span", { className: "badge badge-warn", text: cite.version_scoped ? "Version specific" : "Steps withheld" }),
      el("span", { className: "card-title", text: cite.title }),
    ]),
    el("p", { className: "applicability", text: cite.note }),
    el("div", { className: "attribution" }, [
      document.createTextNode("Source: "),
      externalLink(cite.url, cite.label),
      document.createTextNode(reviewed
        ? ` · Content reviewed ${formatDate(cite.reviewed)}`
        : " · Synthetic test data, not an OpenText document"),
    ]),
  ]);
}

function addAssistantTurn(view) {
  const children = [
    el("span", { className: "msg-who", text: "Assistant" }),
    el("div", { className: "bubble", text: view.message }),
  ];
  if (view.retrieval) children.push(retrievalLine(view.retrieval));
  for (const guide of view.guidance || []) children.push(guidanceCard(guide));
  for (const cite of view.citations || []) children.push(citationCard(cite));
  if (view.synthesis?.points?.length) {
    children.push(answerCard(view.synthesis));
    children.push(el("details", { className: "manual-list" }, [
      el("summary", { text: "All matching manuals (" + view.manuals.length + ")" }),
      ...view.manuals.map(manualCard),
    ]));
  } else {
    for (const item of view.manuals || []) children.push(manualCard(item));
  }
  if (view.resource) {
    if (view.public_reference) children.push(publicExample(view.public_reference));
    children.push(resourceCard(view.resource, view.source));
  } else if (view.source && view.action !== "clarify") {
    children.push(attribution(view.source));
  }
  if (view.lifecycle_note) children.push(callout("warn", "Support status", view.lifecycle_note));
  if (view.search && view.search.note) {
    const synthetic = view.retrieval ? view.retrieval.synthetic : view.search.synthetic;
    children.push(callout(synthetic ? "synthetic" : "info",
      synthetic ? "Search limitation (synthetic)" : "Search limitation", view.search.note));
  }
  if (view.handoff) children.push(handoffEditor(view.handoff.text));
  if (view.notices && view.notices.length) {
    children.push(el("ul", { className: "notices" }, view.notices.map((n) => el("li", { text: n }))));
  }
  const meta = metaLine(view.meta);
  if (meta) children.push(meta);
  if (view.synthesis) {
    const s = view.synthesis;
    const cost = s.usage ? " · " + s.usage.input_tokens + " in / " + s.usage.output_tokens + " out tokens" : "";
    children.push(el("div", { className: "meta", text: "Public lookup" +
      (s.attempted ? " + " + s.model : "") + " · " + s.latency_ms + " ms" + cost }));
  }
  appendToLog(el("div", { className: "msg msg-assistant" }, children));
}

function addErrorTurn(error, offerReset) {
  const children = [
    el("span", { className: "msg-who", text: "Assistant" }),
    el("div", { className: "bubble", text: error.message || "The request failed." }),
  ];
  if (offerReset) {
    const button = el("button", { className: "btn btn-small", text: "Start a new conversation", attrs: { type: "button" } });
    button.addEventListener("click", () => newConversation());
    children.push(el("div", { className: "card-actions" }, [button]));
  }
  appendToLog(el("div", { className: "msg msg-assistant msg-error" }, children));
}

// --- Actions ----------------------------------------------------------------

function setBusy(busy) {
  state.busy = busy;
  $("new-conversation").disabled = busy;
  $("send").disabled = busy;
  $("send").textContent = busy ? "Sending…" : "Send";
  for (const button of document.querySelectorAll(".script-btn")) button.disabled = busy;
}

// Only the local conversation identifier survives a reload in this tab.
// Chrome handles the separate OpenText session entirely outside this page.
const tabKey = "support-assistant.current";
let portalTimer, portalRevision = 0;
async function updatePortal(action = "status") {
  if (state.status?.search.mode !== "live" || !state.sessionId) return;
  clearTimeout(portalTimer);
  const revision = ++portalRevision;
  const result = await api("/api/portal", { session_id: state.sessionId, action });
  if (revision !== portalRevision) return;
  const phase = result.data?.state || "disconnected";
  $("portal-result").textContent = {
    opening: "Opening Chrome…",
    waiting: "Waiting for sign-in in Chrome.",
    searching: "Searching My OpenText…",
    ready: "Temporary Chrome session open.",
    disconnected: "The next documentation search opens Chrome.",
  }[phase];
  $("portal-wait").hidden = phase !== "waiting";
  $("portal-disconnect").hidden = phase === "disconnected";
  if (state.busy || ["opening", "waiting", "searching"].includes(phase)) {
    portalTimer = setTimeout(updatePortal, 800);
  } else if (phase === "ready") {
    portalTimer = setTimeout(updatePortal, 30000);
  }
}

async function send(text) {
  const message = (text ?? $("message").value).trim();
  if (!message || state.busy) return;
  if (!state.sessionId && !(await newConversation(true))) return;
  setBusy(true);
  addUserMessage(message);
  updatePortal();
  if (text === undefined) $("message").value = "";
  updateCounter();
  const start = performance.now();
  const result = await api("/api/turn", { session_id: state.sessionId, message });
  setBusy(false);
  updatePortal();
  if (result.ok) {
    addAssistantTurn(result.data);
    const outcome = result.data.synthesis?.outcome;
    const label = {
      answer: "Cited answer", clarify: "Follow-up question",
      insufficient: "Insufficient evidence", conflict: "Conflicting manuals",
      refused: "Answer declined", truncated: "Answer incomplete",
      invalid: "Answer unverified", unavailable: "Answer unavailable",
    }[outcome] || (result.data.handoff ? "Support draft" : "OK");
    const failed = ["invalid", "unavailable", "truncated", "refused"].includes(outcome);
    setLastRequest(`${label} · ${Math.round(performance.now() - start)} ms`, failed ? "error" : "ok");
  } else {
    const error = (result.data && result.data.error) || { kind: "unknown", message: "The request failed." };
    addErrorTurn(error, error.kind === "session_not_found" || error.kind === "turn_limit");
    setLastRequest(`Failed · ${error.kind.replace(/_/g, " ")}`, "error");
  }
  if (window.matchMedia("(max-width: 720px)").matches) {
    if (text !== undefined) $("log").closest(".conversation").scrollIntoView({ block: "start" });
  } else {
    $("message").focus({ preventScroll: true });
  }
}

async function newConversation(silent = false) {
  if (state.busy) return false;
  setBusy(true);
  const result = await api("/api/session", state.sessionId ? { replace: state.sessionId } : {});
  setBusy(false);
  if (!result.ok) {
    addErrorTurn((result.data && result.data.error) || { message: "Could not start a conversation." }, false);
    return false;
  }
  state.sessionId = result.data.session_id;
  if (state.status?.search.mode === "live") {
    try { sessionStorage.setItem(tabKey, state.sessionId); } catch { /* Storage disabled. */ }
    updatePortal();
  }
  if (silent) return true;
  $("message").value = "";
  updateCounter();
  const log = $("log");
  log.replaceChildren(el("div", { className: "empty", attrs: { id: "empty" } }, [
    el("h2", { text: "New conversation" }),
    el("p", { text: "The previous conversation was discarded on the server.  Choose an example or ask about an OpenText product." }),
  ]));
  if (state.status) setLastRequest("No requests yet", "none");
  if (!window.matchMedia("(max-width: 720px)").matches) $("message").focus();
  return true;
}

function updateCounter() {
  const input = $("message");
  const limit = input.maxLength > 0 ? input.maxLength : 1000;
  const counter = $("counter");
  counter.textContent = `${input.value.length} / ${limit}`;
  counter.classList.toggle("over", input.value.length >= limit);
}

async function init() {
  const result = await api("/api/status");
  if (!result.ok) {
    addErrorTurn({ message: "The assistant could not load its status.  Is the local server running?" }, false);
    return;
  }
  state.status = result.data;
  renderStatus(result.data);
  if (state.status.search.mode === "live" &&
      performance.getEntriesByType("navigation")[0]?.type === "reload") {
    try { state.sessionId = sessionStorage.getItem(tabKey); } catch { /* Start fresh. */ }
  }
  await newConversation(true);

  $("composer").addEventListener("submit", (event) => { event.preventDefault(); send(); });
  $("message").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send();
    }
  });
  $("message").addEventListener("input", updateCounter);
  $("new-conversation").addEventListener("click", () => newConversation());
  if (!window.matchMedia("(max-width: 720px)").matches) $("message").focus();
}

document.addEventListener("DOMContentLoaded", init);

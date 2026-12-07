const byId = (id) => document.getElementById(id);
const reconnect = byId("reconnect");
const endWhatsApp = byId("end-whatsapp");
const role = document.body.dataset.role;
const lawyer = role === "lawyer";
const status = (text) => { byId("status").textContent = text; };
const formInputs = new Map();
let reviewState;
const fragment = new URLSearchParams(location.hash.slice(1));
let room = fragment.get("room");
const invite = fragment.get("key");
let peer;
let stream;
let recorder;
let ended = false;
let joining = false;
let mediaFailed = false;
let callAttempt = null;
let resetting = false;
let processing = false;
let sharedTurn = null;
let pollTimer;
let pollVersion = 0;
let roomRevision = -1;
let roomSocket;
let roomSocketReady = false;
let nextRoomSocketAttempt = 0;
let answeringPeer;
let rtcConfig = {};
let captionContext;
let captionSource;
let captionNode;
let captionSetup;
let captionDrain;
let captionConsentPending = false;
let captionsAllowed = false;
let finishingCaptions = false;
let captionFailure = "";
let captionGap = false;
let captionProvider = "local";
let captionRoomState;
let agentReviewStarting = false;
let copilotAvailable = false;
let copilotBusy = false;
let syncRoomMatter;
let restoreSavedDraft;
let previewRequest;
let activeLawyerPane = "review";
let copilotUnread = 0;
let clientShared = false;
let whatsappTimer;
let endingCall = false;

function setLawyerPane(pane) {
  if (!lawyer) return;
  activeLawyerPane = pane === "copilot" ? "copilot" : "review";
  const reviewTab = byId("tab-review");
  const copilotTab = byId("tab-copilot");
  const reviewPane = byId("lawyer-pane-review");
  const copilotPane = byId("lawyer-pane-copilot");
  if (!reviewTab || !copilotTab || !reviewPane || !copilotPane) return;
  const isCopilot = activeLawyerPane === "copilot";
  reviewTab.setAttribute("aria-selected", String(!isCopilot));
  copilotTab.setAttribute("aria-selected", String(isCopilot));
  reviewTab.tabIndex = isCopilot ? -1 : 0;
  copilotTab.tabIndex = isCopilot ? 0 : -1;
  reviewPane.hidden = isCopilot;
  copilotPane.hidden = !isCopilot;
  if (isCopilot) {
    copilotUnread = 0;
    const badge = byId("copilot-count");
    if (badge) {
      badge.hidden = true;
      badge.textContent = "0";
    }
    const scroll = copilotPane.closest(".panel-scroll");
    if (scroll) scroll.scrollTop = scroll.scrollHeight;
  }
}

async function requestJson(url, options = {}) {
  return readJsonResponse(await fetch(url, { cache: "no-store", ...options }));
}

async function readJsonResponse(response) {
  if (response.headers.get("content-type")?.includes("application/json")) {
    const result = await response.json();
    if (response.ok) return result;
    const failure = new Error(result.error || "The request failed.");
    failure.status = response.status;
    throw failure;
  }
  const error = new DOMParser().parseFromString(await response.text(), "text/html");
  const failure = new Error(error.querySelector("p")?.textContent || "The request failed.");
  failure.status = response.status;
  throw failure;
}

function roomRequest(body, suffix = "", { stream = false } = {}) {
  const headers = lawyer ? {} : { Authorization: `Bearer ${invite}` };
  let data = body;
  if (body instanceof Blob) {
    headers["Content-Type"] = body.type;
  } else if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    data = JSON.stringify(body);
  }
  const url = `/api/intake/${lawyer ? "rooms" : "client"}/${encodeURIComponent(room)}${suffix}`;
  const options = {
    headers, method: body ? "POST" : "GET", body: data,
  };
  if (stream) {
    headers.Accept = "application/x-ndjson";
    return fetch(url, { cache: "no-store", ...options }).then((response) => response.ok ? response : readJsonResponse(response));
  }
  return requestJson(url, options);
}

function list(id, entries) {
  const element = byId(id);
  const content = JSON.stringify(entries);
  if (element.dataset.content === content) return;
  element.dataset.content = content;
  element.replaceChildren(...entries.map((entry, index) => {
    const item = document.createElement("li");
    if (id === "transcript") item.id = `transcript-turn-${index + 1}`;
    if (typeof entry === "string") {
      item.textContent = entry;
    } else {
      const link = document.createElement("a");
      link.textContent = entry.filename;
      link.href = `/api/matter-documents/${encodeURIComponent(entry.document_id)}/download`;
      const actions = document.createElement("div");
      actions.className = "file-actions";
      if (entry.text_status) {
        const state = document.createElement("small");
        state.textContent = {
          ready: "Text ready", needs_ocr: "Needs OCR", ocr_ready: "OCR ready",
          ocr_partial: "First 6 pages read", unreadable: "Text unavailable",
        }[entry.text_status];
        actions.append(state);
      }
      if (id === "files" && byId("invoice-preview")) {
        const preview = document.createElement("button");
        preview.type = "button";
        preview.className = "secondary";
        preview.textContent = "Preview";
        preview.setAttribute("aria-label", `Preview ${entry.filename}`);
        preview.addEventListener("click", () => { void openUploadPreview(entry); });
        actions.append(preview);
      }
      item.append(link, actions);
    }
    return item;
  }));
}

async function openUploadPreview(entry) {
  const dialog = byId("invoice-preview");
  const title = byId("invoice-preview-title");
  const content = byId("invoice-preview-body");
  previewRequest?.abort();
  const controller = new AbortController();
  previewRequest = controller;
  const url = `/api/matter-documents/${encodeURIComponent(entry.document_id)}`;
  title.textContent = entry.filename;
  byId("invoice-preview-download").href = `${url}/download`;
  content.textContent = "Loading preview…";
  if (!dialog.open) dialog.showModal();
  try {
    const { document: doc, preview } = await requestJson(`${url}/preview`, { signal: controller.signal });
    const nodes = [];
    if (preview.viewer === "pdf") {
      const frame = document.createElement("iframe");
      frame.src = `${url}/file`;
      frame.title = entry.filename;
      nodes.push(frame);
    } else if (preview.viewer === "image") {
      const image = document.createElement("img");
      image.src = `${url}/file`;
      image.alt = entry.filename;
      nodes.push(image);
    }
    const text = doc.content?.trim();
    if (text || !nodes.length) {
      const excerpt = document.createElement("pre");
      excerpt.textContent = text || "Use Download original to inspect the file.";
      nodes.push(excerpt);
    }
    content.replaceChildren(...nodes);
  } catch (error) {
    if (!controller.signal.aborted) content.textContent = error.message;
  }
}

byId("invoice-preview")?.addEventListener("close", () => {
  previewRequest?.abort();
  byId("invoice-preview-body").replaceChildren();
});

function updateQuestions(state) {
  const list = byId("next-questions");
  if (!list) return;
  const available = state.available_follow_ups ?? state.follow_ups ?? (state.follow_up ? [state.follow_up] : []);
  const questions = available.filter(({ field }) => !isFieldChecked(formInputs.get(field))).slice(0, 3);
  const phaseText = {
    collecting: "All fields are ready. End the call when ready to review.",
    ready_for_review: "All fields have suggestions. End the call when ready to review.",
    lawyer_review: "Review the draft below and save it to the matter.",
    saved: "The reviewed draft is in the matter.",
  };
  const nextStep = questions[0]?.question || phaseText[state.phase] || "";
  if (byId("next-step").textContent !== nextStep) byId("next-step").textContent = nextStep;
  const count = byId("question-count");
  count.hidden = !questions.length;
  count.textContent = String(questions.length);
  const signature = JSON.stringify([questions, nextStep]);
  if (list.dataset.content === signature) return;
  list.dataset.content = signature;
  const items = questions.map(({ field, status, question }) => {
    const item = document.createElement("li");
    item.className = "question-card";
    item.dataset.status = status;
    const label = document.createElement("small");
    label.textContent = status === "conflicting" ? `Clarify ${state.form[field].label.toLowerCase()}`
      : state.form[field].label;
    const text = document.createElement("span");
    text.textContent = question;
    item.append(label, text);
    return item;
  });
  if (!items.length && nextStep) {
    const item = document.createElement("li");
    item.className = "panel-empty";
    item.textContent = nextStep;
    items.push(item);
  }
  list.replaceChildren(...items);
}

function isFieldChecked(entry) {
  return Boolean(entry?.input.value && entry.verified === entry.input.value);
}

function updateReviewStates() {
  let checked = 0;
  for (const entry of formInputs.values()) {
    const verified = isFieldChecked(entry);
    const state = verified ? "verified" : entry.status;
    if (verified) checked++;
    entry.row.dataset.status = state;
    entry.badge.textContent = {
      verified: "Checked", suggested: "Suggested", missing: entry.input.value ? "Entered" : "Missing",
      conflicting: "Needs review",
    }[state];
    entry.check.textContent = verified ? "Undo" : "Check";
    entry.check.setAttribute("aria-label", `${verified ? "Undo check of" : "Check"} ${entry.label}`);
    entry.check.setAttribute("aria-pressed", String(verified));
    const prompt = !entry.conflict ? "" : verified
      ? `Checked as ${entry.input.value} against the source.`
      : "The statements disagree. Check the source and enter the confirmed value.";
    entry.evidence.textContent = [entry.citations, prompt, ...entry.hints].filter(Boolean).join(" — ");
    entry.check.disabled = !entry.input.value.trim();
    entry.reset.hidden = entry.status !== "suggested" || entry.input.value === entry.suggestion;
  }
  if (byId("form-progress")) byId("form-progress").textContent = `${checked} of ${formInputs.size} checked`;
  if (reviewState) updateQuestions(reviewState);
}

function updateForm(state) {
  reviewState = state;
  list("transcript", state.turns.map((turn) => turn.speaker
    ? `${turn.speaker === "lawyer" ? "Lawyer" : "Client"} · ${turn.text}` : turn.text));
  const agentStatus = byId("intake-agent-status");
  if (agentStatus && state.agent_status) {
    agentStatus.hidden = false;
    agentStatus.textContent = {
      idle: "Model assist will start with the live transcript.",
      updating: "Model assist is reviewing the conversation.",
      ready: "Model assist is reviewing new statements as they arrive.",
      unavailable: "Model assist is unavailable. Local form suggestions are still active.",
      local: "Local form suggestions are active.",
    }[state.agent_status];
  }
  const runAgent = byId("run-intake-agent");
  if (runAgent) {
    const reviewing = ["queued", "running"].includes(state.agent_review);
    const hasSpeech = state.turns.length || Object.keys(state.caption_interim || {}).length;
    runAgent.disabled = agentReviewStarting || reviewing || !state.agent_configured || !hasSpeech ||
      state.ended || state.ending || !Object.values(state.caption_consent || {}).every(Boolean);
    runAgent.textContent = reviewing || agentReviewStarting ? "Reviewing conversation…" : "Run Agent";
    if (agentStatus && state.agent_review) {
      agentStatus.textContent = {
        queued: "Full review queued.",
        running: "Reviewing the full conversation so far.",
        ready: `Full review complete · ${state.agent_reviewed_turns} statements read.`,
        waiting: "Waiting for a finalized transcript line. Try again after the speaker pauses.",
        unavailable: "The agent could not finish the full review. You can retry.",
      }[state.agent_review];
    }
  }
  const fieldOrder = state.field_order ?? ["client", "other_party", "amount", "sent_date", "due_date"];
  const entries = Object.entries(state.form).sort(([first], [second]) => fieldOrder.indexOf(first) - fieldOrder.indexOf(second));
  for (const [key, field] of entries) {
    if (!formInputs.has(key)) {
      const row = document.createElement("div");
      row.className = "draft-field";
      const heading = document.createElement("div");
      heading.className = "field-heading";
      const controls = document.createElement("div");
      controls.className = "field-input";
      const input = document.createElement("input");
      input.id = `field-${key}`;
      input.maxLength = 250;
      const label = document.createElement("label");
      label.htmlFor = input.id;
      label.textContent = field.label;
      const badge = document.createElement("span");
      badge.className = "field-state";
      const check = document.createElement("button");
      check.type = "button";
      check.className = "secondary";
      check.setAttribute("aria-label", `Check ${field.label.toLowerCase()}`);
      const evidence = document.createElement("small");
      evidence.className = "field-evidence";
      evidence.id = `source-${key}`;
      input.setAttribute("aria-describedby", evidence.id);
      heading.append(label, badge);
      controls.append(input, check);
      const candidates = document.createElement("div");
      candidates.className = "field-options";
      const reset = document.createElement("button");
      reset.type = "button";
      reset.className = "secondary";
      reset.textContent = "Use suggestion";
      row.append(heading, controls, evidence, candidates, reset);
      byId("form").append(row);
      const entry = {
        row, input, evidence, badge, check, candidates, reset, verified: "", status: field.status, values: "",
        label: field.label.toLowerCase(), citations: "", conflict: false, hints: [],
      };
      input.addEventListener("input", () => {
        input.dataset.edited = "true";
        entry.verified = "";
        updateReviewStates();
      });
      check.addEventListener("click", () => {
        entry.verified = entry.verified === input.value ? "" : input.value;
        if (entry.verified) input.dataset.edited = "true";
        updateReviewStates();
      });
      reset.addEventListener("click", () => {
        input.value = entry.suggestion;
        delete input.dataset.edited;
        entry.verified = "";
        updateReviewStates();
      });
      formInputs.set(key, entry);
    }
    const entry = formInputs.get(key);
    const { input } = entry;
    const values = field.candidates.map(({ value }) => value).sort().join("\n");
    if (entry.values !== values && field.status === "conflicting") entry.verified = "";
    entry.values = values;
    entry.status = field.status;
    entry.suggestion = field.value;
    if (!input.dataset.edited && input !== document.activeElement) input.value = field.value;
    const citations = field.candidates.map(({ value, turns, quote }) => {
      const source = turns.length === 1 ? "statement" : "statements";
      return `${value} (${source} ${turns.join(", ")}): “${quote}”`;
    });
    // updateReviewStates() renders these, so the conflict prompt follows the field's checked state.
    entry.citations = citations.join(" · ");
    entry.conflict = citations.length > 1;
    entry.hints = field.hints.map(({ turn, text }) => `Statement ${turn}: ${text}`);
    const choices = field.status === "conflicting" ? field.candidates : [];
    const signature = JSON.stringify(choices);
    if (entry.candidates.dataset.content !== signature) {
      entry.candidates.dataset.content = signature;
      entry.candidates.replaceChildren(...choices.map(({ value, turns }) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary";
        button.textContent = `Use ${value}`;
        button.title = `Source statements ${turns.join(", ")}`;
        button.addEventListener("click", () => {
          input.value = value;
          input.dataset.edited = "true";
          entry.verified = "";
          updateReviewStates();
        });
        return button;
      }));
    }
  }
  updateReviewStates();
  copilotAvailable = Boolean(state.agent_configured);
  updateCopilotControls();
  if (state.saved) {
    byId("saved").href = `/api/matter-documents/${encodeURIComponent(state.saved)}/download`;
    byId("saved").hidden = false;
  }
}

byId("run-intake-agent")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  agentReviewStarting = true;
  button.disabled = true;
  button.textContent = "Reviewing conversation…";
  try {
    await roomRequest({ action: "agent_review" });
    agentReviewStarting = false;
    await poll();
  } catch (error) {
    agentReviewStarting = false;
    button.disabled = false;
    button.textContent = "Run Agent";
    byId("intake-agent-status").textContent = error.message;
  }
});

function updateCopilotControls() {
  const disabled = !copilotAvailable || copilotBusy || !room;
  for (const control of document.querySelectorAll("#copilot-send, #copilot-query, [data-query]")) {
    control.disabled = disabled;
  }
  const emptyNote = byId("copilot-empty-note");
  const statusEl = byId("copilot-status");
  if (!room) {
    if (emptyNote) emptyNote.textContent = "Create an invitation and connect with the client to start using Copilot.";
  } else if (!copilotAvailable) {
    if (emptyNote) emptyNote.textContent = "Copilot requires a configured local or hosted intake model. Rule-based intake review remains active.";
    if (statusEl && !statusEl.textContent) statusEl.textContent = "Copilot unavailable (no intake model configured).";
  } else {
    if (emptyNote) emptyNote.textContent = "Ask about uploaded files, transcript statements, or inconsistencies.";
    if (statusEl && statusEl.textContent === "Copilot unavailable (no intake model configured).") statusEl.textContent = "";
  }
}

async function readCopilotStream(response, onEvent) {
  if (!response.headers.get("content-type")?.includes("application/x-ndjson")) {
    return readJsonResponse(response);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result;
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      if (done && buffer.trim()) lines.push(buffer);
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") throw new Error(event.message);
        if (event.type === "result") result = event;
        else onEvent(event);
      }
      if (done) break;
    }
    if (!result) throw new Error("Copilot lost its connection before the answer finished.");
    return result;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

async function askCopilot(question) {
  if (!question || copilotBusy || !copilotAvailable) return;
  setLawyerPane("copilot");
  const empty = byId("copilot-empty");
  if (empty) empty.hidden = true;
  const log = byId("copilot-log");
  const prompt = document.createElement("p");
  prompt.className = "copilot-question";
  prompt.textContent = question;
  const activity = document.createElement("details");
  activity.className = "copilot-activity";
  activity.dataset.state = "working";
  activity.open = true;
  const summary = document.createElement("summary");
  summary.textContent = "Starting Copilot…";
  const steps = document.createElement("ol");
  steps.className = "copilot-steps";
  activity.append(summary, steps);
  const answer = document.createElement("p");
  answer.className = "copilot-answer";
  answer.hidden = true;
  answer.setAttribute("aria-busy", "true");
  log.append(prompt, activity, answer);
  byId("copilot-status").textContent = summary.textContent;
  copilotBusy = true;
  updateCopilotControls();
  const scroll = log.closest(".panel-scroll");
  scroll.scrollTop = scroll.scrollHeight;
  try {
    const fields = Object.fromEntries([...formInputs].map(([key, { input }]) => [key, input.value]));
    const stream = await roomRequest({ query: question, fields }, "/copilot", { stream: true });
    const response = await readCopilotStream(stream, (event) => {
      const followLatest = scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 30;
      if (event.type === "progress") {
        const step = document.createElement("li");
        step.textContent = event.message;
        steps.append(step);
        summary.textContent = event.message;
        byId("copilot-status").textContent = event.message;
      } else if (event.type === "delta") {
        answer.hidden = false;
        answer.append(event.text);
      }
      if (followLatest) scroll.scrollTop = scroll.scrollHeight;
    });
    answer.hidden = false;
    answer.textContent = response.answer;
    activity.dataset.state = "done";
    if (steps.childElementCount) {
      summary.textContent = "Answer ready";
    } else {
      activity.remove();
    }
    const citations = document.createElement("div");
    citations.className = "copilot-citations";
    for (const source of response.sources) {
      const link = document.createElement("a");
      link.textContent = `${source.id} · ${source.label}`;
      if (source.document_id) {
        link.href = `/api/matter-documents/${encodeURIComponent(source.document_id)}/download`;
      } else {
        link.href = `#transcript-turn-${source.turn}`;
        link.addEventListener("click", (event) => {
          event.preventDefault();
          const target = byId(`transcript-turn-${source.turn}`);
          if (!target) return;
          const toggle = byId("transcript-toggle");
          if (toggle.getAttribute("aria-expanded") === "false") toggle.click();
          target.closest("details").open = true;
          target.tabIndex = -1;
          target.focus();
          target.scrollIntoView({ block: "nearest" });
        });
      }
      citations.append(link);
    }
    if (citations.childElementCount) log.append(citations);
    scroll.scrollTop = scroll.scrollHeight;
    byId("copilot-status").textContent = "";
    if (activeLawyerPane !== "copilot") {
      copilotUnread++;
      const badge = byId("copilot-count");
      if (badge) {
        badge.textContent = String(copilotUnread);
        badge.hidden = false;
      }
    }
  } catch (error) {
    activity.dataset.state = "error";
    summary.textContent = answer.hidden ? "Copilot could not answer" : "Answer incomplete";
    byId("copilot-status").textContent = error.message;
  } finally {
    answer.setAttribute("aria-busy", "false");
    copilotBusy = false;
    updateCopilotControls();
    if (!ended) await poll();
  }
}

byId("copilot-form")?.addEventListener("submit", (event) => {
  event.preventDefault();
  const input = byId("copilot-query");
  const question = input.value.trim();
  if (!question) return;
  input.value = "";
  void askCopilot(question);
});
for (const shortcut of document.querySelectorAll("[data-query]")) {
  shortcut.addEventListener("click", () => { void askCopilot(shortcut.dataset.query); });
}

function setStageBadge(stateName, label) {
  const badge = byId("stage-badge");
  if (!badge) return;
  badge.dataset.state = stateName;
  badge.textContent = label;
}

function updateClientSteps(state) {
  if (lawyer || !byId("client-steps")) return;
  const hasFiles = Boolean(state?.files?.length);
  const inCall = peer?.connectionState === "connected";
  clientShared ||= Boolean(state?.captions?.some(({ speaker }) => speaker === "client"));
  const stepUpload = byId("step-upload");
  const stepCall = byId("step-call");
  const stepShare = byId("step-share");
  if (stepUpload) stepUpload.dataset.step = hasFiles ? "done" : "active";
  if (stepCall) stepCall.dataset.step = state?.ended ? "done" : inCall ? "done" : hasFiles || state?.offer ? "active" : "pending";
  if (stepShare) stepShare.dataset.step = clientShared ? "done" : inCall ? "active" : "pending";
}

function stopCall() {
  if (ended) return;
  ended = true;
  roomSocket?.close();
  releaseMedia();
  setStageBadge("ended", "Ended");
  if (lawyer) {
    byId("save").disabled = false;
  } else {
    (byId("upload-submit") || byId("upload").querySelector("button")).disabled = true;
    byId("file").disabled = true;
    byId("consent").disabled = true;
    if (byId("upload-retry")) byId("upload-retry").hidden = true;
    updateClientSteps({ files: new Array(byId("files")?.childElementCount || 0), ended: true });
  }
  byId("join").disabled = true;
  byId("end").disabled = true;
  if (endWhatsApp) endWhatsApp.disabled = true;
  if (reconnect) reconnect.disabled = true;
  status(lawyer ? "Call ended. Review the draft and save it to the matter." : "The consultation has ended. Your lawyer can now review and save the draft.");
}

function showWhatsAppStatus(state) {
  const notice = byId("whatsapp-status");
  if (!notice || !state.whatsapp_status) return;
  notice.hidden = false;
  const result = state.whatsapp_status;
  notice.textContent = {
    waiting: "WhatsApp will send the fictional draft after the final captions finish.",
    sending: "Sending the fictional draft to the configured WhatsApp chat…",
    submitted: "Draft submitted to WhatsApp. Check your chat for the document.",
    acknowledged: "WhatsApp acknowledged the draft. Check your chat for the document.",
    delivered: "Draft delivered to WhatsApp.",
    read: "Draft delivered to WhatsApp.",
    failed: "WhatsApp could not send the draft. You can still save and download it.",
  }[result] ?? "WhatsApp could not confirm the send. Check your chat before trying again.";
  if (state.ended && result === "sending") {
    whatsappTimer = setTimeout(async () => {
      try {
        showWhatsAppStatus(await roomRequest());
      } catch {
        showWhatsAppStatus({ whatsapp_status: "unknown" });
      }
    }, 1500);
  }
}

function releaseMedia() {
  stopCaptions();
  captionContext?.close().catch(() => {});
  captionContext = null;
  captionSetup = null;
  if (recorder?.state === "recording") recorder.stop();
  peer?.close();
  peer = null;
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
  byId("local").srcObject = null;
  byId("remote").srcObject = null;
  byId("stage")?.removeAttribute("data-playing");
  byId("play-remote").hidden = true;
  updateMediaControls();
}

function stopCaptions() {
  captionSource?.disconnect();
  captionNode?.disconnect();
  captionSource = null;
  captionNode = null;
}

function takeCaptionPacket(waiting, streaming) {
  const first = waiting.shift();
  if (!streaming || !waiting.length) return first;
  const headerSize = 44;
  const rate = new DataView(first.bytes).getUint32(24, true);
  const chunks = [first.bytes];
  let size = first.bytes.byteLength;
  while (waiting.length) {
    const { bytes } = waiting[0];
    if (size + bytes.byteLength - 2 * headerSize > rate * 2) break;
    chunks.push(bytes);
    size += bytes.byteLength - headerSize;
    waiting.shift();
  }
  if (chunks.length === 1) return first;
  const packet = new Uint8Array(size);
  packet.set(new Uint8Array(first.bytes));
  let offset = first.bytes.byteLength;
  for (const chunk of chunks.slice(1)) {
    packet.set(new Uint8Array(chunk, headerSize), offset);
    offset += chunk.byteLength - headerSize;
  }
  const header = new DataView(packet.buffer);
  header.setUint32(4, size - 8, true);
  header.setUint32(40, size - headerSize, true);
  return { bytes: packet.buffer };
}

function setCaptionDeliveryStatus() {
  if (!captionNode || ended || finishingCaptions) return;
  const label = byId("caption-status");
  label.dataset.error = String(Boolean(captionFailure || captionGap));
  label.textContent = captionFailure || (captionGap
    ? "Live transcription is on. Some audio could not be delivered."
    : "Live transcription is on.");
}

async function startCaptions(context, media) {
  const waiting = [];
  let sending;
  const streaming = captionProvider === "deepgram";
  try {
    captionSetup ||= context.audioWorklet.addModule("/static/intake-audio.js?v=3");
    await captionSetup;
    if (context !== captionContext || media !== stream || streaming !== (captionProvider === "deepgram")
        || captionNode || ended || finishingCaptions
        || !captionsAllowed || !byId("live-consent").checked) return;
    captionSource = context.createMediaStreamSource(media);
    const node = new AudioWorkletNode(context, "judicex-intake-audio", {
      numberOfOutputs: 1, processorOptions: { includeOverlap: true, streaming },
    });
    captionNode = node;
    async function sendWaiting() {
      while (captionNode === node && waiting.length) {
        const { bytes, overlap } = takeCaptionPacket(waiting, streaming);
        const packet = new Blob([bytes], { type: "audio/wav" });
        const endpoint = streaming ? `/caption?stream=1&packet=${crypto.randomUUID()}` : overlap ? "/caption?overlap=1" : "/caption";
        for (let retry = 0; captionNode === node; retry++) {
          try {
            await roomRequest(packet, endpoint);
            if (captionNode === node) captionFailure = "";
            break;
          } catch (error) {
            if (captionNode !== node || error.status === 409) break;
            if (!streaming || retry >= 2 || (error.status && error.status < 500 && error.status !== 429)) {
              captionGap = true;
              captionFailure = error.message;
              break;
            }
            captionFailure = "Reconnecting transcription. Audio is queued.";
            setCaptionDeliveryStatus();
            await new Promise((resolve) => setTimeout(resolve, 250 * (retry + 1)));
          }
        }
        setCaptionDeliveryStatus();
      }
    }
    node.port.onmessage = ({ data }) => {
      if (captionNode !== node) return;
      if (data === "flushed") {
        if (sending) sending.then(() => captionDrain?.());
        else captionDrain?.();
        return;
      }
      // Keep the original order through brief network stalls or the initial provider connection.
      if (waiting.length >= (streaming ? 75 : 6)) {
        captionGap = true;
        setCaptionDeliveryStatus();
        return;
      }
      waiting.push(data);
      sending ||= sendWaiting().finally(() => { sending = null; });
    };
    captionSource.connect(node);
    // The worklet outputs silence, so keeping it scheduled never plays back the mic.
    node.connect(context.destination);
    setCaptionDeliveryStatus();
  } catch {
    if (context === captionContext && media === stream && !ended) {
      stopCaptions();
      captionFailure = "Live transcription could not access this browser’s microphone audio.";
      byId("caption-status").textContent = captionFailure;
    }
  }
}

async function finishCaptions() {
  if (finishingCaptions) return;
  finishingCaptions = true;
  byId("caption-status").textContent = "Finishing the live transcript…";
  if (captionNode) {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 21000);
      captionDrain = () => { clearTimeout(timer); resolve(); };
      captionNode.port.postMessage("flush");
    });
  }
  captionDrain = null;
  stopCaptions();
  if (!ended) {
    try {
      await roomRequest({ action: "caption_finished" });
    } catch (error) {
      byId("caption-status").textContent = error.message;
    }
  }
}

let transcriptAutoFollow = true;

function updateCaptions(state) {
  if (!byId("live-captions") || !state.caption_consent) return;
  captionRoomState = state;
  const consent = byId("live-consent");
  captionsAllowed = Object.values(state.caption_consent).every(Boolean);
  const provider = state.caption_provider || "local";
  if (provider !== captionProvider && !state.ending) {
    stopCaptions();
    captionProvider = provider;
    captionFailure = "";
  }
  byId("live-captions").hidden = false;
  consent.disabled = captionConsentPending || state.ending || state.ended;
  if (!captionConsentPending) consent.checked = state.caption_consent[role];
  const audioPrivacy = state.caption_cloud
    ? "With both participants’ consent, microphone audio is sent to Deepgram for live transcription."
    : "Both participants must consent. Audio is transcribed on the demo server.";
  byId("caption-privacy").textContent = state.agent_configured
    ? audioPrivacy + " Finalized text goes to the configured intake model."
    : audioPrivacy;
  const interim = byId("caption-interim");
  if (interim) {
    interim.textContent = Object.entries(state.caption_interim || {})
      .map(([speaker, words]) => `${speaker === "lawyer" ? "Lawyer" : "Client"} · ${words}`).join("\n");
    interim.hidden = !interim.textContent;
  }
  const captions = byId("captions");
  const jumpBtn = byId("captions-jump");
  const countBadge = byId("transcript-count");
  if (countBadge) {
    countBadge.hidden = !state.captions.length;
    countBadge.textContent = String(state.captions.length);
  }
  if (captions.childElementCount !== state.captions.length) {
    captions.append(...state.captions.slice(captions.childElementCount).map(({ speaker, text, received_at }) => {
      const line = document.createElement("li");
      const label = document.createElement("span");
      label.className = "caption-speaker";
      label.dataset.speaker = speaker === "lawyer" ? "lawyer" : "client";
      label.textContent = speaker === "lawyer" ? "Lawyer" : "Client";
      line.append(label, " ");
      if (Number.isFinite(received_at)) {
        const clock = new Date(received_at * 1000);
        const time = document.createElement("time");
        time.className = "caption-time";
        time.dateTime = clock.toISOString();
        time.textContent = clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        line.append(time, " ");
      }
      line.append(text);
      return line;
    }));
    if (transcriptAutoFollow) {
      captions.scrollTop = captions.scrollHeight;
      if (jumpBtn) jumpBtn.hidden = true;
    } else if (jumpBtn) {
      jumpBtn.hidden = false;
    }
  }
  if (byId("file-privacy")) byId("file-privacy").hidden = !state.agent_configured;
  const captionStatus = byId("caption-status");
  if (captionStatus) captionStatus.dataset.error = captionFailure || captionGap ? "true" : "false";
  if (state.ended) {
    captionStatus.textContent = "The live transcript has ended.";
  } else if (state.ending) {
    captionStatus.textContent = "Finishing the live transcript…";
    void finishCaptions();
  } else if (!captionsAllowed) {
    stopCaptions();
    captionStatus.textContent = captionFailure || "Waiting for both participants to agree to transcription.";
  } else {
    const connected = peer?.connectionState === "connected";
    if (connected && captionContext && stream && !captionNode) {
      void startCaptions(captionContext, stream);
    }
    captionStatus.textContent = captionFailure || (captionNode
      ? (captionGap ? "Live transcription is on. Some earlier audio was skipped." : "Live transcription is on.")
      : connected ? "Starting live transcription…" : "Transcription will start when the call connects.");
  }
}

byId("captions")?.addEventListener("scroll", () => {
  const captions = byId("captions");
  if (!captions.clientHeight) return;
  const nearBottom = captions.scrollHeight - captions.clientHeight - captions.scrollTop < 28;
  transcriptAutoFollow = nearBottom;
  if (nearBottom && byId("captions-jump")) byId("captions-jump").hidden = true;
});

byId("captions-jump")?.addEventListener("click", () => {
  const captions = byId("captions");
  if (!captions) return;
  transcriptAutoFollow = true;
  captions.scrollTop = captions.scrollHeight;
  byId("captions-jump").hidden = true;
});

byId("transcript-toggle")?.addEventListener("click", () => {
  const panel = byId("transcript-panel");
  const toggle = byId("transcript-toggle");
  if (!panel || !toggle) return;
  const collapsed = panel.classList.toggle("is-collapsed");
  toggle.textContent = collapsed ? "Show" : "Hide";
  toggle.setAttribute("aria-expanded", String(!collapsed));
  if (!collapsed && transcriptAutoFollow) byId("captions").scrollTop = byId("captions").scrollHeight;
});

byId("live-consent")?.addEventListener("change", async (event) => {
  const enabled = event.target.checked;
  captionConsentPending = true;
  event.target.disabled = true;
  if (!enabled) stopCaptions();
  try {
    await roomRequest({ action: "caption_consent", enabled });
    captionFailure = "";
  } catch (error) {
    captionFailure = error.message;
  } finally {
    captionConsentPending = false;
    await poll();
  }
});

function updateClientActions() {
  const consent = byId("consent").checked;
  const recording = recorder?.state === "recording";
  const mic = stream?.getAudioTracks()[0];
  byId("record").disabled = ended || processing || !window.MediaRecorder ||
    (!recording && (!consent || !mic?.enabled || mic.readyState !== "live"));
  byId("share").disabled = !consent || !room || ended || processing || recording;
  byId("turn").readOnly = processing || recording || ended;
}

function updateMediaControls() {
  const mic = stream?.getAudioTracks()[0];
  const camera = stream?.getVideoTracks()[0];
  const micLive = mic?.readyState === "live";
  const camLive = camera?.readyState === "live";
  const micMuted = Boolean(mic && !mic.enabled);
  const camOff = Boolean(camera && !camera.enabled);
  byId("mic").disabled = !micLive || recorder?.state === "recording";
  byId("camera").disabled = !camLive;
  byId("mic").textContent = !mic || mic.enabled ? "Mute mic" : "Unmute mic";
  byId("camera").textContent = !camera || camera.enabled ? "Turn camera off" : "Turn camera on";
  byId("mic").setAttribute("aria-pressed", String(micMuted));
  byId("camera").setAttribute("aria-pressed", String(camOff));
  const mediaState = byId("self-media-state");
  if (mediaState) {
    mediaState.textContent = !micLive && !camLive ? ""
      : `${micMuted ? "Mic muted" : "Mic on"} · ${camOff ? "Cam off" : "Cam on"}`;
  }
  if (!lawyer) updateClientActions();
}

for (const [button, kind] of [["mic", "audio"], ["camera", "video"]]) {
  byId(button).addEventListener("click", () => {
    const track = stream?.getTracks().find((candidate) => candidate.kind === kind);
    if (track) track.enabled = !track.enabled;
    updateMediaControls();
  });
}

async function playRemote() {
  const video = byId("remote");
  const media = video.srcObject;
  if (!media) return;
  try {
    await video.play();
    if (video.srcObject === media) byId("play-remote").hidden = true;
  } catch {
    if (video.srcObject === media) byId("play-remote").hidden = false;
  }
}

byId("play-remote").addEventListener("click", playRemote);
byId("remote").addEventListener("playing", () => {
  if (byId("remote").videoWidth) byId("stage")?.setAttribute("data-playing", "");
});

const fullscreen = byId("fullscreen");
fullscreen?.addEventListener("click", async () => {
  const stage = byId("stage");
  if (document.fullscreenElement) {
    await document.exitFullscreen();
  } else if (stage.classList.contains("is-expanded")) {
    stage.classList.remove("is-expanded");
  } else {
    try {
      await stage.requestFullscreen();
    } catch {
      stage.classList.add("is-expanded");
    }
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") byId("stage")?.classList.remove("is-expanded");
});

async function sendDescription(connection, type, attempt) {
  await connection.setLocalDescription(type === "offer" ? await connection.createOffer() : await connection.createAnswer());
  const config = connection.getConfiguration();
  const relayOnly = config.iceTransportPolicy === "relay";
  const bundledRelay = relayOnly && config.bundlePolicy === "max-bundle";
  const readyToSignal = () => connection.iceGatheringState === "complete" ||
    (bundledRelay && /^a=candidate:.*\btyp relay\b/m.test(connection.localDescription?.sdp || ""));
  if (!readyToSignal()) {
    await new Promise((resolve, reject) => {
      const cleanup = () => {
        connection.removeEventListener("icecandidate", ready);
        connection.removeEventListener("icegatheringstatechange", ready);
        clearTimeout(timeout);
      };
      const timeout = setTimeout(() => {
        cleanup();
        if (!relayOnly && /^a=candidate:/m.test(connection.localDescription?.sdp || "")) {
          resolve();
        } else {
          reject(new Error(relayOnly
            ? "The device could not reach the video relay. Check your network and try again."
            : "Network setup timed out. Check your connection and try joining again."));
        }
      }, bundledRelay ? 15000 : 7500);
      function ready() {
        if (!readyToSignal()) return;
        cleanup();
        resolve();
      }
      connection.addEventListener("icecandidate", ready);
      connection.addEventListener("icegatheringstatechange", ready);
      ready();
    });
  }
  if (peer === connection && !ended) {
    await roomRequest({
      action: type, description: connection.localDescription.toJSON(), call_attempt: attempt,
    });
  }
}

function connectRoomEvents() {
  if (!room || roomSocket || typeof WebSocket !== "function" || Date.now() < nextRoomSocketAttempt) return;
  const url = new URL(`/api/intake/${lawyer ? "rooms" : "client"}/${encodeURIComponent(room)}/events`, location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  let socket;
  try {
    socket = new WebSocket(url);
  } catch {
    nextRoomSocketAttempt = Date.now() + 15000;
    return;
  }
  roomSocket = socket;
  socket.addEventListener("open", () => {
    if (!lawyer && roomSocket === socket) socket.send(invite);
  });
  socket.addEventListener("message", ({ data }) => {
    if (ended || roomSocket !== socket) return;
    let state;
    try {
      state = JSON.parse(data);
    } catch {
      socket.close();
      return;
    }
    if (!Number.isInteger(state?.state_revision)) return;
    roomSocketReady = true;
    poll(state);
  });
  socket.addEventListener("close", () => {
    if (roomSocket !== socket) return;
    const wasReady = roomSocketReady;
    roomSocket = undefined;
    roomSocketReady = false;
    nextRoomSocketAttempt = Date.now() + (wasReady ? 1500 : 15000);
    if (wasReady && !ended) poll();
  });
}

async function poll(pushedState) {
  const version = ++pollVersion;
  clearTimeout(pollTimer);
  try {
    if (!ended) connectRoomEvents();
    const state = pushedState || await roomRequest();
    if (ended || version !== pollVersion) return;
    if (Number.isInteger(state.state_revision)) {
      if (state.state_revision < roomRevision) return;
      roomRevision = state.state_revision;
    }
    const profile = byId("intake-profile");
    if (profile && state.profile) {
      profile.value = state.profile;
      profile.disabled = true;
    }
    if (byId("intake-topic") && state.profile) {
      byId("intake-topic").textContent = state.profile === "land"
        ? "Farm boundary dispute · Use fictional details"
        : "Unpaid invoice demo · Use fictional details";
    }
    rtcConfig = state.rtc_config || {};
    list("files", lawyer ? state.uploads : state.files);
    if (byId("no-files")) byId("no-files").hidden = state.files.length > 0;
    if (byId("shared-files-count")) {
      byId("shared-files-count").hidden = !state.files.length;
      byId("shared-files-count").textContent = String(state.files.length);
    }
    updateClientSteps(state);
    if (lawyer) {
      syncRoomMatter?.(state.matter);
      updateForm(state);
      showWhatsAppStatus(state);
      endWhatsApp.hidden = !state.whatsapp_enabled;
      endWhatsApp.disabled = endingCall || Boolean(state.ending);
    }
    if (state.ended) {
      updateCaptions(state);
      stopCall();
      if (lawyer) {
        if (state.saved && fragment.has("room")) await restoreSavedDraft?.(state.saved);
        history.replaceState(null, "", `${location.pathname}${location.search}#room=${encodeURIComponent(room)}`);
      }
      return;
    }
    const attempt = state.call_attempt ?? null;
    if (callAttempt !== null && attempt !== callAttempt) {
      releaseMedia();
      mediaFailed = false;
      byId("join").textContent = "Rejoin with camera and mic";
      status(lawyer ? "Video restarted. Rejoin, then ask your client to rejoin using the same link."
        : "Video restarted. Rejoin once the lawyer is ready.");
    }
    callAttempt = attempt;
    if (!peer) {
      const canJoin = !lawyer && state.offer && !state.answer && !mediaFailed;
      setStageBadge("waiting", mediaFailed ? "Disconnected" : canJoin ? "Lawyer ready" : "Waiting");
      const waitText = byId("stage-waiting-text");
      if (waitText) waitText.textContent = canJoin ? "Your lawyer is ready to join." : "Waiting to connect.";
    }
    updateCaptions(state);
    if (reconnect) {
      reconnect.hidden = callAttempt === null;
      reconnect.disabled = state.ending || resetting || (!state.offer && !mediaFailed);
    }
    byId("end").disabled = endingCall || Boolean(state.ending);
    byId("join").disabled = joining || Boolean(peer) || resetting || mediaFailed ||
      (lawyer ? Boolean(callAttempt !== null && state.offer)
        : !state.offer || Boolean(callAttempt !== null && state.answer));
    if (lawyer && peer?.localDescription?.type === "offer" && state.answer && !peer.remoteDescription && answeringPeer !== peer) {
      const connection = peer;
      answeringPeer = connection;
      try {
        await connection.setRemoteDescription(state.answer);
      } finally {
        if (answeringPeer === connection) answeringPeer = undefined;
      }
    }
  } catch (error) {
    if (ended || version !== pollVersion) return;
    if (error.status === 404) {
      stopCall();
      if (lawyer) {
        byId("save").disabled = true;
        if (fragment.has("room") && await restoreSavedDraft?.(`intake-${room}`, { archived: true })) return;
        history.replaceState(null, "", `${location.pathname}${location.search}`);
        status("This consultation is unavailable. Reload the page to create a new invitation.");
        return;
      }
    }
    status(error.message);
  } finally {
    if (!ended && !roomSocketReady && version === pollVersion) {
      pollTimer = setTimeout(poll, captionsAllowed && captionNode ? 350 : 900);
    }
  }
}

function mediaJoinErrorMessage(error) {
  return {
    NotAllowedError: "Allow camera and microphone access in your browser, then try again.",
    NotFoundError: "No camera or microphone was found. Connect a device and try again.",
    NotReadableError: "Your camera or microphone is in use by another window or app. Close it and try again.",
  }[error?.name] || error?.message || "Could not start your camera and microphone.";
}

byId("join").addEventListener("click", async () => {
  const attempt = callAttempt;
  joining = true;
  byId("join").disabled = true;
  try {
    if (window.AudioContext && byId("live-captions")) {
      captionFailure = "";
      captionGap = false;
      captionContext = new AudioContext();
      captionContext.resume().catch(() => {});
    }
    if (!navigator.mediaDevices) throw new Error("Open Judicex on localhost or over HTTPS for camera access.");
    const video = rtcConfig.iceServers?.length
      ? { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 15 } }
      : true;
    const media = await navigator.mediaDevices.getUserMedia({
      video, audio: { channelCount: { ideal: 1 }, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    if (ended || attempt !== callAttempt) {
      media.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = media;
    byId("local").srcObject = stream;
    updateMediaControls();

    const connection = new RTCPeerConnection(rtcConfig);
    peer = connection;
    let videoSender;
    for (const track of stream.getTracks()) {
      const sender = connection.addTrack(track, stream);
      if (track.kind === "video") videoSender = sender;
      track.addEventListener("ended", updateMediaControls);
    }
    connection.ontrack = ({ streams }) => {
      const remote = byId("remote");
      const media = streams[0];
      if (peer !== connection || ended || !media || remote.srcObject === media) return;
      remote.srcObject = media;
      playRemote();
    };
    connection.onconnectionstatechange = () => {
      if (peer !== connection || ended) return;
      if (connection.connectionState === "connected") {
        if (rtcConfig.iceServers?.length && videoSender?.getParameters) {
          // Leave uplink headroom for voice and caption packets on mobile links.
          const parameters = videoSender.getParameters();
          if (parameters.encodings?.[0]) {
            Object.assign(parameters.encodings[0], { maxBitrate: 450000, maxFramerate: 15 });
            videoSender.setParameters(parameters).catch(() => {});
          }
        }
        setStageBadge("live", "Live");
        status("Video call connected.");
        if (captionRoomState) updateCaptions(captionRoomState);
      }
      if (connection.connectionState === "disconnected") {
        setStageBadge("waiting", "Reconnecting");
        status("Video connection interrupted.");
      }
      if (connection.connectionState === "failed") {
        mediaFailed = true;
        releaseMedia();
        setStageBadge("waiting", "Disconnected");
        status(callAttempt !== null && reconnect
          ? "Video connection failed. Select Reconnect video to reuse this invitation."
          : "Video connection failed. End the call and create a new invitation to reconnect.");
        poll();
      }
    };

    if (lawyer) {
      setStageBadge("waiting", "Calling");
      await sendDescription(connection, "offer", attempt);
      if (!ended && peer === connection) status("Waiting for the client to join.");
    } else {
      const state = await roomRequest();
      if (peer !== connection || ended) return;
      if ((state.call_attempt ?? null) !== attempt) {
        await poll();
        return;
      }
      setStageBadge("waiting", "Connecting");
      await connection.setRemoteDescription(state.offer);
      await sendDescription(connection, "answer", attempt);
      if (!ended && peer === connection && connection.connectionState !== "connected") {
        status("Connecting to the lawyer…");
      }
    }
  } catch (error) {
    if (!ended && attempt === callAttempt) {
      releaseMedia();
      status(mediaJoinErrorMessage(error));
    }
  } finally {
    joining = false;
    if (!ended && !peer && attempt === callAttempt) void poll();
  }
});

reconnect?.addEventListener("click", async () => {
  resetting = true;
  reconnect.disabled = true;
  byId("join").disabled = true;
  try {
    await roomRequest({ action: "reconnect", call_attempt: callAttempt });
  } catch (error) {
    status(error.message);
  } finally {
    resetting = false;
    await poll();
  }
});

async function endCall(shareToWhatsApp) {
  if (endingCall || ended) return;
  endingCall = true;
  byId("end").disabled = true;
  if (endWhatsApp) endWhatsApp.disabled = true;
  const body = { action: "end" };
  if (shareToWhatsApp) {
    body.whatsapp_draft = {
      fields: Object.fromEntries([...formInputs]
        .filter(([, { input }]) => input.dataset.edited)
        .map(([key, { input }]) => [key, input.value])),
      notes: byId("notes").value,
    };
  }
  try {
    await roomRequest(body);
    endingCall = false;
    await poll();
  } catch (error) {
    endingCall = false;
    await poll();
    status(error.message);
  }
}

byId("end").addEventListener("click", () => void endCall(false));
endWhatsApp?.addEventListener("click", () => void endCall(true));

window.addEventListener("pagehide", () => {
  ended = true;
  roomSocket?.close();
  clearTimeout(pollTimer);
  clearTimeout(whatsappTimer);
  releaseMedia();
});

if (lawyer) {
  const mattersById = new Map();
  const matterSelect = byId("matter");
  const intakeProfile = byId("intake-profile");
  if (intakeProfile && new URLSearchParams(location.search).get("profile") === "land") intakeProfile.value = "land";
  const toggleMatterForm = byId("new-matter-toggle");
  const matterForm = byId("new-matter-form");
  let creatingMatter = false;
  let creatingRoom = false;

  function setMatterStatus(message, error = false) {
    const feedback = byId("matter-status");
    if (!feedback) return;
    feedback.textContent = message;
    feedback.dataset.error = String(error);
  }

  byId("tab-review")?.addEventListener("click", () => setLawyerPane("review"));
  byId("tab-copilot")?.addEventListener("click", () => setLawyerPane("copilot"));
  document.querySelector(".panel-tabs")?.addEventListener("keydown", (event) => {
    const next = {
      ArrowLeft: activeLawyerPane === "review" ? "copilot" : "review",
      ArrowRight: activeLawyerPane === "review" ? "copilot" : "review",
      Home: "review",
      End: "copilot",
    }[event.key];
    if (!next) return;
    event.preventDefault();
    setLawyerPane(next);
    byId(`tab-${next}`).focus();
  });
  byId("copilot-query")?.addEventListener("focus", () => {
    setLawyerPane("copilot");
  });
  const grid = document.querySelector(".workspace-grid");
  const panel = byId("lawyer-side-panel");
  const expandBtn = byId("panel-expand");
  const collapseBtn = byId("panel-collapse");
  const reopenBtn = byId("panel-reopen");
  const mobileLayout = window.matchMedia("(max-width: 760px)");
  let panelCollapsed = false;
  expandBtn?.addEventListener("click", () => {
    if (!grid) return;
    const expanded = grid.classList.toggle("is-panel-expanded");
    expandBtn.setAttribute("aria-pressed", String(expanded));
    expandBtn.textContent = expanded ? "Compact" : "Expand";
  });
  function setPanelCollapsed(collapsed) {
    if (!grid || !panel) return;
    panelCollapsed = collapsed;
    const isMobile = mobileLayout.matches;
    if (isMobile) {
      panel.classList.toggle("is-mobile-collapsed", collapsed);
      grid.classList.remove("is-panel-collapsed");
      if (reopenBtn) reopenBtn.hidden = true;
      collapseBtn.textContent = collapsed ? "Show" : "Hide";
      collapseBtn.setAttribute("aria-expanded", String(!collapsed));
    } else {
      panel.classList.remove("is-mobile-collapsed");
      grid.classList.toggle("is-panel-collapsed", collapsed);
      if (reopenBtn) {
        reopenBtn.hidden = !collapsed;
        reopenBtn.setAttribute("aria-expanded", String(!collapsed));
      }
      collapseBtn.textContent = "Hide";
      collapseBtn.setAttribute("aria-expanded", String(!collapsed));
    }
  }
  collapseBtn?.addEventListener("click", () => {
    setPanelCollapsed(!panelCollapsed);
    if (panelCollapsed && !mobileLayout.matches) reopenBtn?.focus();
  });
  reopenBtn?.addEventListener("click", () => {
    setPanelCollapsed(false);
    collapseBtn?.focus();
  });
  mobileLayout.addEventListener("change", () => setPanelCollapsed(panelCollapsed));

  function updateMatterLink() {
    const matterId = matterSelect.value;
    const matter = mattersById.get(matterId);
    const link = byId("matter-documents");
    link.hidden = !matterId;
    if (matterId) link.href = `/documents?matter=${encodeURIComponent(matterId)}`;
    byId("create").disabled = !matterId || Boolean(room) || creatingMatter || creatingRoom;
    const card = byId("selected-matter-card");
    if (card) {
      card.hidden = !matter;
      if (matter) {
        byId("selected-matter-title").textContent = matter.title;
        byId("selected-matter-meta").textContent = [matter.client_name, matter.area, matter.status].filter(Boolean).join(" · ");
        byId("selected-matter-summary").textContent = matter.summary || "";
      }
      byId("matter-empty").hidden = mattersById.size > 0;
    }
  }

  function rememberMatter(matter) {
    if (!mattersById.has(matter.id)) matterSelect.add(new Option(matter.title, matter.id));
    mattersById.set(matter.id, matter);
  }

  function showMatterForm(open) {
    if (!matterForm) return;
    matterForm.hidden = !open;
    toggleMatterForm.setAttribute("aria-expanded", String(open));
    if (open) byId("new-matter-title").focus();
  }

  syncRoomMatter = (matter) => {
    if (matter?.id) {
      rememberMatter(matter);
      matterSelect.value = matter.id;
    }
    matterSelect.disabled = true;
    if (toggleMatterForm) toggleMatterForm.disabled = true;
    showMatterForm(false);
    updateMatterLink();
  };

  restoreSavedDraft = async (id, { archived = false } = {}) => {
    try {
      const { document: draft } = await requestJson(`/api/matter-documents/${encodeURIComponent(id)}`);
      const meta = draft.metadata || {};
      if (draft.kind !== "draft" || meta.intake_room !== room) return false;
      if (archived) {
        syncRoomMatter(mattersById.get(draft.matter_id));
        byId("saved").href = `/api/matter-documents/${encodeURIComponent(id)}/download`;
        byId("saved").hidden = false;
        status("This consultation has ended. Download the saved draft or open its matter documents.");
        return true;
      }
      if (!meta.reviewed_fields) return false;
      for (const [key, entry] of formInputs) {
        const value = meta.reviewed_fields[key];
        if (typeof value === "string" && !entry.input.dataset.edited) {
          entry.input.value = meta.unresolved_fields?.includes(key) ? "" : value;
          entry.input.dataset.edited = "true";
          if (meta.source_references?.[key]?.checked) entry.verified = entry.input.value;
        }
      }
      if (!byId("notes").value && typeof meta.lawyer_notes === "string") byId("notes").value = meta.lawyer_notes;
      updateReviewStates();
      status("Reviewed draft loaded from the matter.");
      return true;
    } catch {
      if (!archived) status("Draft values could not be loaded. Use Download reviewed draft to view the saved copy.");
      return false;
    }
  };

  matterSelect.addEventListener("change", () => {
    setMatterStatus("");
    updateMatterLink();
  });
  toggleMatterForm?.addEventListener("click", () => {
    setMatterStatus("");
    showMatterForm(matterForm.hidden);
  });
  byId("new-matter-cancel")?.addEventListener("click", () => {
    matterForm.reset();
    showMatterForm(false);
    toggleMatterForm.focus();
  });
  matterForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (room || creatingMatter || creatingRoom) return;
    const submit = byId("new-matter-submit");
    const title = byId("new-matter-title").value.trim();
    if (!title) {
      setMatterStatus("Enter a matter title.", true);
      return;
    }
    creatingMatter = true;
    submit.disabled = true;
    byId("create").disabled = true;
    setMatterStatus("Creating matter…");
    try {
      const { matter } = await requestJson("/api/matters", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title, client_name: byId("new-matter-client").value.trim(),
          area: byId("new-matter-area").value.trim(), summary: byId("new-matter-summary").value.trim(),
        }),
      });
      rememberMatter(matter);
      matterSelect.value = matter.id;
      matterForm.reset();
      showMatterForm(false);
      setMatterStatus("Matter created and selected.");
      byId("create").focus();
    } catch (error) {
      setMatterStatus(error.message, true);
    } finally {
      creatingMatter = false;
      submit.disabled = false;
      updateMatterLink();
    }
  });

  requestJson("/api/state").then(({ matters }) => {
    for (const matter of matters) rememberMatter(matter);
    const wanted = new URLSearchParams(location.search).get("matter");
    if (mattersById.has(wanted)) matterSelect.value = wanted;
    updateMatterLink();
  }).catch((error) => status(error.message)).finally(() => {
    if (room) poll();
  });
  byId("create").addEventListener("click", async () => {
    const matterId = matterSelect.value;
    if (!matterId || room || creatingMatter || creatingRoom) return;
    creatingRoom = true;
    byId("create").disabled = true;
    matterSelect.disabled = true;
    if (toggleMatterForm) toggleMatterForm.disabled = true;
    try {
      const result = await requestJson("/api/intake/rooms", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matter_id: matterId, profile: intakeProfile?.value || "invoice" }),
      });
      room = result.id;
      // Keep the room (never the client key) in the lawyer's URL so a reload rejoins it.
      history.replaceState(null, "", `${location.pathname}${location.search}#room=${encodeURIComponent(room)}`);
      const client = new URL("/intake/client", location.origin);
      client.hash = new URLSearchParams({ room, key: result.invite }).toString();
      byId("invite").value = client;
      byId("invitation").hidden = false;
      syncRoomMatter(mattersById.get(matterId));
      status("Invitation ready. Share the private link with your client, then join the call.");
      poll();
    } catch (error) {
      matterSelect.disabled = false;
      if (toggleMatterForm) toggleMatterForm.disabled = false;
      status(error.message);
    } finally {
      creatingRoom = false;
      updateMatterLink();
    }
  });
  byId("copy").addEventListener("click", async () => {
    byId("invite").select();
    try {
      await navigator.clipboard.writeText(byId("invite").value);
      status("Client invitation copied.");
    } catch {
      status("Use your browser’s copy command to copy the selected link.");
    }
  });
  byId("save").addEventListener("click", async () => {
    byId("save").disabled = true;
    try {
      const fields = Object.fromEntries([...formInputs].map(([key, { input }]) => [key, input.value]));
      const checked = [...formInputs].filter(([, entry]) => isFieldChecked(entry)).map(([key]) => key);
      const result = await roomRequest({
        action: "save", matter_id: matterSelect.value || undefined, fields, checked, notes: byId("notes").value,
      });
      byId("saved").href = `/api/matter-documents/${encodeURIComponent(result.saved)}/download`;
      byId("saved").hidden = false;
      byId("next-step").textContent = "The reviewed draft is in the matter.";
      status("Reviewed draft saved to the matter.");
    } catch (error) {
      status(error.message);
    } finally {
      byId("save").disabled = false;
    }
  });
} else if (room && invite) {
  // Opening a different invitation in this tab only changes the hash, so reload into that room.
  window.addEventListener("hashchange", () => {
    const invitation = new URLSearchParams(location.hash.slice(1));
    if (invitation.get("room") && invitation.get("key")
      && (invitation.get("room") !== room || invitation.get("key") !== invite)) location.reload();
  });
  byId("consent").addEventListener("change", () => {
    updateClientActions();
    updateClientSteps({ files: new Array(byId("files")?.childElementCount || 0), ended });
  });
  const dropzone = byId("dropzone");
  const file = byId("file");
  const fileLabel = dropzone?.querySelector("label");
  const defaultFileLabel = fileLabel?.textContent;
  const selectedInfo = byId("selected-file-info");
  const selectedMeta = byId("selected-file-meta");
  const clearBtn = byId("clear-selected-file");
  const progressWrap = byId("upload-progress-wrap");
  const progressBar = byId("upload-progress");
  const progressText = byId("upload-progress-text");
  const uploadFeedback = byId("upload-feedback");
  const retryBtn = byId("upload-retry");
  let lastFailedFile = null;
  let uploading = false;

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function setUploadFeedback(text, isError = false) {
    if (!uploadFeedback) return;
    uploadFeedback.textContent = text || "";
    uploadFeedback.dataset.error = isError ? "true" : "false";
  }

  function showSelectedFile() {
    const selected = file.files[0];
    if (fileLabel) fileLabel.textContent = selected?.name || defaultFileLabel;
    if (selectedInfo && selectedMeta) {
      selectedInfo.hidden = !selected;
      if (selected) {
        selectedMeta.textContent = `${selected.name} · ${formatBytes(selected.size)}`;
        setUploadFeedback("");
        if (retryBtn) retryBtn.hidden = true;
      }
    }
  }

  function uploadFileWithProgress(selected) {
    return new Promise((resolve, reject) => {
      const form = new FormData();
      form.set("action", "upload");
      form.set("file", selected);
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `/api/intake/client/${encodeURIComponent(room)}`);
      xhr.setRequestHeader("Authorization", `Bearer ${invite}`);
      xhr.timeout = 120000;
      xhr.upload.addEventListener("progress", (event) => {
        if (!progressBar || !progressText || !event.lengthComputable) return;
        const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
        progressBar.value = pct;
        progressText.textContent = `${pct}%`;
      });
      xhr.addEventListener("load", () => {
        if (!xhr.status) {
          reject(new Error("The upload response was unavailable. Try again."));
          return;
        }
        const response = new Response(xhr.responseText || null, {
          status: xhr.status,
          headers: { "Content-Type": xhr.getResponseHeader("content-type") || "text/plain" },
        });
        readJsonResponse(response).then((result) => {
          if (result?.ok) resolve();
          else reject(new Error("The server did not confirm the upload. Try again."));
        }, reject);
      });
      xhr.addEventListener("error", () => reject(new Error("Network error while uploading. Check your connection and retry.")));
      xhr.addEventListener("timeout", () => reject(new Error("The upload timed out. Try again.")));
      xhr.addEventListener("abort", () => reject(new Error("The upload was interrupted.")));
      xhr.send(form);
    });
  }

  async function performUpload(selected) {
    if (uploading || ended) return;
    if (!selected) {
      setUploadFeedback("Select a PDF, DOCX, TXT, PNG, or JPEG file.", true);
      return status("Select a PDF, DOCX, text file, or image.");
    }
    const button = byId("upload-submit") || byId("upload").querySelector("button");
    uploading = true;
    button.disabled = true;
    file.disabled = true;
    if (clearBtn) clearBtn.disabled = true;
    if (retryBtn) retryBtn.hidden = true;
    if (progressWrap && progressBar && progressText) {
      progressWrap.hidden = false;
      progressBar.value = 0;
      progressText.textContent = "0%";
    }
    setUploadFeedback(`Uploading ${selected.name}…`);
    try {
      await uploadFileWithProgress(selected);
      if (progressBar && progressText) {
        progressBar.value = 100;
        progressText.textContent = "100%";
      }
      lastFailedFile = null;
      byId("upload").reset();
      showSelectedFile();
      setUploadFeedback(`✓ ${selected.name} shared with your lawyer.`);
      if (!ended) {
        status("File added to the lawyer’s matter.");
        await poll();
      }
    } catch (error) {
      lastFailedFile = selected;
      if (retryBtn) retryBtn.hidden = ended;
      setUploadFeedback(error.message, true);
      if (!ended) status(error.message);
    } finally {
      uploading = false;
      button.disabled = ended;
      file.disabled = ended;
      if (clearBtn) clearBtn.disabled = ended;
    }
  }

  file.addEventListener("change", () => {
    lastFailedFile = null;
    if (progressWrap) progressWrap.hidden = true;
    showSelectedFile();
  });
  clearBtn?.addEventListener("click", () => {
    byId("upload").reset();
    lastFailedFile = null;
    if (retryBtn) retryBtn.hidden = true;
    if (progressWrap) progressWrap.hidden = true;
    showSelectedFile();
    setUploadFeedback("");
  });
  retryBtn?.addEventListener("click", () => {
    if (lastFailedFile && !ended) void performUpload(lastFailedFile);
  });
  dropzone?.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropzone.classList.add("is-dragging");
  });
  dropzone?.addEventListener("dragleave", () => dropzone.classList.remove("is-dragging"));
  dropzone?.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("is-dragging");
    if (uploading || ended) return;
    if (event.dataTransfer.files.length !== 1) {
      setUploadFeedback("Drop one file at a time.", true);
      status("Choose one file at a time.");
      return;
    }
    file.files = event.dataTransfer.files;
    file.dispatchEvent(new Event("change"));
  });
  byId("upload").addEventListener("submit", async (event) => {
    event.preventDefault();
    await performUpload(byId("file").files[0]);
  });
  byId("share").addEventListener("click", async () => {
    const box = byId("turn");
    const text = box.value.trim();
    if (!text) return status("Enter the words you want to share.");
    if (sharedTurn?.text !== text) sharedTurn = { id: crypto.randomUUID(), text };
    processing = true;
    updateClientActions();
    try {
      await roomRequest({ action: "turn", ...sharedTurn, consent: byId("consent").checked });
      box.value = "";
      sharedTurn = null;
      clientShared = true;
      updateClientSteps({ files: new Array(byId("files").childElementCount), ended });
      status("Statement shared with your lawyer.");
    } catch (error) {
      status(error.message);
    } finally {
      processing = false;
      updateClientActions();
    }
  });
  byId("record").addEventListener("click", () => {
    if (recorder?.state === "recording") {
      recorder.stop();
      return;
    }
    if (byId("turn").value.trim()) return status("Share or clear the current statement before recording.");
    try {
      recorder = new MediaRecorder(new MediaStream(stream.getAudioTracks()));
    } catch {
      status("This browser could not start recording. Type or paste your answer in the statement box.");
      return;
    }
    const recording = recorder;
    const chunks = [];
    let timeout;
    recording.ondataavailable = (event) => chunks.push(event.data);
    recording.onstop = async () => {
      clearTimeout(timeout);
      byId("record").textContent = "Record my answer";
      if (ended || !byId("consent").checked) {
        updateMediaControls();
        return;
      }
      processing = true;
      updateMediaControls();
      status("Transcribing your answer on the local server…");
      try {
        const data = new FormData();
        data.set("consent", "yes");
        data.set("audio", new Blob(chunks, { type: recording.mimeType }), "turn");
        const { text } = await roomRequest(data, "/transcribe");
        if (ended || !byId("consent").checked) return;
        byId("turn").value = text.slice(0, 1200);
        status(text ? "Check the transcription, then share it." : "No speech detected. Try again or type your answer.");
      } catch (error) {
        status(error.message);
      } finally {
        processing = false;
        updateClientActions();
      }
    };
    try {
      recording.start();
    } catch {
      status("The recording could not start. Type or paste your answer in the statement box.");
      return;
    }
    updateMediaControls();
    timeout = setTimeout(() => {
      if (recording.state === "recording") recording.stop();
    }, 20000);
    byId("record").textContent = "Stop and transcribe";
    status("Recording your answer for up to 20 seconds.");
  });
  status("You can upload files while you wait for the lawyer.");
  poll();
} else {
  byId("upload-submit").disabled = true;
  byId("file").disabled = true;
  byId("consent").disabled = true;
  status("Open the consultation link sent by your lawyer.");
  window.addEventListener("hashchange", () => {
    const invitation = new URLSearchParams(location.hash.slice(1));
    if (invitation.get("room") && invitation.get("key")) location.reload();
  });
}

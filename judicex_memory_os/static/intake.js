const byId = (id) => document.getElementById(id);
const reconnect = byId("reconnect");
const role = document.body.dataset.role;
const lawyer = role === "lawyer";
const status = (text) => { byId("status").textContent = text; };
const formInputs = new Map();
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
let rtcConfig = {};
let syncRoomMatter;
let captionContext;
let captionSource;
let captionNode;
let captionSetup;
let captionDrain;
let captionConsentPending = false;
let captionsAllowed = false;
let finishingCaptions = false;
let captionFailure = "";

async function requestJson(url, options = {}) {
  const response = await fetch(url, { cache: "no-store", ...options });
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

function roomRequest(body, suffix = "") {
  const headers = lawyer ? {} : { Authorization: `Bearer ${invite}` };
  let data = body;
  if (body instanceof Blob) {
    headers["Content-Type"] = body.type;
  } else if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    data = JSON.stringify(body);
  }
  return requestJson(`/api/intake/${lawyer ? "rooms" : "client"}/${encodeURIComponent(room)}${suffix}`, {
    headers, method: body ? "POST" : "GET", body: data,
  });
}

function list(id, entries) {
  byId(id).replaceChildren(...entries.map((entry) => {
    const item = document.createElement("li");
    if (typeof entry === "string") {
      item.textContent = entry;
    } else {
      item.className = "upload-item";
      const link = document.createElement("a");
      link.textContent = entry.filename;
      link.href = `/api/matter-documents/${encodeURIComponent(entry.document_id)}/download`;
      item.append(link);
      if (lawyer && id === "files") {
        const previewBtn = document.createElement("button");
        previewBtn.type = "button";
        previewBtn.className = "secondary";
        previewBtn.textContent = "Preview";
        previewBtn.addEventListener("click", () => openUploadPreview(entry));
        item.append(previewBtn);
      }
    }
    return item;
  }));
}

async function openUploadPreview(entry) {
  const panel = byId("invoice-preview");
  const titleEl = byId("invoice-preview-title");
  const downloadEl = byId("invoice-preview-download");
  const bodyEl = byId("invoice-preview-body");
  if (!panel || !bodyEl) return;
  panel.hidden = false;
  titleEl.textContent = entry.filename || "Uploaded document";
  downloadEl.href = `/api/matter-documents/${encodeURIComponent(entry.document_id)}/download`;
  const loading = document.createElement("small");
  loading.textContent = "Loading document preview…";
  bodyEl.replaceChildren(loading);
  try {
    const payload = await requestJson(`/api/matter-documents/${encodeURIComponent(entry.document_id)}/preview`);
    const doc = payload.document || {};
    const preview = payload.preview || {};
    titleEl.textContent = doc.metadata?.uploaded_filename || doc.title || entry.filename || "Uploaded document";
    const nodes = [];
    if (preview.viewer === "pdf" && preview.source_url) {
      const frame = document.createElement("iframe");
      frame.src = preview.source_url;
      frame.title = titleEl.textContent;
      nodes.push(frame);
    } else if (preview.viewer === "image" && preview.source_url) {
      const img = document.createElement("img");
      img.src = preview.source_url;
      img.alt = titleEl.textContent;
      nodes.push(img);
    }
    const text = (doc.content || preview.content || "").trim();
    if (text || !nodes.length) {
      const pre = document.createElement("pre");
      pre.textContent = text || "No extracted text preview is available. Use Download original to inspect the file.";
      nodes.push(pre);
    }
    bodyEl.replaceChildren(...nodes);
  } catch (error) {
    const err = document.createElement("small");
    err.textContent = error.message || "Could not load document preview.";
    bodyEl.replaceChildren(err);
  }
}

byId("invoice-preview-close")?.addEventListener("click", () => {
  const panel = byId("invoice-preview");
  if (panel) panel.hidden = true;
});

function refreshFieldCardState(key, field, record) {
  const { card, input, badge, resetBtn } = record;
  const edited = input.dataset.edited === "true";
  const current = input.value.trim();
  let effectiveStatus = field.status;
  let badgeText = {
    suggested: "Suggested · needs review",
    missing: "Missing · Pending if blank",
    conflicting: "Conflicting · resolve below",
  }[field.status] || field.status;

  if (edited && current) {
    effectiveStatus = "edited";
    const matchesCandidate = field.candidates.some((c) => c.value === current);
    badgeText = matchesCandidate ? "Confirmed by lawyer" : "Corrected by lawyer";
  } else if (edited && !current && field.status === "suggested") {
    effectiveStatus = "missing";
    badgeText = "Cleared · Pending if blank";
  }
  card.dataset.status = effectiveStatus;
  badge.className = `badge badge--${effectiveStatus}`;
  badge.textContent = badgeText;
  if (resetBtn) {
    resetBtn.hidden = !(field.status === "suggested" && edited && current !== field.value);
  }
}

function updateForm(state) {
  const phaseText = {
    ready_for_review: "All fields have suggestions. End the call when ready to review.",
    lawyer_review: "Review the draft below and save it to the matter.",
    saved: "The reviewed draft is in the matter.",
  };
  const nextStep = state.follow_up?.question || phaseText[state.phase] || "";
  if (byId("next-step").textContent !== nextStep) byId("next-step").textContent = nextStep;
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
  const formRoot = byId("form");
  if (!formInputs.size) formRoot.replaceChildren();
  const counts = { suggested: 0, missing: 0, conflicting: 0, edited: 0 };
  const fieldOrder = ["client", "other_party", "amount", "sent_date", "due_date"];
  const orderedKeys = [
    ...fieldOrder.filter((key) => key in state.form),
    ...Object.keys(state.form).filter((key) => !fieldOrder.includes(key)),
  ];
  for (const key of orderedKeys) {
    const field = state.form[key];
    if (!formInputs.has(key)) {
      const card = document.createElement("div");
      card.className = "field-card";
      const head = document.createElement("div");
      head.className = "field-head";
      const input = document.createElement("input");
      input.id = `field-${key}`;
      input.maxLength = 250;
      const label = document.createElement("label");
      label.htmlFor = input.id;
      label.textContent = field.label;
      const badge = document.createElement("span");
      badge.className = "badge";
      head.append(label, badge);

      const resetBtn = document.createElement("button");
      resetBtn.type = "button";
      resetBtn.className = "secondary candidate-chip";
      resetBtn.textContent = "Use suggestion";
      resetBtn.hidden = true;

      const candidatesBox = document.createElement("div");
      candidatesBox.className = "candidate-list";
      candidatesBox.hidden = true;

      const evidence = document.createElement("small");
      evidence.id = `source-${key}`;
      input.setAttribute("aria-describedby", evidence.id);

      const record = { card, input, badge, candidatesBox, evidence, resetBtn, field };
      input.addEventListener("input", () => {
        input.dataset.edited = "true";
        refreshFieldCardState(key, record.field, record);
      });
      resetBtn.addEventListener("click", () => {
        delete input.dataset.edited;
        input.value = record.field.value;
        refreshFieldCardState(key, record.field, record);
      });
      card.append(head, input, candidatesBox, resetBtn, evidence);
      formRoot.append(card);
      formInputs.set(key, record);
    }
    const record = formInputs.get(key);
    record.field = field;
    const { input, candidatesBox, evidence } = record;
    if (!input.dataset.edited && input !== document.activeElement) input.value = field.value;
    const citations = field.candidates.map(({ value, turns, quote }) => {
      const source = turns.length === 1 ? "statement" : "statements";
      return `${value} (${source} ${turns.join(", ")}): “${quote}”`;
    });
    const hints = field.hints.map(({ turn, text }) => `Statement ${turn}: ${text}`);
    const prompt = citations.length > 1
      ? "The statements disagree. Check the source and enter the confirmed value."
      : field.question;
    evidence.textContent = [citations.join(" · "), prompt, ...hints].filter(Boolean).join(" — ");

    if (field.status === "conflicting" && field.candidates.length > 1) {
      candidatesBox.hidden = false;
      candidatesBox.replaceChildren(...field.candidates.map((candidate) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "secondary candidate-chip";
        const source = candidate.turns.length === 1 ? "statement" : "statements";
        chip.textContent = `Use “${candidate.value}” (${source} ${candidate.turns.join(", ")})`;
        chip.addEventListener("click", () => {
          input.value = candidate.value;
          input.dataset.edited = "true";
          refreshFieldCardState(key, record.field, record);
        });
        return chip;
      }));
    } else {
      candidatesBox.hidden = true;
      candidatesBox.replaceChildren();
    }
    refreshFieldCardState(key, field, record);
    counts[record.card.dataset.status] = (counts[record.card.dataset.status] || 0) + 1;
  }
  const summary = byId("review-summary");
  if (summary) {
    summary.hidden = false;
    summary.textContent = `Review status: ${counts.edited} lawyer-confirmed · ${counts.suggested} suggested · ${counts.missing} missing · ${counts.conflicting} conflicting`;
  }
  if (state.saved) {
    byId("saved").href = `/api/matter-documents/${encodeURIComponent(state.saved)}/download`;
    byId("saved").hidden = false;
  }
}

function stopCall() {
  if (ended) return;
  ended = true;
  releaseMedia();
  if (lawyer) {
    byId("save").disabled = false;
    if (room && !location.hash.includes("room=")) {
      history.replaceState(null, "", `${location.pathname}${location.search}#room=${encodeURIComponent(room)}`);
    }
    const feedback = byId("save-feedback");
    if (feedback && !feedback.textContent) {
      const pendingLabels = [...formInputs]
        .filter(([, { input }]) => !input.value.trim())
        .map(([key]) => key);
      feedback.style.color = "#3a5368";
      feedback.textContent = pendingLabels.length
        ? "Call ended. Unresolved blank fields will be saved as Pending unless filled before saving."
        : "Call ended. Verify all five fields and notes, then save the reviewed draft.";
    }
  } else {
    byId("upload").querySelector("button").disabled = true;
    byId("consent").disabled = true;
  }
  byId("join").disabled = true;
  byId("end").disabled = true;
  if (reconnect) reconnect.disabled = true;
  status(lawyer ? "Call ended. Review the draft and save it to the matter." : "The consultation has ended. Your lawyer can now review and save the draft.");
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
  byId("play-remote").hidden = true;
  updateMediaControls();
}

function stopCaptions() {
  captionSource?.disconnect();
  captionNode?.disconnect();
  captionSource = null;
  captionNode = null;
}

async function startCaptions(context, media) {
  let queued = 0;
  let sending = Promise.resolve();
  try {
    captionSetup ||= context.audioWorklet.addModule("/static/intake-audio.js");
    await captionSetup;
    if (context !== captionContext || media !== stream || captionNode || ended || finishingCaptions
        || !captionsAllowed || !byId("live-consent").checked) return;
    captionSource = context.createMediaStreamSource(media);
    const node = new AudioWorkletNode(context, "judicex-intake-audio", { numberOfOutputs: 1 });
    captionNode = node;
    node.port.onmessage = ({ data }) => {
      if (captionNode !== node) return;
      if (data === "flushed") {
        sending.then(() => captionDrain?.());
        return;
      }
      if (queued >= 6) {
        captionFailure = "Captioning is falling behind. Some audio could not be transcribed.";
        return;
      }
      queued++;
      sending = sending.then(async () => {
        if (captionNode !== node) return;
        try {
          await roomRequest(new Blob([data], { type: "audio/wav" }), "/caption");
        } catch (error) {
          if (error.status !== 409) captionFailure = error.message;
        }
      }).finally(() => { queued--; });
    };
    captionSource.connect(node);
    // The worklet outputs silence, so keeping it scheduled never plays back the mic.
    node.connect(context.destination);
  } catch {
    captionFailure = "Live transcription could not access this browser’s microphone audio.";
  }
}

async function finishCaptions() {
  if (finishingCaptions) return;
  finishingCaptions = true;
  byId("caption-status").textContent = "Finishing the live transcript…";
  if (captionNode) {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 10000);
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

function updateCaptions(state) {
  if (!byId("live-captions") || !state.caption_consent) return;
  const consent = byId("live-consent");
  captionsAllowed = Object.values(state.caption_consent).every(Boolean);
  byId("live-captions").hidden = false;
  consent.disabled = captionConsentPending || state.ending || state.ended;
  if (!captionConsentPending) consent.checked = state.caption_consent[role];
  byId("caption-privacy").textContent = state.agent_configured
    ? "Both participants must consent. Audio is transcribed on the demo server. Transcript text goes to the configured model, which may be hosted elsewhere."
    : "Both participants must consent. Transcription and form suggestions run on the demo server.";
  const captions = byId("captions");
  if (captions.childElementCount !== state.captions.length) {
    list("captions", state.captions.map(({ speaker, text }) => `${speaker === "lawyer" ? "Lawyer" : "Client"} · ${text}`));
    captions.scrollTop = captions.scrollHeight;
  }
  if (state.ended) {
    byId("caption-status").textContent = "The live transcript has ended.";
  } else if (state.ending) {
    void finishCaptions();
  } else if (!captionsAllowed) {
    stopCaptions();
    byId("caption-status").textContent = captionFailure || "Waiting for both participants to agree to transcription.";
  } else {
    const connected = peer?.connectionState === "connected";
    if (connected && captionContext && stream && !captionNode) {
      void startCaptions(captionContext, stream);
    }
    byId("caption-status").textContent = captionFailure || (captionNode ? "Live transcription is on."
      : connected ? "Starting live transcription…" : "Transcription will start when the call connects.");
  }
}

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
  byId("mic").disabled = mic?.readyState !== "live" || recorder?.state === "recording";
  byId("camera").disabled = camera?.readyState !== "live";
  byId("mic").textContent = !mic || mic.enabled ? "Mute mic" : "Unmute mic";
  byId("camera").textContent = !camera || camera.enabled ? "Turn camera off" : "Turn camera on";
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

async function sendDescription(connection, type, attempt) {
  await connection.setLocalDescription(type === "offer" ? await connection.createOffer() : await connection.createAnswer());
  const config = connection.getConfiguration();
  const bundledRelay = config.iceTransportPolicy === "relay" && config.bundlePolicy === "max-bundle";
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
        reject(new Error(bundledRelay
          ? "The device could not reach the video relay. Check Tailscale and try joining again."
          : "Network setup timed out. Check your connection and try joining again."));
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

async function poll() {
  const version = ++pollVersion;
  clearTimeout(pollTimer);
  try {
    const state = await roomRequest();
    if (ended || version !== pollVersion) return;
    rtcConfig = state.rtc_config || {};
    list("files", lawyer ? state.uploads : state.files);
    if (lawyer) {
      syncRoomMatter?.(state.matter);
      updateForm(state);
    }
    if (state.ended) {
      updateCaptions(state);
      stopCall();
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
    updateCaptions(state);
    if (reconnect) {
      reconnect.hidden = callAttempt === null;
      reconnect.disabled = state.ending || resetting || (!state.offer && !mediaFailed);
    }
    byId("end").disabled = Boolean(state.ending);
    byId("join").disabled = joining || Boolean(peer) || resetting || mediaFailed ||
      (lawyer ? Boolean(callAttempt !== null && state.offer)
        : !state.offer || Boolean(callAttempt !== null && state.answer));
    if (lawyer && peer && !joining && state.answer && !peer.remoteDescription) {
      await peer.setRemoteDescription(state.answer);
    }
  } catch (error) {
    if (ended || version !== pollVersion) return;
    if (error.status === 404) {
      stopCall();
      if (lawyer) byId("save").disabled = true;
    }
    status(error.message);
  } finally {
    if (!ended && version === pollVersion) pollTimer = setTimeout(poll, 900);
  }
}

byId("join").addEventListener("click", async () => {
  const attempt = callAttempt;
  joining = true;
  byId("join").disabled = true;
  try {
    if (window.AudioContext && byId("live-captions")) {
      captionFailure = "";
      captionContext = new AudioContext();
      captionContext.resume().catch(() => {});
    }
    if (!navigator.mediaDevices) throw new Error("Open Judicex on localhost or over HTTPS for camera access.");
    const video = rtcConfig.iceServers?.length
      ? { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 15 } }
      : true;
    const media = await navigator.mediaDevices.getUserMedia({ video, audio: true });
    if (ended || attempt !== callAttempt) {
      media.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = media;
    byId("local").srcObject = stream;
    updateMediaControls();

    const connection = new RTCPeerConnection(rtcConfig);
    peer = connection;
    for (const track of stream.getTracks()) {
      connection.addTrack(track, stream);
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
      if (connection.connectionState === "connected") status("Video call connected.");
      if (connection.connectionState === "disconnected") status("Video connection interrupted.");
      if (connection.connectionState === "failed") {
        mediaFailed = true;
        releaseMedia();
        status(callAttempt !== null && reconnect
          ? "Video connection failed. Select Reconnect video to reuse this invitation."
          : "Video connection failed. End the call and create a new invitation to reconnect.");
        poll();
      }
    };

    if (lawyer) {
      await sendDescription(connection, "offer", attempt);
      if (!ended && peer === connection) status("Waiting for the client to join.");
    } else {
      const state = await roomRequest();
      if (peer !== connection || ended) return;
      if ((state.call_attempt ?? null) !== attempt) {
        await poll();
        return;
      }
      await connection.setRemoteDescription(state.offer);
      await sendDescription(connection, "answer", attempt);
      if (!ended && peer === connection && connection.connectionState !== "connected") {
        status("Connecting to the lawyer…");
      }
    }
  } catch (error) {
    if (!ended && attempt === callAttempt) {
      releaseMedia();
      status(error.name === "NotAllowedError"
        ? "Allow camera and microphone access in your browser, then try again."
        : error.message);
    }
  } finally {
    joining = false;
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

byId("end").addEventListener("click", async () => {
  try {
    await roomRequest({ action: "end" });
    await poll();
  } catch (error) {
    status(error.message);
  }
});

window.addEventListener("pagehide", () => {
  ended = true;
  clearTimeout(pollTimer);
  releaseMedia();
});

if (lawyer) {
  const mattersById = new Map();
  let lockedMatterId = "";

  function setMatterStatus(text, isError = false) {
    const node = byId("matter-status");
    if (!node) return;
    node.textContent = text || "";
    node.dataset.error = isError ? "true" : "false";
  }

  function renderSelectedMatter(matter) {
    const card = byId("selected-matter-card");
    if (!card) return;
    if (!matter) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    byId("selected-matter-title").textContent = matter.title || "Untitled matter";
    const details = [
      matter.client_name ? `Client: ${matter.client_name}` : "Client: Not specified",
      matter.area ? `Area: ${matter.area}` : "",
      matter.status ? `Status: ${matter.status}` : "",
      lockedMatterId === matter.id ? "Locked to active consultation" : "",
    ].filter(Boolean);
    byId("selected-matter-meta").replaceChildren(...details.map((text) => {
      const span = document.createElement("span");
      span.textContent = text;
      return span;
    }));
    byId("selected-matter-summary").textContent = matter.summary || "";
  }

  function populateMatterOptions(matters, selectedId = "") {
    const select = byId("matter");
    const previous = selectedId || select.value;
    select.replaceChildren(new Option("Choose a matter", ""));
    mattersById.clear();
    for (const matter of matters) {
      mattersById.set(matter.id, matter);
      select.add(new Option(matter.title, matter.id));
    }
    if (previous && mattersById.has(previous)) select.value = previous;
    const emptyNotice = byId("matter-empty");
    if (emptyNotice) emptyNotice.hidden = matters.length > 0;
  }

  function updateMatterLink() {
    const matterId = lockedMatterId || byId("matter").value;
    if (lockedMatterId && byId("matter").value !== lockedMatterId) {
      byId("matter").value = lockedMatterId;
    }
    const link = byId("matter-documents");
    link.hidden = !matterId;
    if (matterId) link.href = `/documents?matter=${encodeURIComponent(matterId)}`;
    byId("create").disabled = !matterId || Boolean(room);
    renderSelectedMatter(mattersById.get(matterId) || null);
  }

  syncRoomMatter = (matter) => {
    if (!matter || !matter.id) return;
    lockedMatterId = matter.id;
    if (!mattersById.has(matter.id)) {
      mattersById.set(matter.id, matter);
      byId("matter").add(new Option(matter.title, matter.id));
    } else {
      mattersById.set(matter.id, { ...mattersById.get(matter.id), ...matter });
    }
    byId("matter").value = matter.id;
    byId("matter").disabled = true;
    const toggle = byId("new-matter-toggle");
    if (toggle) toggle.disabled = true;
    updateMatterLink();
  };

  byId("matter").addEventListener("change", () => {
    if (lockedMatterId) {
      byId("matter").value = lockedMatterId;
      return;
    }
    setMatterStatus("");
    updateMatterLink();
  });

  byId("new-matter-toggle")?.addEventListener("click", () => {
    if (room) return;
    const form = byId("new-matter-form");
    form.hidden = !form.hidden;
    setMatterStatus("");
    if (!form.hidden) byId("new-matter-title").focus();
  });

  byId("new-matter-cancel")?.addEventListener("click", () => {
    byId("new-matter-form").reset();
    byId("new-matter-form").hidden = true;
    setMatterStatus("");
  });

  byId("new-matter-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (room) return setMatterStatus("Cannot switch matters while a consultation room is active.", true);
    const title = byId("new-matter-title").value.trim();
    const clientName = byId("new-matter-client").value.trim();
    const area = byId("new-matter-area").value.trim();
    const summary = byId("new-matter-summary").value.trim();
    if (!title) {
      setMatterStatus("Enter a matter title.", true);
      byId("new-matter-title").focus();
      return;
    }
    const submit = byId("new-matter-submit");
    submit.disabled = true;
    setMatterStatus("Creating matter…");
    try {
      const result = await requestJson("/api/matters", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, client_name: clientName, area, summary }),
      });
      populateMatterOptions(result.matters || [], result.matter?.id || "");
      updateMatterLink();
      byId("new-matter-form").reset();
      byId("new-matter-form").hidden = true;
      setMatterStatus(`Matter “${result.matter?.title || title}” created and selected.`);
    } catch (error) {
      setMatterStatus(error.message, true);
    } finally {
      submit.disabled = false;
    }
  });

  requestJson("/api/state").then(({ matters }) => {
    const wanted = new URLSearchParams(location.search).get("matter") || "";
    populateMatterOptions(matters || [], wanted);
    if (wanted && !mattersById.has(wanted)) {
      setMatterStatus("The requested matter was not found. Choose an existing matter or create a new one.", true);
    }
    updateMatterLink();
  }).catch((error) => {
    setMatterStatus(error.message, true);
    status(error.message);
  });
  byId("create").addEventListener("click", async () => {
    const matterId = byId("matter").value;
    if (!matterId || !mattersById.has(matterId)) {
      return setMatterStatus("Choose an existing matter before creating an invitation.", true);
    }
    byId("create").disabled = true;
    try {
      const result = await requestJson("/api/intake/rooms", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matter_id: matterId }),
      });
      room = result.id;
      lockedMatterId = matterId;
      const client = new URL("/intake/client", location.origin);
      client.hash = new URLSearchParams({ room, key: result.invite }).toString();
      byId("invite").value = client;
      byId("invitation").hidden = false;
      byId("matter").disabled = true;
      if (byId("new-matter-toggle")) byId("new-matter-toggle").disabled = true;
      if (byId("new-matter-form")) byId("new-matter-form").hidden = true;
      setMatterStatus("");
      updateMatterLink();
      status("Invitation ready. Share the private link with your client, then join the call.");
      poll();
    } catch (error) {
      byId("create").disabled = false;
      setMatterStatus(error.message, true);
      status(error.message);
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
  const saveFeedback = document.createElement("p");
  saveFeedback.id = "save-feedback";
  saveFeedback.setAttribute("role", "status");
  saveFeedback.setAttribute("aria-live", "polite");
  saveFeedback.style.margin = "8px 0";
  byId("saved")?.insertAdjacentElement("afterend", saveFeedback);

  function setSaveFeedback(text, isError = false) {
    saveFeedback.textContent = text || "";
    saveFeedback.style.color = isError ? "#9b1c1c" : "#0f5132";
  }

  async function restoreSavedDraft(documentId) {
    if (!documentId) return;
    try {
      const { document: doc } = await requestJson(`/api/matter-documents/${encodeURIComponent(documentId)}`);
      const reviewed = doc?.metadata?.reviewed_fields || {};
      for (const [key, { input }] of formInputs) {
        const value = reviewed[key];
        if (typeof value === "string") {
          input.value = value === "Pending" ? "" : value;
          input.dataset.edited = "true";
        }
      }
      if (typeof doc?.metadata?.lawyer_notes === "string" && !byId("notes").value) {
        byId("notes").value = doc.metadata.lawyer_notes;
      }
      byId("saved").href = `/api/matter-documents/${encodeURIComponent(documentId)}/download`;
      byId("saved").hidden = false;
      setSaveFeedback("Reviewed draft is saved in the selected matter.");
    } catch {
      // Non-fatal: the download link remains available from room state.
    }
  }

  if (room) {
    poll().then(async () => {
      const state = await roomRequest().catch(() => null);
      if (state?.saved) await restoreSavedDraft(state.saved);
    });
  }

  byId("save").addEventListener("click", async () => {
    if (!room) {
      return setSaveFeedback("Create an invitation and complete the consultation before saving.", true);
    }
    byId("save").disabled = true;
    setSaveFeedback("Saving reviewed draft to matter…");
    try {
      const fields = Object.fromEntries([...formInputs].map(([key, { input }]) => [key, input.value]));
      const result = await roomRequest({
        action: "save",
        matter_id: byId("matter").value || undefined,
        fields,
        notes: byId("notes").value,
      });
      if (!result?.ok || !result?.saved) {
        throw new Error("The server did not confirm the saved draft.");
      }
      history.replaceState(null, "", `${location.pathname}${location.search}#room=${encodeURIComponent(room)}`);
      byId("saved").href = `/api/matter-documents/${encodeURIComponent(result.saved)}/download`;
      byId("saved").hidden = false;
      byId("next-step").textContent = "The reviewed draft is in the matter.";
      status("Reviewed draft saved to the matter.");
      setSaveFeedback("Approved draft persisted to the selected matter. Use Open matter documents or Download reviewed draft to inspect it.");
    } catch (error) {
      status(error.message);
      setSaveFeedback(error.message, true);
    } finally {
      byId("save").disabled = false;
    }
  });
} else if (room && invite) {
  byId("consent").addEventListener("change", updateClientActions);
  byId("upload").addEventListener("submit", async (event) => {
    event.preventDefault();
    const selected = byId("file").files[0];
    if (!selected) return status("Select a PDF, DOCX, text file, or image.");
    const form = new FormData();
    form.set("action", "upload");
    form.set("file", selected);
    const button = byId("upload").querySelector("button");
    button.disabled = true;
    try {
      await roomRequest(form);
      byId("upload").reset();
      status("File added to the lawyer’s matter.");
    } catch (error) {
      status(error.message);
    } finally {
      button.disabled = ended;
    }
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
  byId("upload").querySelector("button").disabled = true;
  byId("consent").disabled = true;
  status("Open the consultation link sent by your lawyer.");
}

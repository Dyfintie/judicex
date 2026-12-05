const byId = (id) => document.getElementById(id);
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
let processing = false;
let sharedTurn = null;
let pollTimer;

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
  if (body && !(body instanceof FormData)) {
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
      const link = document.createElement("a");
      link.textContent = entry.filename;
      link.href = `/api/matter-documents/${encodeURIComponent(entry.document_id)}/download`;
      item.append(link);
    }
    return item;
  }));
}

function updateForm(state) {
  list("transcript", state.turns.map((turn) => turn.text));
  for (const [key, field] of Object.entries(state.form)) {
    if (!formInputs.has(key)) {
      const input = document.createElement("input");
      input.id = `field-${key}`;
      input.maxLength = 250;
      input.addEventListener("input", () => { input.dataset.edited = "true"; });
      const label = document.createElement("label");
      label.htmlFor = input.id;
      label.textContent = field.label;
      const evidence = document.createElement("small");
      evidence.id = `source-${key}`;
      input.setAttribute("aria-describedby", evidence.id);
      byId("form").append(label, input, evidence);
      formInputs.set(key, { input, evidence });
    }
    const { input, evidence } = formInputs.get(key);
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
  }
  if (state.saved) {
    byId("saved").href = `/api/matter-documents/${encodeURIComponent(state.saved)}/download`;
    byId("saved").hidden = false;
  }
}

function stopCall() {
  if (ended) return;
  ended = true;
  if (recorder?.state === "recording") recorder.stop();
  peer?.close();
  stream?.getTracks().forEach((track) => track.stop());
  byId("local").srcObject = null;
  byId("remote").srcObject = null;
  if (lawyer) {
    byId("save").disabled = false;
  } else {
    byId("upload").querySelector("button").disabled = true;
    updateClientActions();
  }
  byId("join").disabled = true;
  byId("end").disabled = true;
  status(lawyer ? "Call ended. Review the draft and save it to the matter." : "The consultation has ended. Your lawyer can now review and save the draft.");
}

function updateClientActions() {
  const consent = byId("consent").checked;
  byId("record").disabled = !consent || !stream || ended || processing || !window.MediaRecorder;
  byId("share").disabled = !consent || !room || ended || processing || recorder?.state === "recording";
}

async function sendDescription(type) {
  await peer.setLocalDescription(type === "offer" ? await peer.createOffer() : await peer.createAnswer());
  if (peer.iceGatheringState !== "complete") {
    await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        peer.removeEventListener("icegatheringstatechange", ready);
        reject(new Error("Network setup timed out. Create a new invitation and retry."));
      }, 7500);
      function ready() {
        if (peer.iceGatheringState !== "complete") return;
        clearTimeout(timeout);
        peer.removeEventListener("icegatheringstatechange", ready);
        resolve();
      }
      peer.addEventListener("icegatheringstatechange", ready);
      ready();
    });
  }
  await roomRequest({ action: type, description: peer.localDescription.toJSON() });
}

async function poll() {
  clearTimeout(pollTimer);
  try {
    const state = await roomRequest();
    list("files", lawyer ? state.uploads : state.files);
    if (lawyer) updateForm(state);
    if (state.ended) {
      stopCall();
      return;
    }
    byId("end").disabled = false;
    if (!joining && !peer) byId("join").disabled = !lawyer && !state.offer;
    if (lawyer && peer && !joining && state.answer && !peer.remoteDescription) {
      await peer.setRemoteDescription(state.answer);
    }
  } catch (error) {
    status(error.message);
    if (error.status === 404 && !lawyer) {
      stopCall();
      byId("consent").disabled = true;
      status(error.message);
      return;
    }
  }
  if (!ended) pollTimer = setTimeout(poll, 900);
}

byId("join").addEventListener("click", async () => {
  joining = true;
  byId("join").disabled = true;
  try {
    if (!navigator.mediaDevices) throw new Error("Open Judicex on localhost or over HTTPS for camera access.");
    stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
    if (ended) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    byId("local").srcObject = stream;
    peer = new RTCPeerConnection();
    stream.getTracks().forEach((track) => peer.addTrack(track, stream));
    peer.ontrack = ({ streams }) => {
      byId("remote").srcObject = streams[0];
    };
    peer.onconnectionstatechange = () => {
      if (peer?.connectionState === "connected") status("Video call connected.");
      if (peer?.connectionState === "failed") status("Video connection failed. Try a new invitation.");
    };
    if (lawyer) {
      await sendDescription("offer");
      status("Waiting for the client to join.");
    } else {
      const state = await roomRequest();
      await peer.setRemoteDescription(state.offer);
      await sendDescription("answer");
      if (peer.connectionState !== "connected") status("Connecting to the lawyer…");
      updateClientActions();
    }
  } catch (error) {
    peer?.close();
    peer = null;
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    byId("local").srcObject = null;
    status(error.message);
  } finally {
    joining = false;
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
  peer?.close();
  stream?.getTracks().forEach((track) => track.stop());
});

if (lawyer) {
  function updateMatterLink() {
    const matterId = byId("matter").value;
    const link = byId("matter-documents");
    link.hidden = !matterId;
    if (matterId) link.href = `/documents?matter=${encodeURIComponent(matterId)}`;
    byId("create").disabled = !matterId;
  }

  byId("matter").addEventListener("change", updateMatterLink);
  requestJson("/api/state").then(({ matters }) => {
    for (const matter of matters) byId("matter").add(new Option(matter.title, matter.id));
    const wanted = new URLSearchParams(location.search).get("matter");
    if (matters.some((matter) => matter.id === wanted)) byId("matter").value = wanted;
    updateMatterLink();
  }).catch((error) => status(error.message));
  byId("create").addEventListener("click", async () => {
    byId("create").disabled = true;
    try {
      const result = await requestJson("/api/intake/rooms", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ matter_id: byId("matter").value }),
      });
      room = result.id;
      const client = new URL("/intake/client", location.origin);
      client.hash = new URLSearchParams({ room, key: result.invite }).toString();
      byId("invite").value = client;
      byId("invitation").hidden = false;
      byId("matter").disabled = true;
      status("Invitation ready. Share the private link with your client, then join the call.");
      poll();
    } catch (error) {
      byId("create").disabled = false;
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
  byId("save").addEventListener("click", async () => {
    byId("save").disabled = true;
    try {
      const fields = Object.fromEntries([...formInputs].map(([key, { input }]) => [key, input.value]));
      const result = await roomRequest({ action: "save", fields, notes: byId("notes").value });
      byId("saved").href = `/api/matter-documents/${encodeURIComponent(result.saved)}/download`;
      byId("saved").hidden = false;
      status("Reviewed draft saved to the matter.");
    } catch (error) {
      status(error.message);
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
    recorder = new MediaRecorder(new MediaStream(stream.getAudioTracks()));
    const chunks = [];
    let timeout;
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.onstop = async () => {
      clearTimeout(timeout);
      byId("record").textContent = "Record my answer";
      if (ended || !byId("consent").checked) {
        updateClientActions();
        return;
      }
      processing = true;
      updateClientActions();
      status("Transcribing your answer on the local server…");
      try {
        const data = new FormData();
        data.set("consent", "yes");
        data.set("audio", new Blob(chunks, { type: recorder.mimeType }), "turn");
        const { text } = await roomRequest(data, "/transcribe");
        byId("turn").value = text.slice(0, 1200);
        status(text ? "Check the transcription, then share it." : "No speech detected. Try again or type your answer.");
      } catch (error) {
        status(error.message);
      } finally {
        processing = false;
        updateClientActions();
      }
    };
    recorder.start();
    updateClientActions();
    timeout = setTimeout(() => {
      if (recorder.state === "recording") recorder.stop();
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

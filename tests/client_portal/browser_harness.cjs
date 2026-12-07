'use strict';

// Lightweight, deterministic browser simulation for intake.js.
// No server, camera, microphone, dependencies or real client data are needed.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const SOURCE = path.resolve(__dirname, '../../judicex_memory_os/static/intake.js');

class Element {
  constructor(id = '') {
    this.id = id;
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.readOnly = false;
    this.textContent = '';
    this.dataset = {};
    this.attributes = new Map();
    this.classList = { toggle: () => false, add: () => {}, remove: () => {} };
    this.files = [];
    this.children = [];
    this.listeners = new Map();
    this.srcObject = null;
    this.resetCount = 0;
    this.button = null;
  }

  get childElementCount() {
    return this.children.length;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  addEventListener(type, handler) {
    const handlers = this.listeners.get(type) || [];
    handlers.push(handler);
    this.listeners.set(type, handlers);
  }

  async dispatch(type) {
    const event = {
      target: this,
      defaultPrevented: false,
      preventDefault() { this.defaultPrevented = true; },
    };
    for (const handler of this.listeners.get(type) || []) {
      await handler(event);
    }
    return event;
  }

  async click() {
    if (this.disabled) return;
    return this.dispatch('click');
  }

  replaceChildren(...children) {
    this.children = children;
  }

  append(...children) {
    this.children.push(...children);
  }

  add(child) {
    this.append(child);
  }

  querySelector(selector) {
    if (selector === 'button') return this.button;
    return null;
  }

  reset() {
    this.resetCount++;
    if (this.fileInput) this.fileInput.files = [];
  }

  select() {
    this.selected = true;
  }
}

class FakeFormData {
  constructor() {
    this.entries = new Map();
  }
  set(name, value, filename) {
    this.entries.set(name, { value, filename });
  }
  get(name) {
    return this.entries.get(name)?.value ?? null;
  }
  has(name) {
    return this.entries.has(name);
  }
}

class FakeMediaStream {
  constructor(tracks = []) {
    this.tracks = tracks;
  }
  getTracks() {
    return this.tracks;
  }
  getAudioTracks() {
    return this.tracks.filter(track => track.kind === 'audio');
  }
  getVideoTracks() {
    return this.tracks.filter(track => track.kind === 'video');
  }
}

function makeTrack(kind) {
  return {
    kind,
    enabled: true,
    readyState: 'live',
    stopped: false,
    listeners: new Map(),
    addEventListener(type, handler) {
      const handlers = this.listeners.get(type) || [];
      handlers.push(handler);
      this.listeners.set(type, handlers);
    },
    stop() {
      this.stopped = true;
      this.readyState = 'ended';
    },
  };
}

function makeResponse(result, status = 200, contentType = 'application/json') {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => contentType },
    async json() { return result; },
    async text() { return typeof result === 'string' ? result : JSON.stringify(result); },
  };
}

class FakeResponse {
  constructor(body, init = {}) {
    this.bodyText = body ?? '';
    this.status = init.status ?? 200;
    this.ok = this.status >= 200 && this.status < 300;
    const rawHeaders = init.headers || {};
    const lower = Object.fromEntries(
      Object.entries(rawHeaders).map(([k, v]) => [k.toLowerCase(), v]),
    );
    this.headers = { get: name => lower[name.toLowerCase()] ?? null };
  }
  async json() { return JSON.parse(this.bodyText); }
  async text() { return String(this.bodyText); }
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}

// Flush promise continuations without relying on arbitrary timer delays.
async function flush() {
  await new Promise(resolve => setImmediate(resolve));
}

function createBrowser({ hash = '#room=demo-room&key=demo-token', media = true,
  recorderAvailable = true, role = 'client', state = {} } = {}) {
  const ids = [
    'status', 'local', 'remote', 'join', 'end', 'upload', 'upload-submit',
    'file', 'files', 'consent', 'record', 'turn', 'share', 'matter', 'create',
    'invite', 'invitation', 'copy', 'form', 'notes', 'save', 'saved',
    'transcript', 'mic', 'camera', 'play-remote',
  ];
  const elements = Object.fromEntries(ids.map(id => [id, new Element(id)]));
  const el = id => elements[id] ?? null;
  el('upload').button = el('upload-submit');
  el('upload').fileInput = el('file');
  for (const id of ['join', 'end', 'record', 'share', 'save']) {
    el(id).disabled = true;
  }
  el('invitation').hidden = true;
  el('saved').hidden = true;
  el('play-remote').hidden = true;
  const requests = [];
  const failures = [];
  const timers = new Map();
  const recorders = [];
  const peers = [];
  const windowEvents = new Map();
  const tracks = [makeTrack('audio'), makeTrack('video')];
  let timerId = 0;
  let uuid = 0;
  let mediaError = null;
  let mediaRequests = 0;
  const roomState = {
    files: [],
    offer: { type: 'offer', sdp: 'fictional-offer' },
    answer: null,
    ended: false,
    ...state,
  };

  class FakeRecorder {
    constructor(stream) {
      this.stream = stream;
      this.state = 'inactive';
      this.mimeType = 'audio/webm';
      recorders.push(this);
    }
    start() { this.state = 'recording'; }
    stop() {
      this.state = 'inactive';
      this.ondataavailable?.({ data: new Blob(['synthetic audio']) });
      return this.onstop?.();
    }
  }

  class FakePeer {
    constructor() {
      this.iceGatheringState = 'complete';
      this.connectionState = 'new';
      this.remoteDescription = null;
      this.localDescription = null;
      this.tracks = [];
      this.closed = false;
      peers.push(this);
    }
    getConfiguration() { return {}; }
    addEventListener() {}
    removeEventListener() {}
    addTrack(track) { this.tracks.push(track); }
    async setRemoteDescription(description) { this.remoteDescription = description; }
    async createAnswer() { return { type: 'answer', sdp: 'fictional-answer' }; }
    async createOffer() { return { type: 'offer', sdp: 'fictional-offer' }; }
    async setLocalDescription(description) {
      this.localDescription = { ...description, toJSON: () => description };
    }
    close() { this.closed = true; }
  }

  function actionOf(body) {
    if (body instanceof FakeFormData) return body.get('action');
    return body?.action;
  }

  async function fetch(url, options = {}) {
    const body = typeof options.body === 'string'
      ? JSON.parse(options.body) : options.body;
    const request = { url, ...options, body, action: actionOf(body) };
    requests.push(request);
    const index = failures.findIndex(item => item.match(request));
    if (index >= 0) {
      const [failure] = failures.splice(index, 1);
      return failure.reply(request);
    }
    if (url === '/api/state') return makeResponse({ matters: [] });
    if (url === '/api/intake/rooms') {
      return makeResponse({ id: 'demo-room', invite: 'demo-token' });
    }
    if (url.endsWith('/transcribe')) return makeResponse({ text: 'Fictional statement' });
    if (request.method === 'GET') return makeResponse({ ...roomState });
    if (request.action === 'upload') {
      const file = body.get('file');
      if (!file) return makeResponse({ error: 'Missing file' }, 400);
      roomState.files = [...roomState.files, file.name];
    } else if (request.action === 'end') {
      roomState.ended = true;
    } else if (request.action === 'answer') {
      roomState.answer = body.description;
    }
    return makeResponse({ ok: true });
  }

  class FakeXMLHttpRequest {
    constructor() {
      this.headers = {};
      this.listeners = new Map();
      this.upload = { addEventListener: () => {} };
      this.status = 0;
      this.responseText = '';
      this.responseContentType = 'application/json';
    }
    open(method, url) {
      this.method = method;
      this.url = url;
    }
    setRequestHeader(name, value) {
      this.headers[name] = value;
    }
    getResponseHeader(name) {
      return name.toLowerCase() === 'content-type' ? this.responseContentType : null;
    }
    addEventListener(type, handler) {
      const handlers = this.listeners.get(type) || [];
      handlers.push(handler);
      this.listeners.set(type, handlers);
    }
    async send(body) {
      try {
        const response = await fetch(this.url, {
          method: this.method,
          headers: this.headers,
          body,
        });
        this.status = response.status;
        this.responseContentType = response.headers.get('content-type') || 'application/json';
        this.responseText = this.responseContentType.includes('application/json')
          ? JSON.stringify(await response.json())
          : await response.text();
        for (const handler of this.listeners.get('load') || []) {
          handler();
        }
      } catch (error) {
        const handlers = this.listeners.get('error') || [];
        if (handlers.length) {
          for (const handler of handlers) handler(error);
        }
      }
    }
  }

  const document = {
    body: { dataset: { role } },
    getElementById: el,
    createElement: tag => new Element(tag),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    activeElement: null,
  };
  const window = {
    MediaRecorder: recorderAvailable ? FakeRecorder : undefined,
    addEventListener: (type, handler) => windowEvents.set(type, handler),
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
  };
  const navigator = {
    mediaDevices: media ? {
      async getUserMedia() {
        mediaRequests++;
        if (mediaError) throw mediaError;
        return new FakeMediaStream(tracks);
      },
    } : undefined,
    clipboard: { async writeText() {} },
  };
  const sandbox = {
    document, window, navigator, fetch,
    URL, URLSearchParams, Blob,
    Response: FakeResponse,
    XMLHttpRequest: FakeXMLHttpRequest,
    location: { hash, origin: 'http://localhost', pathname: '/intake/client', search: '' },
    FormData: FakeFormData,
    MediaRecorder: FakeRecorder,
    MediaStream: FakeMediaStream,
    RTCPeerConnection: FakePeer,
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    crypto: { randomUUID: () => `00000000-0000-4000-8000-${String(++uuid).padStart(12, '0')}` },
    DOMParser: class {
      parseFromString(text) {
        return { querySelector: () => ({ textContent: text }) };
      }
    },
    setTimeout(handler, delay) {
      timers.set(++timerId, { handler, delay });
      return timerId;
    },
    clearTimeout(id) { timers.delete(id); },
  };
  const context = vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(SOURCE, 'utf8'), context, { filename: SOURCE });

  return {
    el, requests, timers, tracks, recorders, peers, state: roomState,
    get mediaRequests() { return mediaRequests; },
    failMedia(error) { mediaError = error; },
    replyNext(match, reply) { failures.push({ match, reply }); },
    rejectNext(match, message, status = 400) {
      failures.push({ match, reply: () => makeResponse({ error: message }, status) });
    },
    async consent(value) {
      el('consent').checked = value;
      await el('consent').dispatch('change');
    },
    async upload(file) {
      el('file').files = file ? [file] : [];
      if (el('upload').button.disabled) return;
      return el('upload').dispatch('submit');
    },
    async poll() {
      const timer = [...timers.entries()].find(([, item]) => item.delay === 900);
      assert.ok(timer, 'No scheduled portal poll');
      timers.delete(timer[0]);
      await timer[1].handler();
      await flush();
    },
    hidePage() { windowEvents.get('pagehide')?.(); },
    actions(action) { return requests.filter(request => request.action === action); },
    list(id) { return el(id).children.map(child => child.textContent); },
    status() { return el('status').textContent; },
  };
}

module.exports = { createBrowser, makeResponse, deferred, flush };

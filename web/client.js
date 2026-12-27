/* AiRogue protocol client. DOM-free so it also runs under Node (see web/tests). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.AiRogueClient = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  /** Key -> [dx, dy] (arrows, vi keys, wasd-less numpad, home/end/pgup/pgdn). */
  const DIRECTIONS = {
    ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
    Home: [-1, -1], End: [-1, 1], PageUp: [1, -1], PageDown: [1, 1],
    h: [-1, 0], l: [1, 0], k: [0, -1], j: [0, 1], y: [-1, -1], b: [-1, 1], u: [1, -1], n: [1, 1],
    4: [-1, 0], 6: [1, 0], 8: [0, -1], 2: [0, 1], 7: [-1, -1], 1: [-1, 1], 9: [1, -1], 3: [1, 1],
  };
  const WAIT_KEYS = [".", "5", " "];

  /** Map a KeyboardEvent.key to a protocol command, or null. */
  function commandForKey(key) {
    if (Object.prototype.hasOwnProperty.call(DIRECTIONS, key)) {
      const [dx, dy] = DIRECTIONS[key];
      return { type: "move", dx, dy };
    }
    if (WAIT_KEYS.includes(key)) return { type: "wait" };
    return null;
  }

  class Client {
    /**
     * @param {string} baseUrl  e.g. "" (same origin) or "http://host:8765"
     * @param {object} [opts]   {token, fetch, EventSource}
     */
    constructor(baseUrl, opts = {}) {
      this.baseUrl = baseUrl.replace(/\/$/, "");
      this.token = opts.token || null;
      this._fetch = opts.fetch || ((...a) => fetch(...a));
      this._EventSource = opts.EventSource || (typeof EventSource !== "undefined" ? EventSource : null);
      this.sessionId = null;
      this.snapshot = null;
      this.onSnapshot = () => {};
      this.onStatus = () => {};
      this._events = null;
    }

    _headers() {
      const h = { "Content-Type": "application/json" };
      if (this.token) h.Authorization = "Bearer " + this.token;
      return h;
    }

    async _json(method, path, body) {
      const res = await this._fetch(this.baseUrl + path, {
        method, headers: this._headers(), body: body === undefined ? undefined : JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const err = new Error(data.error || "HTTP " + res.status);
        err.status = res.status;
        throw err;
      }
      return data;
    }

    _accept(snap) {
      // Versions only grow within one session; ignore stale frames (POST/SSE races).
      if (this.snapshot && snap.version < this.snapshot.version) return;
      this.snapshot = snap;
      this.onSnapshot(snap);
    }

    health() { return this._json("GET", "/api/health"); }

    async newGame(seed) {
      const data = await this._json("POST", "/api/sessions", seed === undefined ? {} : { seed });
      this.sessionId = data.id;
      this.snapshot = null;
      this._accept(data.snapshot);
      this._subscribe();
      return data;
    }

    /** Resume an existing session id; falls back to a new game if it expired. */
    async resume(sessionId) {
      try {
        const snap = await this._json("GET", "/api/sessions/" + encodeURIComponent(sessionId));
        this.sessionId = sessionId;
        this.snapshot = null;
        this._accept(snap);
        this._subscribe();
        return snap;
      } catch (e) {
        if (e.status === 404) return (await this.newGame()).snapshot;
        throw e;
      }
    }

    async send(command) {
      if (!this.sessionId) throw new Error("no session");
      const snap = await this._json("POST", "/api/sessions/" + this.sessionId + "/commands", command);
      this._accept(snap);
      return snap;
    }

    _subscribe() {
      this.close();
      if (!this._EventSource) return;
      let url = this.baseUrl + "/api/sessions/" + this.sessionId + "/events?since=" +
        (this.snapshot ? this.snapshot.version : -1);
      if (this.token) url += "&token=" + encodeURIComponent(this.token);
      const es = new this._EventSource(url);
      es.onopen = () => this.onStatus("live");
      es.onmessage = (ev) => this._accept(JSON.parse(ev.data));
      es.onerror = () => this.onStatus("reconnecting");
      this._events = es;
    }

    close() {
      if (this._events) { this._events.close(); this._events = null; }
    }
  }

  /** Build the character grid (array of arrays of {ch, fg}) for a snapshot; floor drawn as dots. */
  function buildGrid(snap) {
    const grid = [];
    for (let y = 0; y < snap.height; y++) {
      const row = [];
      for (let x = 0; x < snap.width; x++) row.push({ ch: "·", fg: [55, 55, 70] });
      grid.push(row);
    }
    for (const c of snap.cells) {
      if (c.y >= 0 && c.y < snap.height && c.x >= 0 && c.x < snap.width) grid[c.y][c.x] = { ch: c.ch, fg: c.fg };
    }
    return grid;
  }

  return { Client, commandForKey, buildGrid, DIRECTIONS };
});

// Runs the real web/client.js against a real server: AIROGUE_URL=http://127.0.0.1:PORT node --test web/tests
const test = require("node:test");
const assert = require("node:assert/strict");
const { Client, commandForKey, buildGrid } = require("../client.js");

const URL_ = process.env.AIROGUE_URL;
const TOKEN = process.env.AIROGUE_TOKEN || undefined;

/** Minimal EventSource over fetch (Node < 22 has none). */
class FetchEventSource {
  constructor(url) {
    this.ctrl = new AbortController();
    fetch(url, { signal: this.ctrl.signal }).then(async (res) => {
      this.onopen && this.onopen();
      let buf = "";
      for await (const chunk of res.body) {
        buf += Buffer.from(chunk).toString();
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, idx); buf = buf.slice(idx + 2);
          const data = block.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
          if (data && this.onmessage) this.onmessage({ data });
        }
      }
    }).catch(() => {});
  }
  close() { this.ctrl.abort(); }
}

test("commandForKey maps keys", () => {
  assert.deepEqual(commandForKey("ArrowLeft"), { type: "move", dx: -1, dy: 0 });
  assert.deepEqual(commandForKey("n"), { type: "move", dx: 1, dy: 1 });
  assert.deepEqual(commandForKey("."), { type: "wait" });
  assert.equal(commandForKey("q"), null);
  assert.equal(commandForKey("toString"), null); // no prototype leakage
});

test("buildGrid draws floor and cells", () => {
  const g = buildGrid({ width: 3, height: 2, cells: [{ x: 1, y: 1, ch: "@", fg: [1, 2, 3] }] });
  assert.equal(g.length, 2); assert.equal(g[0].length, 3);
  assert.equal(g[1][1].ch, "@"); assert.equal(g[0][0].ch, "·");
});

test("play a session through the real server", { skip: !URL_ && "AIROGUE_URL not set" }, async () => {
  const client = new Client(URL_, { token: TOKEN, EventSource: FetchEventSource });
  const frames = [];
  client.onSnapshot = (s) => frames.push(s);
  try {
    assert.equal((await client.health()).status, "ok");
    const { snapshot } = await client.newGame(7);
    assert.ok(snapshot.title.length > 0);
    assert.equal(snapshot.turn, 0);

    const start = snapshot.player;
    const moved = await client.send({ type: "move", dx: 1, dy: 0 });
    assert.deepEqual(moved.player, [start[0] + 1, start[1]]);
    assert.equal(client.snapshot.turn, 1);

    // The SSE stream must deliver a change made through another channel.
    const other = new Client(URL_, { token: TOKEN });
    other.sessionId = client.sessionId;
    await other.send({ type: "wait" });
    for (let i = 0; i < 50 && client.snapshot.turn < 2; i++) await new Promise((r) => setTimeout(r, 100));
    assert.equal(client.snapshot.turn, 2, "SSE did not deliver the update");

    await assert.rejects(client.send({ type: "move", dx: 9, dy: 0 }), (e) => e.status === 400);

    // resume + expired session fallback
    const resumed = new Client(URL_, { token: TOKEN });
    assert.equal((await resumed.resume(client.sessionId)).turn, 2);
    resumed.close();
    const fresh = new Client(URL_, { token: TOKEN });
    assert.equal((await fresh.resume("does-not-exist")).turn, 0);
    assert.notEqual(fresh.sessionId, "does-not-exist");
    fresh.close();
    assert.ok(frames.length >= 2);
  } finally { client.close(); }
});

test("stale snapshots are ignored", async () => {
  const c = new Client("", { fetch: async () => ({ ok: true, json: async () => ({}) }) });
  const seen = [];
  c.onSnapshot = (s) => seen.push(s.version);
  c._accept({ version: 5 }); c._accept({ version: 3 }); c._accept({ version: 6 });
  assert.deepEqual(seen, [5, 6]);
});

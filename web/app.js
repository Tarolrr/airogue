/* AiRogue web client UI. Protocol logic lives in client.js. */
(function () {
  "use strict";
  const { Client, commandForKey, buildGrid } = window.AiRogueClient;
  const $ = (id) => document.getElementById(id);

  // Token: ?token=… once, then remembered for this tab.
  let token = new URLSearchParams(location.search).get("token");
  try {
    if (token) sessionStorage.setItem("airogue-token", token);
    else token = sessionStorage.getItem("airogue-token");
  } catch (e) { /* storage unavailable */ }

  const client = new Client("", { token });
  const canvas = $("map"), ctx = canvas.getContext("2d");
  let cell = 16, lastSnap = null, busy = false;

  function setStatus(text, cls) { const s = $("status"); s.textContent = text; s.className = "pill " + (cls || ""); }
  client.onStatus = (s) => setStatus(s, s === "live" ? "live" : "bad");

  function layout(snap) {
    const stage = $("stage");
    const maxW = Math.max(200, stage.clientWidth || window.innerWidth - 32);
    const maxH = Math.max(200, window.innerHeight - 220);
    cell = Math.max(8, Math.min(26, Math.floor(Math.min(maxW / snap.width, maxH / snap.height))));
    const dpr = window.devicePixelRatio || 1;
    canvas.style.width = snap.width * cell + "px";
    canvas.style.height = snap.height * cell + "px";
    canvas.width = snap.width * cell * dpr;
    canvas.height = snap.height * cell * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function draw(snap) {
    layout(snap);
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, snap.width * cell, snap.height * cell);
    ctx.font = "bold " + Math.floor(cell * 0.85) + "px ui-monospace, Menlo, Consolas, monospace";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    const grid = buildGrid(snap);
    for (let y = 0; y < snap.height; y++) for (let x = 0; x < snap.width; x++) {
      const c = grid[y][x];
      ctx.fillStyle = "rgb(" + c.fg.join(",") + ")";
      ctx.fillText(c.ch, x * cell + cell / 2, y * cell + cell / 2 + 1);
    }
  }

  function fill(list, items) {
    list.replaceChildren(...items.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
  }

  function render(snap) {
    lastSnap = snap;
    document.title = snap.title ? snap.title + " — AiRogue" : "AiRogue";
    $("title").textContent = snap.title || "AiRogue";
    $("theme").textContent = snap.theme; $("plot").textContent = snap.plot;
    fill($("mechanics"), snap.mechanics);
    fill($("messages"), snap.messages);
    fill($("inventory"), snap.inventory.length ? snap.inventory : ["(empty)"]);
    $("counter").textContent = snap.items_collected + "/" + snap.items_total + " · turn " + snap.turn;
    const ov = $("overlay");
    ov.hidden = !snap.finished;
    if (snap.finished) ov.textContent = "You win! All " + snap.items_total + " relics collected in " + snap.turn + " turns.";
    draw(snap);
  }
  client.onSnapshot = render;

  async function act(command) {
    if (busy || !command) return;
    busy = true;
    try { await client.send(command); setStatus("live", "live"); }
    catch (e) { setStatus(e.message, "bad"); if (e.status === 404) start(true); }
    finally { busy = false; }
  }

  async function start(fresh) {
    try {
      let id = null;
      try { id = fresh ? null : localStorage.getItem("airogue-session"); } catch (e) {}
      if (id) await client.resume(id); else await client.newGame();
      try { localStorage.setItem("airogue-session", client.sessionId); } catch (e) {}
      setStatus("live", "live");
    } catch (e) { setStatus(e.status === 401 ? "token required (?token=…)" : e.message, "bad"); }
  }

  document.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const cmd = commandForKey(ev.key);
    if (cmd) { ev.preventDefault(); act(cmd); }
  });
  $("dpad").addEventListener("click", (ev) => {
    const b = ev.target.closest("button"); if (!b) return;
    act(b.hasAttribute("data-wait") ? { type: "wait" } : { type: "move", dx: +b.dataset.dx, dy: +b.dataset.dy });
  });
  $("new-game").addEventListener("click", () => start(true));
  $("lore-toggle").addEventListener("click", () => { const l = $("lore"); l.hidden = !l.hidden; });
  window.addEventListener("resize", () => lastSnap && draw(lastSnap));
  start(false);
})();

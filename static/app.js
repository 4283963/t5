(function () {
  const STORAGE_KEY = "text_adventure_game_id";
  const LOG_KEY = "text_adventure_log";
  const AMBIENT_INTERVAL = 60000;

  const state = {
    gameId: null,
    ambientTimer: null,
  };

  const el = {
    title: document.getElementById("title"),
    scene: document.getElementById("scene"),
    roomItems: document.getElementById("room-items"),
    inventory: document.getElementById("inventory"),
    log: document.getElementById("log"),
    form: document.getElementById("cmd-form"),
    cmd: document.getElementById("cmd"),
    restart: document.getElementById("restart-btn"),
  };

  function persistGameId() {
    try {
      if (state.gameId) localStorage.setItem(STORAGE_KEY, state.gameId);
      else localStorage.removeItem(STORAGE_KEY);
    } catch (e) {}
  }

  function loadGameId() {
    try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }

  function persistLog(entries) {
    try { localStorage.setItem(LOG_KEY, JSON.stringify(entries)); } catch (e) {}
  }

  function loadLog() {
    try {
      const raw = localStorage.getItem(LOG_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch (e) { return []; }
  }

  function clearStorage() {
    try {
      localStorage.removeItem(STORAGE_KEY);
      localStorage.removeItem(LOG_KEY);
    } catch (e) {}
  }

  function stopAmbientTimer() {
    if (state.ambientTimer) {
      clearInterval(state.ambientTimer);
      state.ambientTimer = null;
    }
  }

  function startAmbientTimer() {
    stopAmbientTimer();
    state.ambientTimer = setInterval(async () => {
      if (!state.gameId) return;
      try {
        const res = await fetch("/api/ambient/" + encodeURIComponent(state.gameId)).then((r) => r.json());
        if (res && res.ok && res.event) {
          appendLog("（环境）", { ok: true, message: res.event }, true);
        }
      } catch (e) {}
    }, AMBIENT_INTERVAL);
  }

  function appendLog(command, result, save) {
    const li = document.createElement("li");
    const cmdSpan = document.createElement("span");
    cmdSpan.className = "cmd";
    cmdSpan.textContent = "> " + command;
    const msgSpan = document.createElement("span");
    msgSpan.className = result && result.ok ? "ok" : "bad";
    msgSpan.textContent = "  " + (result ? result.message || "" : "");
    li.appendChild(cmdSpan);
    li.appendChild(msgSpan);
    el.log.appendChild(li);
    el.log.scrollTop = el.log.scrollHeight;

    if (save !== false) {
      const entries = loadLog();
      entries.push({ command, ok: !!(result && result.ok), message: (result && result.message) || "" });
      if (entries.length > 200) entries.splice(0, entries.length - 200);
      persistLog(entries);
    }
  }

  function restoreLog() {
    const entries = loadLog();
    el.log.innerHTML = "";
    entries.forEach((e) => appendLog(e.command, { ok: e.ok, message: e.message }, false));
  }

  function render(payload) {
    if (!payload) return;
    if (payload.scene) el.scene.textContent = payload.scene;
    if (payload.title) el.title.textContent = payload.title;

    const inv = payload.inventory || [];
    el.inventory.innerHTML = "";
    if (inv.length === 0) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "（空）";
      el.inventory.appendChild(li);
    } else {
      inv.forEach((name) => {
        const li = document.createElement("li");
        li.textContent = name;
        el.inventory.appendChild(li);
      });
    }

    const items = payload.room_items || [];
    if (items.length > 0) {
      el.roomItems.textContent = "这里可见物品：" + items.join("、");
    } else {
      el.roomItems.textContent = "";
    }
  }

  async function newGame() {
    const meta = await fetch("/api/meta").then((r) => r.json());
    render(meta);
    const res = await fetch("/api/new", { method: "POST" }).then((r) => r.json());
    state.gameId = res.game_id;
    persistGameId();
    render(res);
    el.log.innerHTML = "";
    clearStorage();
    persistGameId();
    startAmbientTimer();
    appendLog("新游戏开始", { ok: true, message: (meta.intro || "") });
  }

  async function restoreGame() {
    const savedId = loadGameId();
    if (!savedId) return false;
    try {
      const res = await fetch("/api/state/" + encodeURIComponent(savedId)).then((r) => r.json());
      if (!res || !res.ok) return false;
      state.gameId = savedId;
      render(res);
      restoreLog();
      startAmbientTimer();
      return true;
    } catch (e) {
      return false;
    }
  }

  async function submitCommand(command) {
    if (!state.gameId) return;
    const res = await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ game_id: state.gameId, command }),
    }).then((r) => r.json());
    render(res);
    appendLog(command, res);
  }

  el.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = el.cmd.value.trim();
    if (!val) return;
    el.cmd.value = "";
    submitCommand(val);
  });

  el.restart.addEventListener("click", () => {
    newGame();
  });

  (async function init() {
    const meta = await fetch("/api/meta").then((r) => r.json());
    render(meta);
    const restored = await restoreGame();
    if (!restored) newGame();
  })();
})();

(() => {
  "use strict";

  const { setLang, t, tr, trNote, applyStatic } = window.SATARK_I18N;

  // Per-tab ephemeral ID so opening multiple tabs acts as distinct players (Unit-1, Unit-2...)
  let playerId = sessionStorage.getItem("satark_pid");
  if (!playerId) {
    playerId = "u_" + Math.random().toString(36).slice(2, 10);
    sessionStorage.setItem("satark_pid", playerId);
  }

  let selectedMode = "flood";
  let selectedDifficulty = "cadet";
  let currentRoomId = null;
  let ws = null;
  let latestState = null;
  let zoneFilter = null;
  let lastTickElapsed = -1;
  let lastChaosActive = false;
  let activeScreenName = "";
  let lastScore = null;
  let seenCardIds = new Set();
  let seenFeedIds = new Set();
  let seenPingKeys = new Set();
  let lastTerrainKey = "";
  let manualLeave = false;
  let reconnectAttempt = 0;
  let reconnectTimer = null;

  // Web Audio API synthesizer + Haptic Feedback (zero external audio files)
  let audioCtx = null;
  let muted = false;
  let lastSirenStartMs = 0;
  let activeSirenStopper = null;

  function stopWarSiren() {
    if (activeSirenStopper) {
      try { activeSirenStopper(); } catch (_) {}
      activeSirenStopper = null;
    }
    lastSirenStartMs = 0;
  }

  function vibrate(pattern) {
    if (muted) return;
    if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
      try { navigator.vibrate(pattern); } catch (_) {}
    }
  }

  function stopVibration() {
    if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
      try { navigator.vibrate(0); } catch (_) {}
    }
  }

  function updateAudioHint() {
    const hint = document.getElementById("audioUnlockHint");
    if (!hint) return;
    const unlocked = !muted && audioCtx && audioCtx.state === "running";
    hint.classList.toggle("hidden", muted || unlocked);
    if (!muted && !unlocked && latestState && latestState.phase === "active" && latestState.panic > 70) {
      hint.textContent = t("audioHintPanic");
      hint.style.borderColor = "#ef4444";
      hint.style.color = "#fecaca";
      hint.style.background = "rgba(239, 68, 68, 0.25)";
    } else {
      hint.textContent = t("audioHint");
      hint.style.borderColor = "";
      hint.style.color = "";
      hint.style.background = "";
    }
  }

  function ensureAudio() {
    if (muted) return null;
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) audioCtx = new Ctx();
    }
    if (audioCtx && audioCtx.state === "suspended") {
      audioCtx.resume().then(() => {
        updateAudioHint();
        if (latestState && latestState.phase === "active" && latestState.panic > 70) {
          playWarSirenCycle();
        }
      }).catch(() => {});
    }
    updateAudioHint();
    return audioCtx;
  }

  function unlockOnGesture() {
    if (muted) return;
    const ctx = ensureAudio();
    if (!ctx) return;
    if (ctx.state === "suspended") {
      ctx.resume().then(() => {
        try {
          const buf = ctx.createBuffer(1, 1, 22050);
          const src = ctx.createBufferSource();
          src.buffer = buf;
          src.connect(ctx.destination);
          src.start(0);
        } catch (_) {}
        updateAudioHint();
        if (latestState && latestState.phase === "active" && latestState.panic > 70) {
          playWarSirenCycle();
        }
      }).catch(() => {});
    } else {
      updateAudioHint();
    }
  }
  ["pointerdown", "touchstart", "keydown", "click"].forEach((ev) => {
    window.addEventListener(ev, unlockOnGesture, { passive: true });
  });

  function playTone(freq, duration = 0.09, type = "sine", vol = 0.14) {
    const ctx = ensureAudio();
    if (!ctx || ctx.state !== "running") return;
    try {
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now);
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.linearRampToValueAtTime(vol, now + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + duration + 0.02);
    } catch (_) {}
  }

  function playWarSirenCycle() {
    const ctx = ensureAudio();
    if (!ctx || ctx.state !== "running") return;
    const nowMs = performance.now();
    if (nowMs - lastSirenStartMs < 3500) return;
    lastSirenStartMs = nowMs;

    try {
      const now = ctx.currentTime;
      const dur = 3.7;
      const osc1 = ctx.createOscillator();
      const osc2 = ctx.createOscillator();
      const filter = ctx.createBiquadFilter();
      const master = ctx.createGain();

      osc1.type = "sawtooth";
      osc2.type = "triangle";

      osc1.frequency.setValueAtTime(165, now);
      osc1.frequency.exponentialRampToValueAtTime(640, now + 1.65);
      osc1.frequency.setValueAtTime(640, now + 2.0);
      osc1.frequency.exponentialRampToValueAtTime(175, now + dur);

      osc2.frequency.setValueAtTime(248, now);
      osc2.frequency.exponentialRampToValueAtTime(960, now + 1.65);
      osc2.frequency.setValueAtTime(960, now + 2.0);
      osc2.frequency.exponentialRampToValueAtTime(260, now + dur);

      filter.type = "lowpass";
      filter.Q.value = 3.5;
      filter.frequency.setValueAtTime(550, now);
      filter.frequency.exponentialRampToValueAtTime(2100, now + 1.65);
      filter.frequency.exponentialRampToValueAtTime(600, now + dur);

      master.gain.setValueAtTime(0.001, now);
      master.gain.linearRampToValueAtTime(0.22, now + 0.35);
      master.gain.setValueAtTime(0.22, now + 2.8);
      master.gain.exponentialRampToValueAtTime(0.001, now + dur);

      osc1.connect(filter);
      osc2.connect(filter);
      filter.connect(master);
      master.connect(ctx.destination);

      osc1.start(now);
      osc2.start(now);
      osc1.stop(now + dur + 0.05);
      osc2.stop(now + dur + 0.05);

      activeSirenStopper = () => {
        const t = ctx.currentTime;
        master.gain.cancelScheduledValues(t);
        master.gain.setValueAtTime(Math.max(0.001, master.gain.value), t);
        master.gain.exponentialRampToValueAtTime(0.0001, t + 0.12);
        osc1.stop(t + 0.14);
        osc2.stop(t + 0.14);
      };
    } catch (_) {}
  }

  function playTick(panic, timeLeft) {
    if (panic > 70) {
      playWarSirenCycle();
      vibrate([460, 40, 480]);
      return;
    }
    stopWarSiren();
    if (panic >= 50 || timeLeft <= 12) {
      playTone(880, 0.06, "triangle", 0.12);
      setTimeout(() => playTone(660, 0.05, "triangle", 0.08), 240);
      vibrate([120]);
    } else {
      playTone(540, 0.04, "sine", 0.07);
    }
  }

  function scheduleToneSeq(notes) {
    const ctx = ensureAudio();
    if (!ctx) return;
    const run = () => {
      try {
        const base = ctx.currentTime + 0.02;
        notes.forEach(([offset, freq, dur, type, vol]) => {
          const t0 = base + offset;
          const osc = ctx.createOscillator();
          const g = ctx.createGain();
          osc.type = type;
          osc.frequency.setValueAtTime(freq, t0);
          g.gain.setValueAtTime(0.001, t0);
          g.gain.linearRampToValueAtTime(vol, t0 + 0.015);
          g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
          osc.connect(g);
          g.connect(ctx.destination);
          osc.start(t0);
          osc.stop(t0 + dur + 0.03);
        });
      } catch (_) {}
    };
    if (ctx.state === "suspended") {
      ctx.resume().then(run).catch(() => {});
    } else {
      run();
    }
  }

  function playTruthFlipAlert() {
    scheduleToneSeq([
      [0.0, 740, 0.14, "sawtooth", 0.24],
      [0.14, 520, 0.14, "sawtooth", 0.24],
      [0.29, 920, 0.22, "triangle", 0.28],
    ]);
    vibrate([120, 60, 180]);
  }

  function playVictoryFanfare() {
    // Rich triumphant C-major fanfare + sustained final chord
    scheduleToneSeq([
      [0.0, 523.25, 0.14, "triangle", 0.28],
      [0.12, 659.25, 0.14, "triangle", 0.28],
      [0.24, 783.99, 0.16, "triangle", 0.30],
      [0.38, 1046.5, 0.52, "triangle", 0.34],
      [0.38, 523.25, 0.52, "sine", 0.22],
      [0.38, 783.99, 0.52, "sine", 0.20],
    ]);
    vibrate([90, 40, 180]);
  }

  function playLossBuzzer() {
    scheduleToneSeq([
      [0.0, 330, 0.20, "sawtooth", 0.24],
      [0.18, 260, 0.22, "sawtooth", 0.24],
      [0.38, 185, 0.45, "sawtooth", 0.28],
    ]);
    vibrate([220, 60, 240]);
  }

  const $ = (id) => document.getElementById(id);
  const screens = {
    home: $("homeScreen"),
    lobby: $("lobbyScreen"),
    game: $("gameScreen"),
    reveal: $("revealScreen"),
    destruct: $("destructScreen"),
  };

  function showScreen(name) {
    const changed = name !== activeScreenName;
    activeScreenName = name;
    Object.entries(screens).forEach(([k, el]) => {
      el.classList.toggle("hidden", k !== name);
      if (k === name && changed) {
        el.classList.remove("screen-enter");
        void el.offsetWidth;
        el.classList.add("screen-enter");
      }
    });
  }

  function esc(str) {
    const d = document.createElement("div");
    d.textContent = String(str ?? "");
    return d.innerHTML;
  }

  function setRedAlert(active) {
    document.body.classList.toggle("panic-critical", active);
    const overlay = $("redAlertOverlay");
    if (overlay) overlay.classList.toggle("hidden", !active);
    if (!active) stopWarSiren();
  }

  function showToast(text, tone = "info") {
    const box = $("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${tone}`;
    el.textContent = text;
    box.appendChild(el);
    if (tone === "bad") {
      playTone(190, 0.22, "sawtooth", 0.16);
      vibrate([280, 70, 320]);
    } else if (tone === "warn") {
      playTone(360, 0.15, "square", 0.12);
      vibrate([180, 60, 220]);
    }
    setTimeout(() => el.remove(), 3400);
  }

  function syncMuteLabel() {
    $("muteBtn").textContent = t(muted ? "soundOff" : "soundOn");
  }

  $("muteBtn").addEventListener("click", () => {
    muted = !muted;
    syncMuteLabel();
    if (!muted) {
      unlockOnGesture();
      setTimeout(() => {
        playTone(740, 0.08, "sine", 0.12);
        vibrate([120]);
      }, 40);
    } else {
      stopWarSiren();
      stopVibration();
      updateAudioHint();
    }
  });

  $("audioUnlockHint").addEventListener("click", () => {
    unlockOnGesture();
    setTimeout(() => {
      playTone(740, 0.08, "sine", 0.12);
      vibrate([120]);
    }, 40);
  });

  // 10-Second Custom Drill Presets
  const PRESETS = {
    crowd: {
      title: "College Fest Crowd Surge",
      zones: "Main Gate, Stage Relay, Med Tent, East Exit",
      resources: "Security Squad, Ambulance, Barrier Team",
    },
    rail: {
      title: "Metro Rail Derailment",
      zones: "Platform-1, Signal Box, Tunnel Ward, Street Exit",
      resources: "Rescue Crane, Trauma Team, Evac Bus",
    },
    cyber: {
      title: "Smart Grid Cyber Outage",
      zones: "Substation-A, Auth Core, Billing Ops, Data Vault",
      resources: "SOC Team, Backup Gen, Net Patch",
    },
  };
  document.querySelectorAll(".preset-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = PRESETS[btn.dataset.preset];
      if (!p) return;
      $("customTitle").value = p.title;
      $("customZones").value = p.zones;
      $("customResources").value = p.resources;
      playTone(680, 0.06, "sine", 0.1);
      vibrate([80]);
    });
  });

  async function loadModes() {
    try {
      const res = await fetch("/api/scenarios");
      const data = await res.json();
      const grid = $("modeList");
      grid.innerHTML = "";

      data.modes.forEach((m) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.dataset.mode = m.id;
        btn.className = `mode-card ${m.id === selectedMode ? "selected" : ""}`;
        btn.innerHTML = `<div class="mode-name">${esc(tr(m.name))}</div><div class="mode-desc">${esc(tr(m.tagline))}</div>`;
        btn.addEventListener("click", () => selectMode(m.id));
        grid.appendChild(btn);
      });

      const customBtn = document.createElement("button");
      customBtn.type = "button";
      customBtn.dataset.mode = "custom";
      customBtn.className = `mode-card full-span ${selectedMode === "custom" ? "selected" : ""}`;
      customBtn.innerHTML = `<div class="mode-name">${esc(t("customModeName"))}</div><div class="mode-desc">${esc(t("customModeDesc"))}</div>`;
      customBtn.addEventListener("click", () => selectMode("custom"));
      grid.appendChild(customBtn);
    } catch (_) {
      showToast(t("toastModesErr"), "bad");
    }
  }

  function selectMode(modeId) {
    selectedMode = modeId;
    $("customBuilder").classList.toggle("hidden", modeId !== "custom");
    document.querySelectorAll(".mode-card").forEach((c) => {
      c.classList.toggle("selected", c.dataset.mode === modeId);
    });
  }

  let revealCuePlayed = false;
  let truthFlipCuePlayed = false;

  function syncDifficultyWinRules() {
    const isDet = selectedDifficulty === "detective";
    const winEl = $("winCondText");
    const lossEl = $("lossCondText");
    if (winEl) winEl.innerHTML = t(isDet ? "winDescDet" : "winDesc");
    if (lossEl) lossEl.innerHTML = t(isDet ? "lossDescDet" : "lossDesc");
  }

  document.querySelectorAll(".diff-card").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedDifficulty = btn.dataset.diff === "detective" ? "detective" : "cadet";
      document.querySelectorAll(".diff-card").forEach((c) => {
        c.classList.toggle("selected", c.dataset.diff === selectedDifficulty);
      });
      syncDifficultyWinRules();
      playTone(selectedDifficulty === "detective" ? 780 : 620, 0.06, "sine", 0.1);
      vibrate([70]);
    });
  });

  $("createRoomBtn").addEventListener("click", async () => {
    ensureAudio();
    const payload = { mode: selectedMode, difficulty: selectedDifficulty };
    if (selectedMode === "custom") {
      payload.custom_title = $("customTitle").value.trim() || "Custom Campus Crisis";
      payload.custom_zones = $("customZones").value.split(",").map((s) => s.trim()).filter(Boolean);
      payload.custom_resources = $("customResources").value.split(",").map((s) => s.trim()).filter(Boolean);
    }
    try {
      const res = await fetch("/api/rooms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      window.history.pushState({}, "", data.join_path);
      connectToRoom(data.room_id, data.lan_url);
    } catch (_) {
      showToast(t("toastCreateErr"), "bad");
    }
  });

  function extractRoomCode(raw) {
    const text = String(raw || "").trim();
    const urlMatch = text.match(/\/room\/([A-Za-z0-9]{4,8})/i);
    if (urlMatch) return urlMatch[1].toUpperCase();
    const codeMatch = text.match(/^([A-Za-z0-9]{4,8})$/);
    return codeMatch ? codeMatch[1].toUpperCase() : "";
  }

  function joinRoomWithCode(rawCode) {
    const code = extractRoomCode(rawCode);
    if (code.length < 4) {
      showToast(t("toastInvalidCode"), "warn");
      return false;
    }
    $("joinCodeInput").value = "";
    stopQrScanner();
    window.history.pushState({}, "", `/room/${code}`);
    connectToRoom(code);
    return true;
  }

  $("joinCodeBtn").addEventListener("click", () => {
    ensureAudio();
    joinRoomWithCode($("joinCodeInput").value);
  });

  $("joinCodeInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      ensureAudio();
      joinRoomWithCode($("joinCodeInput").value);
    }
  });

  // In-app Phone / Browser QR Scanner
  let qrStream = null;
  let qrScanTimer = null;

  function stopQrScanner() {
    if (qrScanTimer) {
      clearTimeout(qrScanTimer);
      qrScanTimer = null;
    }
    if (qrStream) {
      qrStream.getTracks().forEach((t) => {
        try { t.stop(); } catch (_) {}
      });
      qrStream = null;
    }
    const video = $("qrVideo");
    if (video) video.srcObject = null;
    const modal = $("qrScannerModal");
    if (modal) modal.classList.add("hidden");
  }

  const qrCanvas = document.createElement("canvas");
  const qrCtx = qrCanvas.getContext("2d", { willReadFrequently: true });

  function runJsQrOnRect(src, sx, sy, sw, sh, targetW, targetH) {
    if (typeof window.jsQR !== "function" || !qrCtx) return "";
    qrCanvas.width = targetW;
    qrCanvas.height = targetH;
    qrCtx.drawImage(src, sx, sy, sw, sh, 0, 0, targetW, targetH);
    const imgData = qrCtx.getImageData(0, 0, targetW, targetH);
    const decoded = window.jsQR(imgData.data, targetW, targetH, { inversionAttempts: "attemptBoth" });
    return decoded && decoded.data ? decoded.data : "";
  }

  async function decodeQrElement(src, natW, natH, fastOnly = false) {
    if (typeof window.BarcodeDetector === "function") {
      try {
        const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
        const results = await detector.detect(src);
        if (results && results.length && results[0].rawValue) return results[0].rawValue;
      } catch (_) {}
    }
    if (!natW || !natH) return "";
    const sizes = fastOnly ? [640] : [800, 1400];
    for (const maxSide of sizes) {
      const scale = Math.min(1, maxSide / Math.max(natW, natH));
      const tw = Math.max(1, Math.round(natW * scale));
      const th = Math.max(1, Math.round(natH * scale));
      const found = runJsQrOnRect(src, 0, 0, natW, natH, tw, th);
      if (found) return found;
    }
    if (fastOnly) return "";
    const cw = Math.max(1, Math.round(natW * 0.65));
    const ch = Math.max(1, Math.round(natH * 0.65));
    const sx = Math.round((natW - cw) / 2);
    const sy = Math.round((natH - ch) / 2);
    const scaleC = Math.min(1, 960 / Math.max(cw, ch));
    return runJsQrOnRect(src, sx, sy, cw, ch, Math.max(1, Math.round(cw * scaleC)), Math.max(1, Math.round(ch * scaleC)));
  }

  async function startQrScanner() {
    ensureAudio();
    const modal = $("qrScannerModal");
    const status = $("qrStatusMsg");
    const videoWrap = $("qrVideoWrap");
    modal.classList.remove("hidden");

    const hasDecoder = typeof window.jsQR === "function" || typeof window.BarcodeDetector === "function";
    const canLiveCam = Boolean(
      hasDecoder && navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function"
    );

    if (!canLiveCam) {
      videoWrap.classList.add("hidden");
      status.textContent = t("qrTapCamMsg");
      return;
    }

    videoWrap.classList.remove("hidden");
    status.textContent = t("qrStartCam");
    try {
      qrStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      const video = $("qrVideo");
      video.srcObject = qrStream;
      await video.play();
      status.textContent = t("qrScanning");

      const poll = async () => {
        if (!qrStream || modal.classList.contains("hidden")) return;
        try {
          if (video.readyState >= 2) {
            const raw = await decodeQrElement(video, video.videoWidth, video.videoHeight, true);
            if (raw) {
              const code = extractRoomCode(raw);
              if (code) {
                playTone(840, 0.1, "sine", 0.14);
                vibrate([120]);
                joinRoomWithCode(code);
                return;
              }
            }
          }
        } catch (_) {}
        qrScanTimer = setTimeout(poll, 200);
      };
      qrScanTimer = setTimeout(poll, 220);
    } catch (_) {
      videoWrap.classList.add("hidden");
      status.textContent = t("qrCamBlocked");
    }
  }

  $("scanQrBtn").addEventListener("click", startQrScanner);
  $("closeQrModalBtn").addEventListener("click", stopQrScanner);
  $("qrScannerModal").addEventListener("click", (e) => {
    if (e.target === $("qrScannerModal")) stopQrScanner();
  });

  $("qrPhotoBtn").addEventListener("click", () => {
    $("qrPhotoInput").value = "";
    $("qrPhotoInput").click();
  });

  $("qrPhotoInput").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const status = $("qrStatusMsg");
    status.textContent = t("qrDecoding");
    const imgUrl = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const image = new Image();
        image.onload = () => resolve(image);
        image.onerror = () => reject(new Error("Image load failed"));
        image.src = imgUrl;
      });
      const raw = await decodeQrElement(img, img.naturalWidth, img.naturalHeight, false);
      const code = extractRoomCode(raw);
      if (code) {
        playTone(840, 0.1, "sine", 0.14);
        vibrate([120]);
        joinRoomWithCode(code);
      } else {
        status.textContent = t("qrNotFound");
      }
    } catch (_) {
      status.textContent = t("qrReadErr");
    } finally {
      URL.revokeObjectURL(imgUrl);
    }
  });

  function openQrZoom() {
    if (!currentRoomId) return;
    $("qrZoomCode").textContent = currentRoomId;
    $("qrZoomImg").src = `/api/qr/${currentRoomId}`;
    $("qrZoomModal").classList.add("open");
    playTone(680, 0.05, "sine", 0.09);
  }

  function closeQrZoom() {
    $("qrZoomModal").classList.remove("open");
  }

  $("lobbyQrWrap").addEventListener("click", openQrZoom);
  $("closeQrZoomBtn").addEventListener("click", closeQrZoom);
  $("qrZoomModal").addEventListener("click", (e) => {
    if (e.target === $("qrZoomModal") || e.target.closest(".qr-zoom-frame")) closeQrZoom();
  });
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeQrZoom();
      stopQrScanner();
    }
  });

  function connectToRoom(roomId, lanUrlOverride = null) {
    currentRoomId = roomId;
    manualLeave = false;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (ws) {
      try {
        ws.onclose = null;
        ws.close();
      } catch (_) {}
    }

    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${window.location.host}/ws/${roomId}/${playerId}`);

    const joinUrl = lanUrlOverride || `${window.location.origin}/room/${roomId}`;
    $("lobbyRoomCode").textContent = roomId;
    $("lobbyLinkInput").value = joinUrl;
    $("lobbyQrImg").src = `/api/qr/${roomId}`;

    ws.onopen = () => {
      if (reconnectAttempt > 0) {
        showToast(t("toastReconnected"), "info");
      }
      reconnectAttempt = 0;
    };

    ws.onmessage = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.type === "state") {
        latestState = msg;
        renderState(msg);
      } else if (msg.type === "toast") {
        showToast(trNote(msg.text), msg.tone);
      } else if (msg.type === "room_wiped") {
        manualLeave = true;
        if (reconnectTimer) {
          clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
        setRedAlert(false);
        stopVibration();
        closeQrZoom();
        document.body.classList.remove("blackout-active");
        $("joinCodeInput").value = "";
        showScreen("destruct");
        $("destructActive").classList.add("hidden");
        $("destructDone").classList.remove("hidden");
        playTone(620, 0.16, "sine", 0.14);
        vibrate([220]);
      }
    };

    ws.onclose = () => {
      if (manualLeave || !currentRoomId || (latestState && latestState.phase === "destruct")) {
        return;
      }
      if (reconnectAttempt === 0) {
        showToast(t("toastReconnecting"), "warn");
      }
      reconnectAttempt += 1;
      const delayMs = Math.min(4000, 800 + reconnectAttempt * 600);
      reconnectTimer = setTimeout(() => {
        if (!manualLeave && currentRoomId) {
          connectToRoom(currentRoomId);
        }
      }, delayMs);
    };
  }

  function tryInstantReconnect() {
    if (!manualLeave && currentRoomId && (!ws || ws.readyState === WebSocket.CLOSED)) {
      if (!latestState || latestState.phase !== "destruct") {
        connectToRoom(currentRoomId);
      }
    }
  }
  window.addEventListener("online", tryInstantReconnect);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") tryInstantReconnect();
  });

  function sendAction(action, extra = {}) {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ensureAudio();
    ws.send(JSON.stringify({ action, ...extra }));
  }

  $("copyLinkBtn").addEventListener("click", async () => {
    const val = $("lobbyLinkInput").value;
    try {
      await navigator.clipboard.writeText(val);
      showToast(t("toastCopied"), "info");
    } catch (_) {
      $("lobbyLinkInput").select();
      document.execCommand("copy");
      showToast(t("toastCopiedShort"), "info");
    }
  });

  $("openTabBtn").addEventListener("click", () => {
    if (currentRoomId) {
      window.open(`${window.location.origin}/room/${currentRoomId}`, "_blank");
    }
  });
  $("addBotBtn").addEventListener("click", () => sendAction("add_bot"));
  document.querySelectorAll(".role-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      sendAction("set_role", { role: btn.dataset.role });
      playTone(680, 0.05, "sine", 0.09);
    });
  });

  $("startGameBtn").addEventListener("click", () => sendAction("start_game"));
  $("copyResultBtn").addEventListener("click", async () => {
    if (!latestState || !latestState.verdict) return;
    const v = latestState.verdict;
    const mode = latestState.scenario ? latestState.scenario.name : "SATARK";
    const diff = latestState.difficulty === "detective" ? "Detective" : "Cadet";
    const txt = `🛡️ SATARK • ${mode} (${diff}) • Score: ${v.score ?? latestState.score} • Stability: ${v.stability ?? latestState.stability}% • ${v.won ? "🏆 WIN" : "💥 LOSS"}`;
    try {
      await navigator.clipboard.writeText(txt);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = txt;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    showToast(t("toastResultCopied"), "info");
    playTone(840, 0.07, "sine", 0.1);
  });
  $("bossRespondBtn").addEventListener("click", () => sendAction("boss_respond"));
  $("destructNowBtn").addEventListener("click", () => sendAction("trigger_destruct_now"));
  $("clearFilterBtn").addEventListener("click", () => {
    zoneFilter = null;
    if (latestState) renderState(latestState);
  });

  function leaveToHome() {
    manualLeave = true;
    reconnectAttempt = 0;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    setRedAlert(false);
    stopWarSiren();
    stopVibration();
    stopQrScanner();
    closeQrZoom();
    document.body.classList.remove("blackout-active");
    $("joinCodeInput").value = "";
    $("lobbyRoomCode").textContent = "------";
    $("lobbyLinkInput").value = "";
    if (ws) {
      try {
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ action: "leave_room" }));
        }
        ws.close();
      } catch (_) {}
      ws = null;
    }
    latestState = null;
    currentRoomId = null;
    zoneFilter = null;
    lastTickElapsed = -1;
    lastChaosActive = false;
    lastScore = null;
    seenCardIds.clear();
    seenFeedIds.clear();
    seenPingKeys.clear();
    lastTerrainKey = "";
    window.history.pushState({}, "", "/");
    showScreen("home");
    loadModes();
  }

  $("lobbyBackBtn").addEventListener("click", leaveToHome);
  $("gameBackBtn").addEventListener("click", leaveToHome);
  $("revealBackBtn").addEventListener("click", leaveToHome);
  $("playAgainBtn").addEventListener("click", leaveToHome);

  function renderState(s) {
    const youObj = s.players.find((p) => p.id === s.you);
    const yourCallsign = youObj ? youObj.callsign : "Unit-1";

    if (s.phase === "lobby") {
      revealCuePlayed = false;
      truthFlipCuePlayed = false;
      setRedAlert(false);
      document.body.classList.remove("blackout-active");
      $("joinCodeInput").value = "";
      lastScore = null;
      seenCardIds.clear();
      seenFeedIds.clear();
      seenPingKeys.clear();
      lastTerrainKey = "";
      updateAudioHint();
      showScreen("lobby");
      $("lobbyModeBadge").textContent = tr(s.scenario.name);
      const isDet = s.difficulty === "detective";
      $("lobbyDiffBadge").textContent = isDet ? t("diffDetectivePill") : t("diffCadetPill");
      $("lobbyDiffBadge").className = `tag-pill ${isDet ? "amber" : "green"}`;
      $("lobbyModeTagline").textContent = tr(s.scenario.tagline);
      $("lobbyYouBadge").textContent = `${t("youLabel")}: ${yourCallsign}`;
      $("lobbyPlayerCount").textContent = String(s.players.length);
      $("addBotBtn").disabled = s.players.length >= 4;
      document.querySelectorAll(".role-btn").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.role === (s.your_role || "scout"));
      });
      const roleIcon = { scout: "🔭", dispatcher: "🚑", analyst: "🕵️" };
      $("lobbyPlayersList").innerHTML = s.players
        .map(
          (p) => `
          <div class="player-item">
            <strong>${p.is_bot ? "🤖 " : ""}${esc(p.callsign)} ${p.id === s.you ? esc(t("youTag")) : ""} <span class="muted-xs">${roleIcon[p.role] || "🔭"} ${esc(p.role || "scout")}</span></strong>
            <span class="tag-pill ${p.connected ? "green" : ""}">${esc(p.connected ? t("playerReady") : t("playerOffline"))}</span>
          </div>`
        )
        .join("");
      return;
    }

    if (s.phase === "active") {
      revealCuePlayed = false;
      closeQrZoom();
      showScreen("game");
      updateAudioHint();
      if (s.elapsed !== lastTickElapsed) {
        lastTickElapsed = s.elapsed;
        playTick(s.panic, s.time_left);
      }
      if (!truthFlipCuePlayed && Array.isArray(s.feed) && s.feed.some((f) => String(f.text || "").includes("TRUTH FLIP"))) {
        truthFlipCuePlayed = true;
        playTruthFlipAlert();
      }

      $("gameTimer").textContent = `${s.time_left}s`;
      $("timerBox").classList.toggle("urgent", s.time_left <= 15);
      const scoreEl = $("gameScore");
      scoreEl.textContent = String(s.score);
      if (lastScore !== null && s.score !== lastScore) {
        const cls = s.score > lastScore ? "up" : "down";
        scoreEl.classList.remove("score-pop", "up", "down");
        void scoreEl.offsetWidth;
        scoreEl.classList.add("score-pop", cls);
      }
      lastScore = s.score;
      $("stabilityPct").textContent = `${s.stability}%`;
      $("panicPct").textContent = `${s.panic}%`;
      $("gameModePill").textContent = tr(s.scenario.name);
      const isDet = s.difficulty === "detective";
      $("gameDiffPill").textContent = isDet ? t("diffDetectivePill") : t("diffCadetPill");
      $("gameDiffPill").className = `tag-pill ${isDet ? "amber" : "green"}`;
      $("quickHintText").innerHTML = isDet ? t("hintDetective") : t("hintCadet");
      const streak = Number(s.your_streak || 0);
      const streakEl = $("streakBadge");
      streakEl.textContent = streak >= 3 ? `🔥 ${streak}x (+5)` : `🔥 ${streak}`;
      streakEl.className = `tag-pill ${streak >= 3 ? "streak-hot" : ""}`;
      $("gameYouPill").textContent = `${t("youLabel")}: ${yourCallsign}`;

      const fill = $("panicFill");
      fill.style.width = `${s.panic}%`;
      fill.className = "meter-fill " + (s.panic > 70 ? "crit" : s.panic >= 45 ? "warn" : "");
      setRedAlert(s.panic > 70);

      // Surprise Chaos Banner
      const chaos = s.chaos;
      const banner = $("chaosBanner");
      const blackoutOn = Boolean(chaos && chaos.type === "SIGNAL_BLACKOUT");
      const shuffleOn = Boolean(chaos && chaos.type === "PANIC_SHUFFLE");
      document.body.classList.toggle("blackout-active", blackoutOn);

      if (chaos) {
        if (!lastChaosActive) {
          lastChaosActive = true;
          playTone(260, 0.28, "sawtooth", 0.18);
          vibrate([300, 60, 300, 60, 450]);
        }
        banner.classList.remove("hidden");
        const labels = {
          SIGNAL_BLACKOUT: t("chaosBlackout"),
          RESOURCE_BREAKDOWN: t("chaosBreakdown"),
          DUAL_TAP_BOSS: t("chaosBoss"),
          PANIC_SHUFFLE: t("chaosShuffle"),
        };
        $("chaosBannerText").textContent = labels[chaos.type] || t("chaosDefault");
        $("chaosTimer").textContent = `${chaos.ends_in}s`;

        if (chaos.type === "DUAL_TAP_BOSS") {
          $("chaosBossWrap").classList.remove("hidden");
          $("bossRespondBtn").textContent = `${t("bossRespondBtn")} (${chaos.boss_responders.length}/2)`;
        } else {
          $("chaosBossWrap").classList.add("hidden");
        }
      } else {
        lastChaosActive = false;
        banner.classList.add("hidden");
      }

      // Resources Dock
      $("resourcesList").innerHTML = s.resources
        .map((r) => {
          let sub = t("resReady");
          if (r.status === "deployed") sub = `${r.claimed_by} → ${tr(r.target_zone)} (${r.cooldown_left}s)`;
          else if (r.status === "broken") sub = `${t("resBroken")} (${r.cooldown_left}s)`;
          return `
            <div class="res-pill ${r.status}">
              <span>${esc(r.icon)} <strong>${esc(tr(r.name))}</strong></span>
              <span class="muted-xs">${esc(sub)}</span>
            </div>`;
        })
        .join("");

      renderZoneMap(s);
      const latestBox = $("latestFeedBox");
      if (s.feed && s.feed.length > 0) {
        const topItem = s.feed[0];
        latestBox.classList.remove("hidden", "good", "bad", "warn");
        latestBox.classList.add(topItem.tone || "info");
        latestBox.innerHTML = `<span class="latest-lbl">${esc(t("latestBadge"))}</span>${esc(trNote(topItem.text))}`;
      } else {
        latestBox.classList.add("hidden");
      }

      $("liveFeedList").innerHTML = (s.feed || [])
        .slice(1, 5)
        .map((f) => {
          const isNew = !seenFeedIds.has(f.id);
          seenFeedIds.add(f.id);
          return `<li class="${esc(f.tone)} ${isNew ? "feed-enter" : ""}">${esc(trNote(f.text))}</li>`;
        })
        .join("");

      $("clearFilterBtn").classList.toggle("hidden", !zoneFilter);
      const pendingCards = s.cards
        .filter((c) => c.status === "pending" && (!zoneFilter || c.zone_id === zoneFilter))
        .sort((a, b) => a.spawn_at - b.spawn_at);
      const handledCards = s.cards
        .filter((c) => c.status !== "pending")
        .sort((a, b) => b.spawn_at - a.spawn_at);

      $("activeCountBadge").textContent = String(pendingCards.length);
      $("emptyQueueMsg").classList.toggle("hidden", pendingCards.length > 0);
      processIncomingPings(pendingCards, yourCallsign);
      renderCards(pendingCards, s.resources, s.elapsed, shuffleOn, yourCallsign);

      $("handledCount").textContent = String(handledCards.length);
      $("handledList").innerHTML = handledCards.length
        ? handledCards
            .slice(0, 6)
            .map((c) => {
              const icon = c.status === "resolved" ? "✅" : c.status === "flagged" ? "🛡️" : "⏰";
              const label =
                c.status === "resolved"
                  ? t("handledStabilized")
                  : c.status === "flagged"
                    ? t("handledBlocked")
                    : t("handledExpired");
              return `<li class="${esc(c.status)}"><span>${icon} <strong>${esc(tr(c.zone_name))}</strong></span><span class="handled-badge">${esc(label)}</span></li>`;
            })
            .join("")
        : `<li class="muted-xs">${esc(t("noHandledYet"))}</li>`;
      return;
    }

    if (s.phase === "reveal") {
      setRedAlert(false);
      stopVibration();
      document.body.classList.remove("blackout-active");
      showScreen("reveal");
      const v = s.verdict || {};
      if (!revealCuePlayed) {
        revealCuePlayed = true;
        if (v.won) playVictoryFanfare();
        else playLossBuzzer();
      }
      $("revealHero").classList.toggle("lost", !v.won);
      const verdictText = v.won ? t("verdictWon") : t("verdictLost");
      $("revealVerdictPill").textContent = verdictText;
      $("revealTitle").textContent = v.title ? (v.won ? t("verdictWon") : t("verdictLost")) : t("roundComplete");
      $("revealCountdown").textContent = `${s.time_left}s`;
      $("rScore").textContent = String(v.score ?? s.score);
      $("rStability").textContent = `${v.stability ?? s.stability}%`;
      $("rSaved").textContent = `${v.genuine_saved ?? 0}/${v.genuine_total ?? 0}`;
      $("rRumours").textContent = `${v.rumours_caught ?? 0}/${v.rumours_total ?? 0}`;
      $("rWasted").textContent = String(v.resources_wasted ?? 0);

      const lb = v.leaderboard || [];
      $("mvpList").innerHTML = lb.length
        ? lb
            .map((p, idx) => {
              const isMvp = idx === 0 && p.points > 0;
              const topCls = isMvp ? " top-mvp" : "";
              const mvpTag = isMvp ? t("roundMvpTag") : "";
              const youTag = p.id === s.you ? ` ${t("youTag")}` : "";
              const glitchPart = p.glitches_caught > 0 ? ` • 👁️ ${p.glitches_caught} ${t("glitchLbl")}` : "";
              const mistakePart = p.mistakes > 0 ? ` • ❌ ${p.mistakes}` : "";
              return `
                <div class="debrief-item mvp-card${topCls}">
                  <div>
                    <div><strong>${esc(mvpTag)}${esc(p.callsign)}${esc(youTag)}</strong> <span class="tag-pill ${isMvp ? "amber" : ""}">${esc(tr(p.badge))}</span></div>
                    <div class="muted-xs" style="margin-top:4px;">🚑 ${p.saves} ${esc(t("savedLbl"))} • 🕵️ ${p.fakes_caught} ${esc(t("fakesLbl"))}${esc(glitchPart)}${esc(mistakePart)}</div>
                  </div>
                  <span class="tag-pill ${p.points >= 0 ? "green" : "red"}">${p.points >= 0 ? `+${p.points}` : p.points} ${esc(t("ptsLbl"))}</span>
                </div>`;
            })
            .join("")
        : `<div class="muted-xs">${esc(t("noPlayersYet"))}</div>`;

      $("debriefList").innerHTML = s.cards
        .map((c) => {
          const badgeCls = c.kind === "genuine" ? "green" : "";
          const glitchedTag = c.was_compromised ? t("glitchedTag") : "";
          const kindLbl =
            c.kind === "genuine" ? t("kindGenuine") : c.kind === "rumour" ? t("kindRumour") : t("kindDuplicate");
          const tipHtml = c.coach_tip ? `<div class="coach-tip-line">🧠 ${esc(trNote(c.coach_tip))}</div>` : "";
          return `
            <div class="debrief-item">
              <div>
                <strong>${esc(tr(c.zone_name))}:</strong> ${esc(c.outcome_note ? trNote(c.outcome_note) : tr(c.claim))}
                <span class="muted-xs">${esc(glitchedTag)}</span>
                ${tipHtml}
              </div>
              <span class="tag-pill ${badgeCls}">${esc(kindLbl)}</span>
            </div>`;
        })
        .join("");
      return;
    }

    if (s.phase === "destruct") {
      setRedAlert(false);
      document.body.classList.remove("blackout-active");
      showScreen("destruct");
      $("destructActive").classList.remove("hidden");
      $("destructDone").classList.add("hidden");
      $("destructTimer").textContent = String(s.destruct_left);
      playTone(440, 0.09, "square", 0.12);
      vibrate([220]);
    }
  }

  const ZONE_ICONS = {
    flood: { z1: "🌉", z2: "⚡", z3: "🏥", z4: "⚓" },
    fire: { z1: "🧪", z2: "🔌", z3: "🏢", z4: "🚧" },
    blackout: { z1: "⚡", z2: "🖥️", z3: "🏥", z4: "🩸" },
    quake: { z1: "🛣️", z2: "🚦", z3: "🚇", z4: "⛺" },
    custom: { z1: "📍", z2: "⚡", z3: "🏥", z4: "🚨" },
  };

  function mapPt(z) {
    return { x: Math.round(z.x * 1.06), y: Math.round(z.y * 1.24 + 14) };
  }

  function buildScenarioTerrain(scenarioId, routes, ptMap) {
    const roadPaths = routes
      .map(([a, b]) => {
        const pa = ptMap[a];
        const pb = ptMap[b];
        if (!pa || !pb) return "";
        return `
          <line x1="${pa.x}" y1="${pa.y}" x2="${pb.x}" y2="${pb.y}" stroke="#1e293b" stroke-width="13" stroke-linecap="round" />
          <line class="zone-route" x1="${pa.x}" y1="${pa.y}" x2="${pb.x}" y2="${pb.y}" stroke="#64748b" stroke-width="2" stroke-dasharray="8 7" />
        `;
      })
      .join("");

    const compass = `
      <g transform="translate(504, 28)" opacity="0.82">
        <circle r="15" fill="#0f172a" stroke="#334155" stroke-width="1.5" />
        <polygon points="0,-11 3.5,0 -3.5,0" fill="#38bdf8" />
        <polygon points="0,11 3.5,0 -3.5,0" fill="#475569" />
        <text y="-16" text-anchor="middle" font-size="9" font-weight="800" fill="#7dd3fc">N</text>
      </g>
      <g transform="translate(18, 298)" opacity="0.72">
        <line x1="0" y1="0" x2="48" y2="0" stroke="#64748b" stroke-width="2" />
        <line x1="0" y1="-4" x2="0" y2="4" stroke="#64748b" stroke-width="2" />
        <line x1="48" y1="-4" x2="48" y2="4" stroke="#64748b" stroke-width="2" />
        <text x="54" y="3" font-size="9" font-weight="700" fill="#94a3b8">500m</text>
      </g>
    `;

    if (scenarioId === "flood") {
      const riverD = "M -15,196 C 45,172 68,110 105,112 C 155,114 162,166 230,158 C 305,148 368,186 446,174 C 492,166 518,132 555,118";
      return `
        <rect width="540" height="315" fill="#081421" />
        <ellipse cx="275" cy="70" rx="180" ry="62" fill="#0c2822" opacity="0.58" />
        <ellipse cx="260" cy="252" rx="195" ry="56" fill="#0c2822" opacity="0.48" />
        <path d="M 35,45 Q 150,22 280,38 T 515,48" fill="none" stroke="#134e4a" stroke-width="1.2" opacity="0.45" />
        <path d="M 20,265 Q 175,282 325,256 T 520,275" fill="none" stroke="#134e4a" stroke-width="1.2" opacity="0.45" />
        <ellipse cx="330" cy="162" rx="28" ry="11" fill="#3f2e18" opacity="0.75" />
        <path d="${riverD}" fill="none" stroke="#0e7490" stroke-width="64" stroke-linecap="round" opacity="0.34" />
        <path d="${riverD}" fill="none" stroke="#0369a1" stroke-width="42" stroke-linecap="round" opacity="0.9" />
        <path class="river-current" d="${riverD}" fill="none" stroke="#38bdf8" stroke-width="3.2" stroke-dasharray="15 16" stroke-linecap="round" opacity="0.78" />
        <path class="river-current" d="${riverD}" fill="none" stroke="#bae6fd" stroke-width="1.5" stroke-dasharray="6 24" stroke-linecap="round" opacity="0.55" />
        ${roadPaths}
        <g>
          <rect x="55" y="95" width="80" height="36" rx="5" fill="#334155" stroke="#94a3b8" stroke-width="2" />
          <line x1="60" y1="100" x2="130" y2="100" stroke="#cbd5e1" stroke-width="1.5" />
          <line x1="60" y1="126" x2="130" y2="126" stroke="#cbd5e1" stroke-width="1.5" />
        </g>
        <g>
          <rect x="240" y="72" width="72" height="44" rx="7" fill="#172554" stroke="#64748b" stroke-width="1.8" stroke-dasharray="4 3" />
        </g>
        <g>
          <rect x="236" y="206" width="80" height="48" rx="8" fill="#1e1b2e" stroke="#64748b" stroke-width="1.8" />
          <path d="M 294,218 H 308 M 301,211 V 225" stroke="#ef4444" stroke-width="3" opacity="0.65" />
        </g>
        <g>
          <rect x="415" y="168" width="60" height="18" rx="3" fill="#78350f" stroke="#d97706" stroke-width="1.5" />
          <line x1="425" y1="168" x2="425" y2="186" stroke="#b45309" stroke-width="1.5" />
          <line x1="445" y1="168" x2="445" y2="186" stroke="#b45309" stroke-width="1.5" />
          <line x1="465" y1="168" x2="465" y2="186" stroke="#b45309" stroke-width="1.5" />
        </g>
        ${compass}
      `;
    }

    if (scenarioId === "fire") {
      return `
        <rect width="540" height="315" fill="#0b1422" />
        <rect x="138" y="108" width="248" height="114" rx="22" fill="#0b281c" stroke="#14532d" stroke-width="2.2" />
        <circle cx="262" cy="165" r="22" fill="#0f293a" stroke="#1e40af" stroke-width="1.5" opacity="0.8" />
        <rect x="472" y="16" width="48" height="283" rx="6" fill="#161f30" stroke="#334155" stroke-width="1.5" />
        ${roadPaths}
        <rect x="64" y="82" width="72" height="48" rx="7" fill="#1e293b" stroke="#475569" stroke-width="2" />
        <rect x="234" y="76" width="72" height="48" rx="7" fill="#1e293b" stroke="#475569" stroke-width="2" />
        <rect x="228" y="204" width="84" height="48" rx="7" fill="#1e293b" stroke="#475569" stroke-width="2" />
        <rect x="412" y="144" width="56" height="44" rx="7" fill="#27272a" stroke="#f59e0b" stroke-width="1.8" />
        <line x1="472" y1="166" x2="518" y2="166" stroke="#f59e0b" stroke-width="3" stroke-dasharray="6 4" />
        ${compass}
      `;
    }

    if (scenarioId === "blackout") {
      return `
        <rect width="540" height="315" fill="#071120" />
        <g stroke="#142642" stroke-width="1">
          <path d="M0,52 H540 M0,104 H540 M0,156 H540 M0,208 H540 M0,260 H540 M90,0 V315 M180,0 V315 M270,0 V315 M360,0 V315 M450,0 V315" />
        </g>
        <rect x="46" y="48" width="448" height="218" rx="16" fill="rgba(15, 23, 42, 0.55)" stroke="#1e3a5f" stroke-width="2.2" stroke-dasharray="9 6" />
        ${roadPaths}
        <rect x="60" y="92" width="72" height="50" rx="7" fill="#172033" stroke="#d97706" stroke-width="1.8" />
        <rect x="234" y="68" width="78" height="50" rx="7" fill="#172033" stroke="#64748b" stroke-width="1.8" />
        <rect x="232" y="204" width="84" height="50" rx="7" fill="#172033" stroke="#64748b" stroke-width="1.8" />
        <rect x="408" y="136" width="74" height="50" rx="7" fill="#172033" stroke="#64748b" stroke-width="1.8" />
        ${compass}
      `;
    }

    if (scenarioId === "quake") {
      return `
        <rect width="540" height="315" fill="#101521" />
        <polyline points="18,278 102,220 165,235 255,148 340,165 445,82 522,38" fill="none" stroke="#92400e" stroke-width="3" stroke-dasharray="6 5" opacity="0.78" />
        <path d="M 192,256 Q 270,162 348,256 Z" fill="#1e1b2e" stroke="#475569" stroke-width="2.2" />
        <path d="M 244,242 A 26,22 0 0 1 296,242" fill="#090d16" stroke="#94a3b8" stroke-width="2" />
        ${roadPaths}
        <rect x="55" y="95" width="80" height="36" rx="6" fill="#334155" stroke="#94a3b8" stroke-width="1.8" />
        <polygon points="424,136 445,114 466,136" fill="#78350f" stroke="#f59e0b" stroke-width="1.6" />
        <polygon points="452,144 470,126 488,144" fill="#78350f" stroke="#f59e0b" stroke-width="1.4" />
        ${compass}
      `;
    }

    return `
      <rect width="540" height="315" fill="#0b1322" />
      <g stroke="#17243b" stroke-width="1">
        <path d="M0,78 H540 M0,157 H540 M0,236 H540 M135,0 V315 M270,0 V315 M405,0 V315" />
      </g>
      <ellipse cx="270" cy="155" rx="132" ry="62" fill="#0d2621" opacity="0.45" />
      ${roadPaths}
      ${compass}
    `;
  }

  function renderZoneMap(s) {
    const terrainLayer = $("zoneTerrainLayer");
    const overlayLayer = $("zoneOverlayLayer");
    const zones = s.scenario.zones;
    const zMap = Object.fromEntries(zones.map((z) => [z.id, z]));
    const ptMap = Object.fromEntries(zones.map((z) => [z.id, mapPt(z)]));
    const filterBadge = $("zoneFilterBadge");

    if (zoneFilter && zMap[zoneFilter]) {
      filterBadge.textContent = `${t("filteringTag")} ${tr(zMap[zoneFilter].name)}`;
      filterBadge.classList.remove("hidden");
    } else {
      filterBadge.classList.add("hidden");
    }

    const tKey = `${s.scenario.id}:${zones.map((z) => z.id).join(",")}`;
    if (lastTerrainKey !== tKey) {
      lastTerrainKey = tKey;
      terrainLayer.innerHTML = buildScenarioTerrain(s.scenario.id, s.scenario.routes, ptMap);
    }

    const iconSet = ZONE_ICONS[s.scenario.id] || ZONE_ICONS.custom;
    let html = "";

    zones.forEach((z) => {
      const pt = ptMap[z.id];
      const pendingList = s.cards.filter((c) => c.zone_id === z.id && c.status === "pending");
      const pendingCount = pendingList.length;
      const escalated = pendingList.some((c) => c.escalated);
      const resolved = s.cards.some((c) => c.zone_id === z.id && c.status === "resolved");
      const deployedHere = s.resources.filter((r) => r.status === "deployed" && r.target_zone === z.name);

      let fill = "#1e293b";
      let stroke = "#38bdf8";
      if (escalated) { fill = "#7f1d1d"; stroke = "#ef4444"; }
      else if (pendingCount > 0) { fill = "#78350f"; stroke = "#f59e0b"; }
      else if (resolved) { fill = "#064e3b"; stroke = "#10b981"; }

      const pulseRing = escalated
        ? `<circle class="zone-pulse crit" cx="${pt.x}" cy="${pt.y}" r="25" />`
        : pendingCount > 0
          ? `<circle class="zone-pulse warn" cx="${pt.x}" cy="${pt.y}" r="25" />`
          : "";
      const filterRing =
        zoneFilter === z.id
          ? `<circle cx="${pt.x}" cy="${pt.y}" r="32" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-dasharray="5 3" />`
          : "";

      let statusPill = "";
      if (escalated) {
        statusPill = `<circle cx="${pt.x + 20}" cy="${pt.y - 19}" r="11" fill="#dc2626" stroke="#fecaca" stroke-width="1.5" />
          <text x="${pt.x + 20}" y="${pt.y - 15}" text-anchor="middle" class="zone-count-txt">2×</text>`;
      } else if (pendingCount > 0) {
        statusPill = `<circle cx="${pt.x + 20}" cy="${pt.y - 19}" r="10" fill="#d97706" stroke="#fde68a" stroke-width="1.5" />
          <text x="${pt.x + 20}" y="${pt.y - 15}" text-anchor="middle" class="zone-count-txt">${pendingCount}</text>`;
      } else if (resolved) {
        statusPill = `<circle cx="${pt.x + 20}" cy="${pt.y - 19}" r="9.5" fill="#059669" stroke="#a7f3d0" stroke-width="1.5" />
          <text x="${pt.x + 20}" y="${pt.y - 15}" text-anchor="middle" class="zone-count-txt">✓</text>`;
      }

      const unitBadge = deployedHere.length
        ? `<rect x="${pt.x - 34}" y="${pt.y - 44}" width="68" height="17" rx="8" fill="#0c4a6e" stroke="#38bdf8" stroke-width="1.2" />
           <text x="${pt.x}" y="${pt.y - 32}" text-anchor="middle" class="zone-unit-txt">${esc(deployedHere[0].icon)} ${deployedHere[0].cooldown_left}s</text>`
        : "";

      const icon = iconSet[z.id] || "📍";
      html += `
        <g class="zone-node" data-zone="${esc(z.id)}">
          ${pulseRing}
          ${filterRing}
          <circle class="zone-core" cx="${pt.x}" cy="${pt.y}" r="24" fill="${fill}" stroke="${stroke}" stroke-width="${zoneFilter === z.id ? 4 : 2.5}" />
          <text x="${pt.x}" y="${pt.y + 6}" text-anchor="middle" class="zone-icon">${icon}</text>
          ${statusPill}
          ${unitBadge}
          <text x="${pt.x}" y="${pt.y + 42}" text-anchor="middle" class="zone-label">${esc(tr(z.name))}</text>
        </g>`;
    });

    overlayLayer.innerHTML = html;
    overlayLayer.querySelectorAll(".zone-node").forEach((node) => {
      node.addEventListener("click", () => {
        const zid = node.getAttribute("data-zone");
        zoneFilter = zoneFilter === zid ? null : zid;
        if (latestState) renderState(latestState);
      });
    });
  }

  function playTeammatePingSound(pingType) {
    if (pingType === "fake") {
      playTone(620, 0.08, "triangle", 0.14);
      setTimeout(() => playTone(440, 0.1, "triangle", 0.13), 85);
    } else if (pingType === "send") {
      playTone(760, 0.07, "sine", 0.14);
      setTimeout(() => playTone(1040, 0.1, "sine", 0.14), 75);
    } else {
      playTone(940, 0.07, "sine", 0.14);
      setTimeout(() => playTone(1240, 0.09, "sine", 0.13), 75);
    }
    vibrate([70, 35, 70]);
  }

  function processIncomingPings(cards, yourCallsign) {
    let played = false;
    cards.forEach((c) => {
      (c.ping_events || []).forEach((ev) => {
        if (seenPingKeys.has(ev.id)) return;
        seenPingKeys.add(ev.id);
        if (!played && ev.by !== yourCallsign) {
          played = true;
          playTeammatePingSound(ev.type);
        }
      });
    });
  }

  function renderCards(cards, resources, elapsed, shuffleOn, yourCallsign = "") {
    const grid = $("cardsGrid");
    grid.innerHTML = "";

    cards.forEach((c) => {
      const cardEl = document.createElement("article");
      const isNewCard = !seenCardIds.has(c.id);
      seenCardIds.add(c.id);
      const checks = c.pings.check || [];
      const sends = c.pings.send || [];
      const fakes = c.pings.fake || [];
      const hasPings = checks.length + sends.length + fakes.length > 0;
      cardEl.className = [
        "signal-card",
        isNewCard ? "card-enter" : "",
        c.escalated ? "escalated" : "",
        hasPings ? "pinged" : "",
      ]
        .filter(Boolean)
        .join(" ");

      const totalTtl = Math.max(1, c.expires_at - c.spawn_at);
      const rem = Math.max(0, c.expires_at - elapsed);
      const pct = Math.min(100, Math.round((rem / totalTtl) * 100));

      const chainBadge = c.escalated ? `<span class="urg-badge urg-CRITICAL">${esc(t("aid2xBadge"))}</span>` : "";
      const sourceClass = c.glitched_badge
        ? (c.glitch_mode === "real_as_fake" ? "glitch-warn-source" : "glitched-source")
        : "";
      const isVerified = Boolean(c.verified_by);
      const verifyLabel = isVerified ? `${t("verifiedBtn")} (${esc(c.verified_by)})` : t("verifyBtn");

      const assignBtnsHtml = resources
        .map((r) => {
          const busy = r.status !== "ready";
          const rName = tr(r.name);
          const label = busy ? `${r.icon} ${rName} (${r.cooldown_left}s)` : `${r.icon} ${rName}`;
          return `<button type="button" class="assign-btn" data-act="assign" data-res="${esc(r.id)}" ${
            busy ? "disabled" : ""
          }>${esc(label)}</button>`;
        })
        .join("");

      const clueClass = c.glitched_badge
        ? (c.glitch_mode === "real_as_fake" ? "glitch-warn-clue" : "glitched-clue")
        : "";
      const clueHtml = c.clue
        ? `<div class="clue-box ${clueClass}"><span class="clue-lbl">${esc(t("clueLbl"))}</span> ${esc(tr(c.clue))}</div>`
        : "";

      const pingSummaryParts = [];
      if (checks.length) pingSummaryParts.push(`👀 ${checks.join(", ")}`);
      if (sends.length) pingSummaryParts.push(`📍 ${sends.join(", ")}`);
      if (fakes.length) pingSummaryParts.push(`🚩 ${fakes.join(", ")}`);
      const pingStripHtml = pingSummaryParts.length
        ? `<div class="ping-feed-strip">${esc(pingSummaryParts.join("  •  "))}</div>`
        : "";

      cardEl.innerHTML = `
        <div class="card-top">
          <span class="card-zone">📍 ${esc(tr(c.zone_name))}</span>
          <div class="card-top-right">
            ${chainBadge}
            <span class="urg-badge urg-${esc(c.urgency)}">${esc(tr(c.urgency))}</span>
          </div>
        </div>
        <div class="card-claim">${esc(tr(c.claim))}</div>
        ${clueHtml}
        <div class="card-meta">
          <span class="source-chip ${sourceClass}"><span class="src-lbl">${esc(t("sourceLbl"))}</span> ${esc(tr(c.source))}</span>
          <span class="need-chip">${esc(t("needsLbl"))} ${esc(tr(c.needed_label || "Any Aid"))}</span>
        </div>
        <div class="card-meta">
          <span class="time-chip">🕒 ${esc(tr(c.timestamp_label))} • <strong>${rem}s ${esc(t("leftSec"))}</strong></span>
        </div>
        ${pingStripHtml}
        <div class="ttl-track"><div class="ttl-fill" style="width:${pct}%"></div></div>
        <div class="triage-row ${shuffleOn ? "shuffled" : ""}">
          <button type="button" class="btn-verify-main ${isVerified ? "verified-done" : ""}" data-act="verify" ${isVerified ? "disabled" : ""}>${verifyLabel}</button>
          <button type="button" class="btn-fake-main" data-act="fake">${esc(t("fakeBtn"))}</button>
        </div>
        <div class="assign-group">${assignBtnsHtml}</div>
        <div class="ping-row">
          <button type="button" class="ping-act-btn ${checks.includes(yourCallsign) ? "active-check" : ""}" data-ping="check">
            ${esc(t("pingCheckBtn"))}${checks.length ? ` (${checks.length})` : ""}
          </button>
          <button type="button" class="ping-act-btn ${sends.includes(yourCallsign) ? "active-send" : ""}" data-ping="send">
            ${esc(t("pingSendBtn"))}${sends.length ? ` (${sends.length})` : ""}
          </button>
          <button type="button" class="ping-act-btn ${fakes.includes(yourCallsign) ? "active-fake" : ""}" data-ping="fake">
            ${esc(t("pingFakeBtn"))}${fakes.length ? ` (${fakes.length})` : ""}
          </button>
        </div>
      `;

      cardEl.querySelectorAll("[data-ping]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const ptype = btn.getAttribute("data-ping");
          playTone(ptype === "fake" ? 560 : 820, 0.06, "sine", 0.11);
          vibrate([85]);
          sendAction("ping_card", { card_id: c.id, ping_type: ptype });
        });
      });

      cardEl.querySelector('[data-act="verify"]').addEventListener("click", () => {
        playTone(640, 0.08, "sine", 0.12);
        vibrate([110]);
        sendAction("verify_card", { card_id: c.id });
      });

      cardEl.querySelector('[data-act="fake"]').addEventListener("click", () => {
        playTone(480, 0.09, "triangle", 0.12);
        vibrate([135]);
        sendAction("flag_fake", { card_id: c.id });
      });

      cardEl.querySelectorAll('[data-act="assign"]').forEach((btn) => {
        btn.addEventListener("click", () => {
          playTone(800, 0.11, "sine", 0.14);
          vibrate([180]);
          sendAction("assign_resource", { card_id: c.id, resource_id: btn.getAttribute("data-res") });
        });
      });

      grid.appendChild(cardEl);
    });
  }

  // Language Switcher (EN / বাংলা / हिन्दी)
  function refreshLanguageUi() {
    applyStatic();
    syncDifficultyWinRules();
    syncMuteLabel();
    updateAudioHint();
    loadModes();
    if (latestState) renderState(latestState);
  }

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      setLang(btn.dataset.lang || "en");
      refreshLanguageUi();
      playTone(700, 0.05, "sine", 0.09);
    });
  });

  // Boot Router
  applyStatic();
  syncDifficultyWinRules();
  syncMuteLabel();
  loadModes();
  const match = window.location.pathname.match(/^\/room\/([A-Za-z0-9]+)/);
  if (match) {
    connectToRoom(match[1].toUpperCase());
  } else {
    showScreen("home");
  }
})();

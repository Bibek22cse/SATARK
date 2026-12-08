# SATARK — 60-Second Crisis & Rumour Triage Game

> **Real-time, zero-login multiplayer web game** where 2–4 players (or a solo player with an AI Bot teammate) race a 60-second clock to separate verified emergencies from viral rumours, coordinate scarce rescue units, and survive live chaos twists.

---

## Highlights

- **Zero-Login Instant Join:** Join in 2 seconds via a single invite link or built-in offline Camera QR Scanner (`jsQR`).
- **100-Second Ephemeral Loop:** `60s` live triage → `30s` Impact Reveal → `10s` automatic RAM self-destruct. Zero database, zero accounts, zero saved history.
- **2 Difficulty Modes:**
  - **Cadet:** 10 waves with gray/mixed sources, hidden duplicates, `t=33s` Double-Wave + `2× Critical Surge`, and `8s` unit cooldowns (`Win: Stability ≥ 60% & Score ≥ 70`).
  - **Detective (Hardcore):** 12 randomized waves, dynamic numeric threshold clues, Stealth Duplicates, `30s` Mid-Round **Dynamic Truth-Flip**, stricter penalties (`−8 / −20 / −18`), and higher target (`Win: Stability ≥ 70% & Score ≥ 90`).
- **5 Scenarios:** *Flash Flood*, *Campus Fire*, *Hospital Blackout*, *Highway Quake*, plus a **10-Second Custom Drill Builder** (with 3 one-click presets).
- **Multiplayer & AI Co-Op:**
  - **Double-Bluff Screen Glitches:** Misleading green `Command Relay` (`+25`) & amber `Signal Interference` (`+30`) alerts that require team cross-checking.
  - **2× Surprise Chaos Storms:** `SIGNAL_BLACKOUT`, `RESOURCE_BREAKDOWN`, `DUAL_TAP_BOSS`, and `PANIC_SHUFFLE`.
  - **Chain-Reaction Escalation & First-Come Locks:** Ignored upstream alerts escalate linked zones to `2× CRITICAL`; first click locks scarce rescue units.
  - **Squad Roles & Streak:** `🔭 Scout` (`+3` verify), `🚑 Dispatcher` (`6s` cooldown), `🕵️ Analyst` (`+5` fake), plus `+5🔥` bonus on 3+ streaks.
  - **🤖 AI Bot Teammate:** Autonomous teammate with realistic ~20% human fallibility for solo play.
- **Map, Audio & Multilingual UI:**
  - Interactive **`540×315` GIS SVG Zone Map** with click-to-filter zones & **Handled Alerts** log.
  - Live **`EN / বাংলা / हिन्दी`** language switcher (`static/i18n.js`).
  - Synthesized **Web Audio API** sound effects (ticks, team pings, `30s Truth-Flip` alert, `Panic >70%` war siren, Victory Fanfare, Loss Buzzer).
  - **Reveal Debrief:** Round MVP badges, *Why Real / Why Fake / Why Dup* learning tips, and 1-click Copy Result.
  - **Mobile PWA (`manifest.json`)** + 1-click Windows launcher (`launch_satark.bat`).

---

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn, Native WebSockets, Pydantic, `qrcode`
- **Frontend:** Vanilla HTML5, CSS3, ES6 JavaScript, PWA (`manifest.json`), SVG, Web Audio API
- **Client QR Decoding:** `jsQR` (`static/jsqr.js`, Apache-2.0)

---

## Run Locally

```bash
cd satark-app
pip install -r requirements.txt
python server.py
```

*(On Windows with multiple Python versions, run `py -3.14 server.py` or double-click `launch_satark.bat`.)*

Open **http://localhost:8000** in your browser. Use **🤖 Add AI Bot Teammate** or **➕ Open 2nd Player Tab** to play solo, or scan the Lobby QR code from a phone on the same Wi-Fi/hotspot.

---

## Project Structure

```text
satark-app/
├── server.py           # FastAPI server, WebSocket sync, game loop, scoring & RAM cleanup
├── trinetra.py         # Procedural rumour mixer, numeric clues, Truth-Flip & Double-Bluff
├── scenarios.json      # Built-in scenarios, zones, routes & claim pools
├── launch_satark.bat   # 1-click Windows launcher
├── requirements.txt    # Python dependencies
└── static/
    ├── index.html      # Single-page app screens
    ├── styles.css      # Dark tactical UI & animations
    ├── app.js          # WebSocket client, GIS SVG map, Web Audio & QR modals
    ├── i18n.js         # Live EN / বাংলা / हिन्दी translations
    ├── jsqr.js         # Offline camera QR decoder
    ├── manifest.json   # PWA standalone app config
    └── logo.png        # Project emblem
```

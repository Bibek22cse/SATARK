"""SATARK — FastAPI + WebSocket Ephemeral 60-Second Chaos Engine Server."""

from __future__ import annotations

import asyncio
import io
import os
import random
import secrets
import socket
import time
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from trinetra import (
    apply_truth_flip,
    build_custom_scenario,
    generate_round_deck,
    inject_compromised_signal,
    load_scenarios,
    pick_surprise_chaos_queue,
    sanitize_card_for_player,
)

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="SATARK — 60-Second Chaos Engine")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

SCENARIOS = load_scenarios()
# Pure in-memory ephemeral room store — zero database, automatic self-destruct.
ROOMS: dict[str, dict[str, Any]] = {}


class CreateRoomRequest(BaseModel):
    mode: str = "flood"
    difficulty: str = "cadet"
    custom_title: str = ""
    custom_zones: list[str] = []
    custom_resources: list[str] = []


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    try:
        candidates = [
            info[4][0]
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
            if not info[4][0].startswith("127.")
        ]
        for prefix in ("192.168.", "10.", "172."):
            match = next((ip for ip in candidates if ip.startswith(prefix)), None)
            if match:
                return match
        if candidates:
            return candidates[0]
    except Exception:
        pass
    return "127.0.0.1"


def make_room_id() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        rid = "".join(secrets.choice(alphabet) for _ in range(6))
        if rid not in ROOMS:
            return rid


def add_feed(room: dict[str, Any], text: str, tone: str = "info") -> None:
    room["feed"].insert(0, {"id": secrets.token_hex(3), "text": text, "tone": tone, "t": room["elapsed"]})
    room["feed"] = room["feed"][:10]


def clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def init_player_stats() -> dict[str, int]:
    return {"saves": 0, "fakes_caught": 0, "glitches_caught": 0, "mistakes": 0, "points": 0, "streak": 0}


def award_correct_action(
    room: dict[str, Any],
    player_id: str,
    base_pts: int,
    role_bonus: int = 0,
) -> tuple[int, int]:
    """Track accuracy streak (+5 at 3+ streak) and role bonus points."""
    stats = room["players"][player_id]["stats"]
    stats["streak"] = stats.get("streak", 0) + 1
    streak_bonus = 5 if stats["streak"] >= 3 else 0
    total = base_pts + role_bonus + streak_bonus
    room["score"] += total
    stats["points"] += total
    return total, streak_bonus


def init_resources(scenario: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "icon": r["icon"],
            "type": r.get("type", "any"),
            "type_label": r.get("type_label", r["name"]),
            "status": "ready",  # "ready" | "deployed" | "broken"
            "claimed_by": None,
            "target_zone": None,
            "free_at": 0,
        }
        for r in scenario["resources"]
    ]


def compute_verdict(room: dict[str, Any]) -> dict[str, Any]:
    stability = clamp(100 - room["panic"], 0, 100)
    score = room["score"]
    is_det = room.get("difficulty") == "detective"
    min_stab, min_score = (70, 90) if is_det else (60, 70)
    won = stability >= min_stab and score >= min_score and room["panic"] < 100
    genuine_total = sum(1 for c in room["deck"] if c["kind"] == "genuine")
    genuine_saved = sum(1 for c in room["deck"] if c["kind"] == "genuine" and c["status"] == "resolved")
    rumours_total = sum(1 for c in room["deck"] if c["kind"] in ("rumour", "duplicate"))
    rumours_caught = sum(1 for c in room["deck"] if c["kind"] in ("rumour", "duplicate") and c["status"] == "flagged")

    leaderboard = []
    for pid, p in room["players"].items():
        st = p["stats"]
        badge = "🛡️ Sentinel"
        if st["glitches_caught"] > 0:
            badge = "🦅 Eagle Eye"
        elif st["saves"] >= 2 and st["saves"] >= st["fakes_caught"]:
            badge = "🚑 Lifesaver"
        elif st["fakes_caught"] >= 1:
            badge = "🕵️ Mythbuster"
        leaderboard.append({"id": pid, "callsign": p["callsign"], "badge": badge, **st})
    leaderboard.sort(key=lambda x: x["points"], reverse=True)

    return {
        "won": won,
        "title": "MISSION STABILIZED" if won else "CHAOS OVERLOAD",
        "score": score,
        "stability": stability,
        "panic": room["panic"],
        "genuine_saved": genuine_saved,
        "genuine_total": genuine_total,
        "rumours_caught": rumours_caught,
        "rumours_total": rumours_total,
        "resources_wasted": room["resources_wasted"],
        "min_stability": min_stab,
        "min_score": min_score,
        "leaderboard": leaderboard,
    }


def build_state_for_player(room: dict[str, Any], player_id: str) -> dict[str, Any]:
    phase = room["phase"]
    reveal_truth = phase in ("reveal", "destruct")
    visible_cards = [
        sanitize_card_for_player(c, player_id, reveal_truth)
        for c in room["deck"]
        if reveal_truth or c["spawn_at"] <= room["elapsed"]
    ]
    visible_cards.sort(key=lambda c: (c["status"] != "pending", -c["spawn_at"]))

    chaos = next((s for s in room["chaos_queue"] if s["active"]), None)
    chaos_view = None
    if chaos:
        chaos_view = {
            "type": chaos["type"],
            "ends_in": max(0, chaos["ends_at"] - room["elapsed"]),
            "boss_responders": list(chaos["boss_responders"]),
            "boss_resolved": chaos["boss_resolved"],
            "broken_resource_id": chaos["broken_resource_id"],
        }

    return {
        "type": "state",
        "room_id": room["id"],
        "difficulty": room.get("difficulty", "cadet"),
        "phase": phase,
        "you": player_id,
        "host_id": room["host_id"],
        "elapsed": room["elapsed"],
        "time_left": room["time_left"],
        "destruct_left": room["destruct_left"],
        "score": room["score"],
        "panic": room["panic"],
        "stability": clamp(100 - room["panic"], 0, 100),
        "scenario": {
            "id": room["scenario"]["id"],
            "name": room["scenario"]["name"],
            "tagline": room["scenario"]["tagline"],
            "accent": room["scenario"]["accent"],
            "zones": room["scenario"]["zones"],
            "routes": room["scenario"]["routes"],
        },
        "your_role": room["players"][player_id].get("role", "scout"),
        "your_streak": room["players"][player_id]["stats"].get("streak", 0),
        "players": [
            {
                "id": pid,
                "callsign": p["callsign"],
                "connected": p["ws"] is not None or p.get("is_bot", False),
                "role": p.get("role", "scout"),
                "is_bot": p.get("is_bot", False),
                "streak": p["stats"].get("streak", 0),
            }
            for pid, p in room["players"].items()
        ],
        "resources": [
            {
                **res,
                "cooldown_left": max(0, res["free_at"] - room["elapsed"]) if res["status"] != "ready" else 0,
            }
            for res in room["resources"]
        ],
        "cards": visible_cards,
        "chaos": chaos_view,
        "feed": room["feed"],
        "verdict": room["verdict"],
    }


async def broadcast_room(room: dict[str, Any]) -> None:
    for pid, p in list(room["players"].items()):
        ws = p.get("ws")
        if ws is None:
            continue
        try:
            await ws.send_json(build_state_for_player(room, pid))
        except Exception:
            p["ws"] = None


async def send_toast(room: dict[str, Any], player_id: str | None, text: str, tone: str = "warn") -> None:
    targets = [room["players"][player_id]] if player_id and player_id in room["players"] else list(room["players"].values())
    for p in targets:
        ws = p.get("ws")
        if ws is not None:
            try:
                await ws.send_json({"type": "toast", "text": text, "tone": tone})
            except Exception:
                pass


def finalize_round(room: dict[str, Any]) -> None:
    """Populate 1-line rationale + learning coach tip per card and move room into 30s reveal phase."""
    for c in room["deck"]:
        evidence = c.get("clue") or f"{c['source']} • {c['timestamp_label']}"
        if c["kind"] == "genuine":
            c["coach_tip"] = f"Why Real: Confirmed by {evidence}"
        elif c["kind"] == "rumour":
            c["coach_tip"] = f"Why Fake: Contradicted by {evidence}"
        else:
            c["coach_tip"] = f"Why Dup: Repeat of earlier {c['zone_name']} alert"
        if c["outcome_note"]:
            continue
        if c["kind"] == "genuine":
            if c["status"] == "resolved":
                c["outcome_note"] = f"Genuine incident at {c['zone_name']} stabilized in time."
            elif c["status"] == "flagged":
                c["outcome_note"] = f"Mistake: {c['zone_name']} was a genuine emergency!"
            else:
                c["outcome_note"] = f"Missed genuine emergency at {c['zone_name']}."
        elif c["kind"] == "rumour":
            if c["status"] == "flagged":
                c["outcome_note"] = f"Caught viral rumour ({evidence})."
            elif c["assigned_resources"]:
                c["outcome_note"] = f"Rumour trap! Wasted aid on {evidence}."
            else:
                c["outcome_note"] = f"Ignored unverified rumour ({evidence})."
        else:
            if c["status"] == "flagged":
                c["outcome_note"] = f"Correctly flagged duplicate report for {c['zone_name']}."
            elif c["assigned_resources"]:
                c["outcome_note"] = f"Wasted extra aid on duplicate for {c['zone_name']}."
            else:
                c["outcome_note"] = f"Duplicate report for {c['zone_name']}."

    room["verdict"] = compute_verdict(room)
    room["phase"] = "reveal"
    room["time_left"] = 30
    add_feed(room, f"Round ended: {room['verdict']['title']} (Score {room['score']})", "info")


async def wipe_room(room_id: str) -> None:
    room = ROOMS.pop(room_id, None)
    if not room:
        return
    task = room.get("loop_task")
    if task and not task.done() and task is not asyncio.current_task():
        task.cancel()
    for p in list(room["players"].values()):
        ws = p.get("ws")
        if ws is not None:
            try:
                await ws.send_json({"type": "room_wiped", "room_id": room_id})
                await ws.close()
            except Exception:
                pass


async def run_room_loop(room_id: str) -> None:
    """Drift-free monotonic 1-second tick loop driving 60s chaos -> 30s reveal -> 10s self-destruct."""
    try:
        next_tick = time.monotonic() + 1.0
        while room_id in ROOMS:
            await asyncio.sleep(max(0.05, next_tick - time.monotonic()))
            next_tick += 1.0
            room = ROOMS.get(room_id)
            if not room:
                break

            if room["phase"] == "active":
                room["elapsed"] += 1
                room["time_left"] = max(0, 60 - room["elapsed"])
                t = room["elapsed"]

                # 1. Free deployed / broken resources whose cooldown ended
                for res in room["resources"]:
                    if res["status"] != "ready" and t >= res["free_at"]:
                        was_broken = res["status"] == "broken"
                        res["status"] = "ready"
                        res["claimed_by"] = None
                        res["target_zone"] = None
                        res["free_at"] = 0
                        if was_broken:
                            add_feed(room, f"{res['icon']} {res['name']} repaired and ready!", "good")

                # 1B. Mid-round Dynamic Truth-Flip (30s) in Hardcore Detective mode
                if t >= 30 and room.get("difficulty") == "detective" and not room.get("flipped_done"):
                    room["flipped_done"] = True
                    fz_name = apply_truth_flip(room)
                    if fz_name:
                        add_feed(room, f"🔀 TRUTH FLIP (30s): {fz_name} shifted! Re-check every clue!", "warn")
                        await send_toast(room, None, f"🔀 TRUTH FLIP (30s): {fz_name} flipped! Re-check clues!", "warn")

                # 1C. Autonomous AI Bot Teammate turn (every 4s)
                if t % 4 == 0:
                    bots = [(pid, p) for pid, p in room["players"].items() if p.get("is_bot")]
                    pending = [c for c in room["deck"] if c["status"] == "pending" and c["spawn_at"] <= t]
                    if bots and pending:
                        bot_id, bot = random.choice(bots)
                        bc = random.choice(pending)
                        bname = bot["callsign"]
                        if bc.get("compromised_for_player") == bot_id:
                            # Bot is fooled by its own glitched screen!
                            mislead_ping = "send" if bc.get("glitch_mode") != "real_as_fake" else "fake"
                            ptype = mislead_ping if random.random() < 0.65 else "check"
                            lbl = {"check": "👀 Check", "send": "📍 Send Here", "fake": "🚩 Looks Fake"}[ptype]
                            if bname not in bc["pings"][ptype]:
                                bc["pings"][ptype].append(bname)
                                add_feed(room, f"{bname} pinged {lbl} → {bc['zone_name']}", "info")
                        elif bc["kind"] == "genuine":
                            ready_res = next(
                                (
                                    r for r in room["resources"]
                                    if r["status"] == "ready"
                                    and (bc.get("needed_type", "any") == "any" or r.get("type") == bc.get("needed_type"))
                                ),
                                None,
                            )
                            roll = random.random()
                            if roll < 0.15:
                                ptype = random.choice(["check", "fake"])
                                lbl = "👀 Check" if ptype == "check" else "🚩 Looks Fake"
                                if bname not in bc["pings"][ptype]:
                                    bc["pings"][ptype].append(bname)
                                    add_feed(room, f"{bname} pinged {lbl} → {bc['zone_name']}", "info")
                            elif ready_res and roll < 0.72:
                                cd = 6 if bot.get("role") == "dispatcher" else 8
                                ready_res["status"] = "deployed"
                                ready_res["claimed_by"] = bname
                                ready_res["target_zone"] = bc["zone_name"]
                                ready_res["free_at"] = t + cd
                                bc["assigned_resources"].append({"id": ready_res["id"], "name": ready_res["name"], "by": bname})
                                if len(bc["assigned_resources"]) >= bc["required_resources"]:
                                    bc["status"] = "resolved"
                                    base = 35 if (bc["escalated"] or bc["required_resources"] >= 2) else 20
                                    pts, _ = award_correct_action(room, bot_id, base)
                                    bot["stats"]["saves"] += 1
                                    room["panic"] = clamp(room["panic"] - 12, 0, 100)
                                    bc["outcome_note"] = f"{bname} stabilized {bc['zone_name']} (+{pts} pts)."
                                    add_feed(room, f"🚑 {ready_res['name']} locked by {bname} → {bc['zone_name']} (+{pts})", "good")
                                else:
                                    add_feed(room, f"🚑 {bname} sent {ready_res['name']} to {bc['zone_name']} (1/2 needed!)", "info")
                            elif bname not in bc["pings"]["send"]:
                                bc["pings"]["send"].append(bname)
                                add_feed(room, f"{bname} pinged 📍 Send Here → {bc['zone_name']}", "info")
                        else:
                            roll = random.random()
                            if roll < 0.20 and not bc["verified_by"]:
                                # Bot occasionally falls for a convincing rumour/duplicate
                                bc["verified_by"] = bname
                                pen = 8 if room.get("difficulty") == "detective" else 5
                                room["score"] -= pen
                                bot["stats"]["points"] -= pen
                                bot["stats"]["mistakes"] += 1
                                bot["stats"]["streak"] = 0
                                room["panic"] = clamp(room["panic"] + pen, 0, 100)
                                add_feed(room, f"⚠️ {bname} verified an unconfirmed/fake report (−{pen})", "bad")
                            elif roll < 0.65:
                                bc["status"] = "flagged"
                                bc["flagged_by"] = bname
                                r_bonus = 5 if bot.get("role") == "analyst" else 0
                                pts, _ = award_correct_action(room, bot_id, 15, r_bonus)
                                bot["stats"]["fakes_caught"] += 1
                                room["panic"] = clamp(room["panic"] - 8, 0, 100)
                                bc["outcome_note"] = f"{bname} caught {bc['kind']} (+{pts} pts)."
                                add_feed(room, f"🛡️ {bname} caught {bc['kind']} at {bc['zone_name']} (+{pts})", "good")
                            elif bname not in bc["pings"]["fake"]:
                                bc["pings"]["fake"].append(bname)
                                add_feed(room, f"{bname} pinged 🚩 Looks Fake → {bc['zone_name']}", "info")

                # 2. Check expiring cards & Chain-Reaction escalation
                for card in room["deck"]:
                    if card["status"] == "pending" and card["spawn_at"] < t and t >= card["expires_at"]:
                        card["status"] = "expired"
                        if card["kind"] == "genuine":
                            is_det = room.get("difficulty") == "detective"
                            pen_pts = 18 if is_det else 15
                            pen_panic = 18 if is_det else 15
                            room["score"] -= pen_pts
                            room["panic"] = clamp(room["panic"] + pen_panic, 0, 100)
                            card["outcome_note"] = f"Expired unhandled at {card['zone_name']} (−{pen_pts} pts)."
                            add_feed(room, f"⏰ Missed {card['zone_name']}! Panic +{pen_panic}%", "bad")

                            # Chain-Reaction: escalate downstream card (needs 2 resources!)
                            if card.get("chain_role") == "upstream":
                                chain_cfg = room["scenario"]["chain_pair"]
                                for ds in room["deck"]:
                                    if ds.get("chain_role") == "downstream" and ds["status"] == "pending":
                                        ds["escalated"] = True
                                        ds["required_resources"] = 2
                                        ds["needed_type"] = "any"
                                        ds["needed_label"] = "⚡ Any 2 Resources"
                                        ds["urgency"] = "CRITICAL"
                                        ds["claim"] = chain_cfg["escalated_claim"]
                                        if ds.get("clue"):
                                            ds["clue"] = "2× CRITICAL: Upstream relay failed — cascade!"
                                        ds["expires_at"] = max(ds["expires_at"], t + 16)
                                        add_feed(
                                            room,
                                            f"⛓️ CHAIN REACTION! {ds['zone_name']} now needs 2 resources!",
                                            "bad",
                                        )
                        else:
                            card["outcome_note"] = "Rumour/duplicate expired harmlessly."

                # 3. Dual Surprise Chaos Queue lifecycle
                for chaos in room["chaos_queue"]:
                    if not chaos["triggered"] and t >= chaos["trigger_at"]:
                        chaos["triggered"] = True
                        chaos["active"] = True
                        ctype = chaos["type"]

                        if ctype == "SIGNAL_BLACKOUT":
                            add_feed(room, "⚡ SURPRISE CHAOS: 5s Signal Blackout! Cards blurred!", "bad")
                            await send_toast(room, None, "🌑 SURPRISE CHAOS: 5s Signal Blackout!", "bad")
                        elif ctype == "RESOURCE_BREAKDOWN":
                            ready = [r for r in room["resources"] if r["status"] == "ready"]
                            target = ready[0] if ready else room["resources"][0]
                            target["status"] = "broken"
                            target["free_at"] = t + chaos["duration"]
                            chaos["broken_resource_id"] = target["id"]
                            add_feed(room, f"⚡ SURPRISE CHAOS: {target['name']} broke down for {chaos['duration']}s!", "bad")
                            await send_toast(room, None, f"🔧 SURPRISE CHAOS: {target['name']} broke down!", "bad")
                        elif ctype == "DUAL_TAP_BOSS":
                            add_feed(room, "🚨 SURPRISE CHAOS: Dual-Tap Boss Alert! Respond together!", "bad")
                            await send_toast(room, None, "🚨 SURPRISE CHAOS: Tap RESPOND Together!", "bad")
                        elif ctype == "PANIC_SHUFFLE":
                            add_feed(room, "🔀 SURPRISE CHAOS: 6s Panic Shuffle! Watch button positions!", "bad")
                            await send_toast(room, None, "🔀 SURPRISE CHAOS: Verify & Fake Swapped!", "bad")

                    elif chaos["active"] and t >= chaos["ends_at"]:
                        chaos["active"] = False
                        if chaos["type"] == "DUAL_TAP_BOSS" and not chaos["boss_resolved"]:
                            room["score"] -= 20
                            room["panic"] = clamp(room["panic"] + 18, 0, 100)
                            add_feed(room, "💥 Missed Boss Alert! (−20 pts, Panic +18%)", "bad")

                # 4. Check end of 60s window or 100% Panic Overload
                if room["panic"] >= 100 or t >= 60:
                    finalize_round(room)

            elif room["phase"] == "reveal":
                room["time_left"] -= 1
                if room["time_left"] <= 0:
                    room["phase"] = "destruct"
                    room["destruct_left"] = 10

            elif room["phase"] == "destruct":
                room["destruct_left"] -= 1
                if room["destruct_left"] <= 0:
                    await broadcast_room(room)
                    await wipe_room(room_id)
                    break

            await broadcast_room(room)
    except asyncio.CancelledError:
        pass


@app.on_event("startup")
async def start_orphan_sweeper() -> None:
    async def sweeper() -> None:
        while True:
            await asyncio.sleep(60)
            now = time.time()
            stale = [
                rid
                for rid, r in list(ROOMS.items())
                if r["phase"] == "lobby" and (now - r["created_at"]) > 600
            ]
            for rid in stale:
                await wipe_room(rid)

    asyncio.create_task(sweeper())


@app.get("/")
async def serve_home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/room/{room_id}")
async def serve_room_page(room_id: str) -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/scenarios")
async def api_scenarios() -> JSONResponse:
    return JSONResponse(
        {
            "modes": [
                {
                    "id": m["id"],
                    "name": m["name"],
                    "tagline": m["tagline"],
                    "accent": m["accent"],
                    "resources": m["resources"],
                }
                for m in SCENARIOS.values()
            ]
        }
    )


@app.post("/api/rooms")
async def api_create_room(req: CreateRoomRequest, request: Request) -> JSONResponse:
    if req.mode == "custom":
        scenario = build_custom_scenario(req.custom_title, req.custom_zones, req.custom_resources)
    elif req.mode in SCENARIOS:
        scenario = SCENARIOS[req.mode]
    else:
        raise HTTPException(status_code=400, detail="Invalid scenario mode")

    diff = "detective" if req.difficulty == "detective" else "cadet"
    room_id = make_room_id()
    ROOMS[room_id] = {
        "id": room_id,
        "created_at": time.time(),
        "phase": "lobby",
        "difficulty": diff,
        "host_id": None,
        "scenario": scenario,
        "players": {},
        "next_unit_num": 1,
        "resources": init_resources(scenario),
        "deck": [],
        "chaos_queue": [],
        "elapsed": 0,
        "time_left": 60,
        "destruct_left": 10,
        "score": 0,
        "panic": 20,
        "resources_wasted": 0,
        "feed": [{"id": "init", "text": f"Room {room_id} ready ({scenario['name']} • {diff.title()})", "tone": "info", "t": 0}],
        "verdict": None,
        "loop_task": None,
    }

    host_header = request.headers.get("host", "127.0.0.1:8000")
    if host_header.startswith("127.0.0.1") or host_header.startswith("localhost"):
        lan_ip = get_lan_ip()
        port = host_header.split(":")[1] if ":" in host_header else "8000"
        lan_url = f"http://{lan_ip}:{port}/room/{room_id}"
    else:
        lan_url = f"{request.url.scheme}://{host_header}/room/{room_id}"

    return JSONResponse({"room_id": room_id, "join_path": f"/room/{room_id}", "lan_url": lan_url})


@app.get("/api/qr/{room_id}")
async def api_qr_svg(room_id: str, request: Request) -> Response:
    if room_id not in ROOMS:
        raise HTTPException(status_code=404, detail="Room expired or wiped")

    host_header = request.headers.get("host", "127.0.0.1:8000")
    if host_header.startswith("127.0.0.1") or host_header.startswith("localhost"):
        lan_ip = get_lan_ip()
        port = host_header.split(":")[1] if ":" in host_header else "8000"
        target_url = f"http://{lan_ip}:{port}/room/{room_id}"
    else:
        target_url = f"{request.url.scheme}://{host_header}/room/{room_id}"

    qr = qrcode.QRCode(box_size=10, border=4, image_factory=qrcode.image.svg.SvgPathImage)
    qr.add_data(target_url)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image().save(buf)
    svg_text = buf.getvalue().decode("utf-8")
    idx = svg_text.find(">", svg_text.find("<svg"))
    if idx != -1:
        svg_text = svg_text[: idx + 1] + '<rect width="100%" height="100%" fill="#ffffff"/>' + svg_text[idx + 1 :]
    return Response(content=svg_text.encode("utf-8"), media_type="image/svg+xml")


@app.websocket("/ws/{room_id}/{player_id}")
async def ws_room(websocket: WebSocket, room_id: str, player_id: str) -> None:
    room = ROOMS.get(room_id)
    if not room:
        await websocket.accept()
        await websocket.send_json({"type": "room_wiped", "room_id": room_id})
        await websocket.close()
        return

    await websocket.accept()

    if player_id not in room["players"]:
        if room["phase"] != "lobby":
            await websocket.send_json({"type": "toast", "text": "Round already in progress.", "tone": "bad"})
            await websocket.close()
            return
        if len(room["players"]) >= 4:
            await websocket.send_json({"type": "toast", "text": "Room full (max 4 units).", "tone": "bad"})
            await websocket.close()
            return
        unit_num = room["next_unit_num"]
        room["next_unit_num"] += 1
        callsign = f"Unit-{unit_num}"
        room["players"][player_id] = {
            "callsign": callsign,
            "ws": websocket,
            "role": "scout",
            "is_bot": False,
            "stats": init_player_stats(),
        }
        if room["host_id"] is None:
            room["host_id"] = player_id
        add_feed(room, f"{callsign} joined the room", "good")
    else:
        was_offline = room["players"][player_id].get("ws") is None
        room["players"][player_id]["ws"] = websocket
        if was_offline:
            add_feed(room, f"📶 {room['players'][player_id]['callsign']} reconnected!", "good")

    await broadcast_room(room)

    try:
        while True:
            msg = await websocket.receive_json()
            action = msg.get("action")
            callsign = room["players"][player_id]["callsign"]

            if action == "start_game" and room["phase"] == "lobby":
                for p in room["players"].values():
                    p["stats"] = init_player_stats()
                room["phase"] = "active"
                room["elapsed"] = 0
                room["time_left"] = 60
                room["score"] = 0
                room["panic"] = 20
                room["resources_wasted"] = 0
                diff = room.get("difficulty", "cadet")
                room["flipped_done"] = False
                room["resources"] = init_resources(room["scenario"])
                room["deck"] = generate_round_deck(room["scenario"], diff)
                room["chaos_queue"] = pick_surprise_chaos_queue()
                victim = inject_compromised_signal(room["deck"], list(room["players"].keys()), diff)
                if victim:
                    msg_txt = (
                        "📡 Warning: Double-Bluff glitches active across team screens!"
                        if diff == "detective"
                        else "📡 Warning: 1 unit's screen may show glitched verification!"
                    )
                    add_feed(room, msg_txt, "warn")
                add_feed(room, f"🚨 60s Chaos Started by {callsign}!", "info")
                room["loop_task"] = asyncio.create_task(run_room_loop(room_id))
                await broadcast_room(room)

            elif action == "set_role" and room["phase"] == "lobby":
                role = msg.get("role")
                if role in ("scout", "dispatcher", "analyst"):
                    room["players"][player_id]["role"] = role
                    await broadcast_room(room)

            elif action == "add_bot" and room["phase"] == "lobby":
                if len(room["players"]) >= 4:
                    await send_toast(room, player_id, "Room full (max 4 units).", "warn")
                else:
                    bot_num = sum(1 for p in room["players"].values() if p.get("is_bot")) + 1
                    bot_id = f"bot-{secrets.token_hex(2)}"
                    bot_callsign = f"Bot-{bot_num}"
                    bot_role = random.choice(["scout", "dispatcher", "analyst"])
                    room["players"][bot_id] = {
                        "callsign": bot_callsign,
                        "ws": None,
                        "role": bot_role,
                        "is_bot": True,
                        "stats": init_player_stats(),
                    }
                    add_feed(room, f"🤖 {bot_callsign} joined as {bot_role.title()}!", "good")
                    await broadcast_room(room)

            elif action == "ping_card" and room["phase"] == "active":
                card_id = msg.get("card_id")
                ping_type = msg.get("ping_type") or "check"
                if ping_type not in ("check", "send", "fake"):
                    continue
                ping_labels = {"check": "👀 Check", "send": "📍 Send Here", "fake": "🚩 Looks Fake"}
                for c in room["deck"]:
                    if c["id"] == card_id and c["status"] == "pending":
                        lst = c["pings"][ping_type]
                        if callsign in lst:
                            lst.remove(callsign)
                        else:
                            lst.append(callsign)
                            c.setdefault("ping_events", []).append(
                                {"id": secrets.token_hex(3), "by": callsign, "type": ping_type}
                            )
                            c["ping_events"] = c["ping_events"][-6:]
                            add_feed(room, f"{callsign} pinged {ping_labels[ping_type]} → {c['zone_name']}", "info")
                        await broadcast_room(room)
                        break

            elif action == "verify_card" and room["phase"] == "active":
                card_id = msg.get("card_id")
                for c in room["deck"]:
                    if c["id"] == card_id and c["status"] == "pending":
                        if c["verified_by"]:
                            await send_toast(room, player_id, f"Already verified by {c['verified_by']}", "info")
                            break
                        c["verified_by"] = callsign
                        if c["kind"] == "genuine":
                            r_bonus = 3 if room["players"][player_id].get("role") == "scout" else 0
                            pts, s_bonus = award_correct_action(room, player_id, 5, r_bonus)
                            tag = " 🔥" if s_bonus else ""
                            add_feed(room, f"✅ {callsign} verified {c['zone_name']} (+{pts}){tag}", "good")
                        else:
                            pen = 8 if room.get("difficulty") == "detective" else 5
                            room["score"] -= pen
                            room["players"][player_id]["stats"]["points"] -= pen
                            room["players"][player_id]["stats"]["mistakes"] += 1
                            room["players"][player_id]["stats"]["streak"] = 0
                            room["panic"] = clamp(room["panic"] + pen, 0, 100)
                            add_feed(room, f"⚠️ {callsign} verified an unconfirmed/fake report (−{pen})", "bad")
                        if room["panic"] >= 100:
                            finalize_round(room)
                        await broadcast_room(room)
                        break

            elif action == "flag_fake" and room["phase"] == "active":
                card_id = msg.get("card_id")
                for c in room["deck"]:
                    if c["id"] == card_id and c["status"] == "pending":
                        c["status"] = "flagged"
                        c["flagged_by"] = callsign
                        if c["kind"] in ("rumour", "duplicate"):
                            is_glitch = c.get("compromised_for_player") is not None
                            base_pts = 25 if is_glitch else 15
                            r_bonus = 5 if room["players"][player_id].get("role") == "analyst" else 0
                            pts, s_bonus = award_correct_action(room, player_id, base_pts, r_bonus)
                            room["players"][player_id]["stats"]["fakes_caught"] += 1
                            if is_glitch:
                                room["players"][player_id]["stats"]["glitches_caught"] += 1
                            room["panic"] = clamp(room["panic"] - (12 if is_glitch else 8), 0, 100)
                            kind_txt = "glitched rumour" if is_glitch else ("duplicate" if c["kind"] == "duplicate" else "rumour")
                            c["outcome_note"] = f"{callsign} caught {kind_txt} (+{pts} pts)."
                            add_feed(room, f"🛡️ {callsign} caught {kind_txt} at {c['zone_name']} (+{pts})", "good")
                            if is_glitch:
                                await send_toast(room, None, f"🕵️ {callsign} exposed Compromised Signal (+{pts})!", "info")
                        else:
                            is_det = room.get("difficulty") == "detective"
                            pen_pts = 20 if is_det else 15
                            pen_panic = 18 if is_det else 15
                            room["score"] -= pen_pts
                            room["players"][player_id]["stats"]["points"] -= pen_pts
                            room["players"][player_id]["stats"]["mistakes"] += 1
                            room["players"][player_id]["stats"]["streak"] = 0
                            room["panic"] = clamp(room["panic"] + pen_panic, 0, 100)
                            c["outcome_note"] = f"{callsign} wrongly flagged a genuine emergency (−{pen_pts} pts)."
                            add_feed(room, f"❌ {callsign} flagged a REAL emergency! (−{pen_pts})", "bad")
                            await send_toast(room, player_id, f"That was a REAL emergency! (−{pen_pts} pts)", "bad")
                        if room["panic"] >= 100:
                            finalize_round(room)
                        await broadcast_room(room)
                        break

            elif action == "assign_resource" and room["phase"] == "active":
                card_id = msg.get("card_id")
                res_id = msg.get("resource_id")
                card = next((c for c in room["deck"] if c["id"] == card_id), None)
                res = next((r for r in room["resources"] if r["id"] == res_id), None)
                if not card or not res or card["status"] != "pending":
                    continue

                if res["status"] == "broken":
                    await send_toast(room, player_id, f"{res['name']} is broken right now!", "bad")
                    continue
                if res["status"] == "deployed":
                    await send_toast(
                        room,
                        player_id,
                        f"{res['name']} already claimed by {res['claimed_by']}!",
                        "warn",
                    )
                    continue

                if (
                    card["kind"] == "genuine"
                    and card.get("needed_type", "any") != "any"
                    and res.get("type") != card.get("needed_type")
                ):
                    await send_toast(
                        room,
                        player_id,
                        f"Wrong unit! {card['zone_name']} needs {card['needed_label']} (not {res['name']}).",
                        "warn",
                    )
                    continue

                cd = 6 if room["players"][player_id].get("role") == "dispatcher" else 8
                res["status"] = "deployed"
                res["claimed_by"] = callsign
                res["target_zone"] = card["zone_name"]
                res["free_at"] = room["elapsed"] + cd
                card["assigned_resources"].append({"id": res["id"], "name": res["name"], "by": callsign})

                if card["kind"] == "rumour":
                    room["score"] -= 25
                    room["players"][player_id]["stats"]["points"] -= 25
                    room["players"][player_id]["stats"]["mistakes"] += 1
                    room["players"][player_id]["stats"]["streak"] = 0
                    room["panic"] = clamp(room["panic"] + 22, 0, 100)
                    room["resources_wasted"] += 1
                    card["status"] = "flagged"
                    card["outcome_note"] = f"RUMOUR TRAP! {callsign} wasted {res['name']} (−25 pts)."
                    add_feed(room, f"🚨 {callsign} wasted {res['name']} on a RUMOUR! (−25)", "bad")
                    await send_toast(room, None, f"RUMOUR TRAP! {res['name']} wasted by {callsign} (−25)", "bad")
                elif card["kind"] == "duplicate":
                    room["score"] -= 15
                    room["players"][player_id]["stats"]["points"] -= 15
                    room["players"][player_id]["stats"]["mistakes"] += 1
                    room["players"][player_id]["stats"]["streak"] = 0
                    room["panic"] = clamp(room["panic"] + 12, 0, 100)
                    room["resources_wasted"] += 1
                    card["status"] = "flagged"
                    card["outcome_note"] = f"DUPLICATE! {callsign} sent redundant {res['name']} (−15 pts)."
                    add_feed(room, f"⚠️ {callsign} wasted {res['name']} on duplicate (−15)", "bad")
                    await send_toast(room, player_id, f"Duplicate report! {res['name']} wasted (−15)", "warn")
                else:
                    if len(card["assigned_resources"]) >= card["required_resources"]:
                        card["status"] = "resolved"
                        is_dbl = card.get("compromised_for_player") is not None and card.get("glitch_mode") == "real_as_fake"
                        base_pts = 35 if (card["escalated"] or card["required_resources"] >= 2) else (30 if is_dbl else 20)
                        pts, s_bonus = award_correct_action(room, player_id, base_pts)
                        room["players"][player_id]["stats"]["saves"] += 1
                        if is_dbl:
                            room["players"][player_id]["stats"]["glitches_caught"] += 1
                            await send_toast(room, None, f"🕵️ {callsign} solved Double-Bluff (+{pts})!", "info")
                        room["panic"] = clamp(room["panic"] - 12, 0, 100)
                        card["outcome_note"] = f"{callsign} stabilized {card['zone_name']} (+{pts} pts)."
                        add_feed(room, f"🚑 {res['name']} locked by {callsign} → {card['zone_name']} (+{pts})", "good")
                    else:
                        add_feed(
                            room,
                            f"🚑 {callsign} sent {res['name']} to {card['zone_name']} (1/2 needed!)",
                            "info",
                        )

                if room["panic"] >= 100:
                    finalize_round(room)
                await broadcast_room(room)

            elif action == "boss_respond" and room["phase"] == "active":
                chaos = next(
                    (s for s in room["chaos_queue"] if s["active"] and s["type"] == "DUAL_TAP_BOSS" and not s["boss_resolved"]),
                    None,
                )
                if chaos:
                    if len(room["players"]) == 1:
                        chaos["boss_responders"].append(callsign)
                    elif callsign not in boss_responders_list(chaos):
                        chaos["boss_responders"].append(callsign)

                    if len(chaos["boss_responders"]) >= 2:
                        chaos["boss_resolved"] = True
                        chaos["active"] = False
                        room["score"] += 10
                        room["players"][player_id]["stats"]["points"] += 10
                        room["panic"] = clamp(room["panic"] - 10, 0, 100)
                        add_feed(room, "🤝 Dual-Tap Boss Alert cleared! (+10 Team Bonus)", "good")
                    await broadcast_room(room)

            elif action == "trigger_destruct_now" and room["phase"] == "reveal":
                room["phase"] = "destruct"
                room["destruct_left"] = 5
                await broadcast_room(room)

            elif action == "leave_room":
                if room["phase"] == "lobby":
                    room["players"].pop(player_id, None)
                    add_feed(room, f"{callsign} left the lobby", "info")
                    await broadcast_room(room)
                await websocket.close()
                return

    except WebSocketDisconnect:
        if room_id in ROOMS and player_id in ROOMS[room_id]["players"]:
            r = ROOMS[room_id]
            r["players"][player_id]["ws"] = None
            await broadcast_room(r)
            if r["phase"] == "lobby":
                async def drop_idle_seat(rid: str = room_id, pid: str = player_id) -> None:
                    await asyncio.sleep(30)
                    cur = ROOMS.get(rid)
                    if not cur or cur["phase"] != "lobby":
                        return
                    p = cur["players"].get(pid)
                    if p and p.get("ws") is None:
                        cur["players"].pop(pid, None)
                        if cur["host_id"] == pid:
                            cur["host_id"] = next(iter(cur["players"]), None)
                        add_feed(cur, f"{p['callsign']} left the lobby", "info")
                        await broadcast_room(cur)

                asyncio.create_task(drop_idle_seat())


def boss_responders_list(chaos: dict[str, Any]) -> list[str]:
    return chaos["boss_responders"]


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)

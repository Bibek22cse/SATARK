"""Trinetra Engine: Dynamic Rumour Mixer, Truth-Flip, Chain-Reaction & Surprise Chaos."""

from __future__ import annotations

import json
import random
import uuid
from pathlib import Path
from typing import Any

SCENARIOS_PATH = Path(__file__).parent / "scenarios.json"

SURPRISE_TYPES = [
    "SIGNAL_BLACKOUT",
    "RESOURCE_BREAKDOWN",
    "DUAL_TAP_BOSS",
    "PANIC_SHUFFLE",
]


def load_scenarios() -> dict[str, Any]:
    with SCENARIOS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)["modes"]


def build_custom_scenario(
    title: str,
    zone_names: list[str] | None = None,
    resource_names: list[str] | None = None,
) -> dict[str, Any]:
    """Create a full scenario configuration on the fly in 10 seconds."""
    clean_title = (title or "Custom Campus Crisis").strip()[:48]
    raw_zones = [z.strip()[:24] for z in (zone_names or []) if z.strip()]
    while len(raw_zones) < 4:
        defaults = ["North Gate", "Power Relay", "Medical Hall", "East Wing"]
        raw_zones.append(defaults[len(raw_zones)])

    raw_res = [r.strip()[:18] for r in (resource_names or []) if r.strip()]
    while len(raw_res) < 3:
        defaults = ["Rapid Squad", "Med Unit", "Support Van"]
        raw_res.append(defaults[len(raw_res)])

    icons = ["🚨", "🏥", "🚐"]
    coords = [(90, 80), (255, 65), (255, 175), (420, 120)]
    zones = [
        {"id": f"z{i+1}", "name": raw_zones[i], "x": coords[i][0], "y": coords[i][1]}
        for i in range(4)
    ]
    resources = [
        {
            "id": f"res-{i+1}",
            "name": raw_res[i],
            "icon": icons[i % len(icons)],
            "type": f"t{i+1}",
            "type_label": f"{icons[i % len(icons)]} {raw_res[i]}",
        }
        for i in range(3)
    ]

    return {
        "id": "custom",
        "name": clean_title,
        "tagline": "Custom 60-second coordination drill",
        "accent": "#22d3ee",
        "resources": resources,
        "zones": zones,
        "routes": [["z1", "z2"], ["z2", "z3"], ["z1", "z3"], ["z2", "z4"]],
        "chain_pair": {
            "upstream_zone": "z2",
            "downstream_zone": "z3",
            "upstream_claim": f"Relay overload at {zones[1]['name']}",
            "upstream_need": "t1",
            "upstream_clue": "Telemetry drop + backup relay alarm",
            "escalated_claim": f"RELAY DOWN! {zones[2]['name']} (2x aid)",
        },
        "genuine_claims": [
            {"text": f"Urgent aid: {clean_title[:24]}", "need": "t1", "clue": "Live GPS lock + supervisor beacon"},
            {"text": "6 people need medical aid", "need": "t2", "clue": "On-site medic call + triage pin"},
            {"text": "Support needed at post", "need": "t3", "clue": "Post sensor offline + marshal ping"},
            {"text": "Blocked lane needs clear", "need": "t1", "clue": "CCTV feed confirms route blocked"},
        ],
        "rumour_claims": [
            {"text": "PANIC! City-wide collapse!", "need": "t1", "clue": "Sector sensors: All outer zones normal"},
            {"text": "All rescue units cancelled!", "need": "t2", "clue": "Dispatch GPS: Teams active on route"},
            {"text": "Perimeter breached — flee!", "need": "t3", "clue": "Gate telemetry: Perimeter sealed intact"},
            {"text": "Control desk abandoned!", "need": "t1", "clue": "Clip metadata: Re-shared 2023 audio"},
        ],
        "duplicate_templates": [
            "Repeat: alert at {zone}",
            "Re-post: crowd at {zone}",
        ],
        "detective_dup_templates": [
            "Caller update from {zone}",
            "Crowd report logged at {zone}",
        ],
        "detective_sources": ["Citizen Call", "Local Relay", "Field Audio", "Post Wire", "Volunteer Tip", "Area Desk"],
        "verified_sources": ["Control Desk", "Marshal", "Sensor Grid"],
        "red_flag_sources": [
            "WhatsApp Forward",
            "Unverified Audio",
            "3h Stale Post",
            "Anon Rumour",
        ],
    }


DETECTIVE_TIMESTAMPS = ["Live", "Just in", "1m ago", "2m ago"]

DYNAMIC_CLUE_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "flood": [
        {
            "claim": "Water surge hitting {zone}",
            "need": "boat",
            "real_clue": lambda: f"River gauge: {random.choice(['3.8', '4.3', '4.9', '5.2'])}ft (Danger > 3.0ft)",
            "fake_clue": lambda: f"River gauge: {random.choice(['0.6', '1.1', '1.8', '2.1'])}ft (Danger > 3.0ft)",
        },
        {
            "claim": "Substation pump fault at {zone}",
            "need": "boat",
            "real_clue": lambda: f"Pump power: {random.randint(14, 38)}% (Normal ≥ 75%)",
            "fake_clue": lambda: f"Pump power: {random.randint(82, 98)}% (Normal ≥ 75%)",
        },
        {
            "claim": "Flooded ward triage at {zone}",
            "need": "med",
            "real_clue": lambda: f"SOS beacons: {random.randint(4, 7)} active (Confirm ≥ 3)",
            "fake_clue": lambda: f"SOS beacons: {random.randint(0, 2)} active (Confirm ≥ 3)",
        },
    ],
    "fire": [
        {
            "claim": "Heavy heat buildup in {zone}",
            "need": "fire",
            "real_clue": lambda: f"Thermal cam: {random.randint(84, 132)}°C (Alert > 60°C)",
            "fake_clue": lambda: f"Thermal cam: {random.randint(27, 42)}°C (Alert > 60°C)",
        },
        {
            "claim": "Toxic smoke & burns at {zone}",
            "need": "amb",
            "real_clue": lambda: f"CO sensor: {random.randint(76, 138)}ppm (Danger ≥ 50ppm)",
            "fake_clue": lambda: f"CO sensor: {random.randint(9, 26)}ppm (Danger ≥ 50ppm)",
        },
        {
            "claim": "Crowd evacuation stall at {zone}",
            "need": "bus",
            "real_clue": lambda: f"Warden pings: {random.randint(4, 8)} synced (Confirm ≥ 3)",
            "fake_clue": lambda: f"Warden pings: {random.randint(0, 2)} synced (Confirm ≥ 3)",
        },
    ],
    "blackout": [
        {
            "claim": "Backup reserve critical at {zone}",
            "need": "gen",
            "real_clue": lambda: f"Reserve charge: {random.randint(6, 15)}% (Cutoff ≤ 20%)",
            "fake_clue": lambda: f"Reserve charge: {random.randint(64, 92)}% (Cutoff ≤ 20%)",
        },
        {
            "claim": "Cold storage failure at {zone}",
            "need": "tech",
            "real_clue": lambda: f"Temp drift: +{random.choice(['3.4', '4.2', '5.1'])}°C (Safe ≤ +2°C)",
            "fake_clue": lambda: f"Temp drift: +{random.choice(['0.4', '0.9', '1.3'])}°C (Safe ≤ +2°C)",
        },
        {
            "claim": "Critical ward O2 drop at {zone}",
            "need": "icu",
            "real_clue": lambda: f"O2 tank level: {random.randint(11, 19)}% (Danger < 25%)",
            "fake_clue": lambda: f"O2 tank level: {random.randint(72, 91)}% (Danger < 25%)",
        },
    ],
    "quake": [
        {
            "claim": "Structural tilt alarm at {zone}",
            "need": "drone",
            "real_clue": lambda: f"Tilt meter: {random.choice(['1.6', '2.1', '2.7'])}° (Alert ≥ 1.2°)",
            "fake_clue": lambda: f"Tilt meter: {random.choice(['0.1', '0.3', '0.5'])}° (Alert ≥ 1.2°)",
        },
        {
            "claim": "Multi-vehicle pileup near {zone}",
            "need": "crane",
            "real_clue": lambda: f"Airbag eCall: {random.randint(3, 6)} hits (Confirm ≥ 2)",
            "fake_clue": lambda: f"Airbag eCall: {random.randint(0, 1)} hits (Confirm ≥ 2)",
        },
        {
            "claim": "Injured squad stranded at {zone}",
            "need": "med",
            "real_clue": lambda: f"EMT distance: {random.choice(['0.6', '1.4', '2.2'])}km (Reach ≤ 5km)",
            "fake_clue": lambda: f"EMT distance: {random.choice(['24', '31', '42'])}km (Reach ≤ 5km)",
        },
    ],
    "custom": [
        {
            "claim": "High sensor spike at {zone}",
            "need": "t1",
            "real_clue": lambda: f"Sensor index: {random.randint(74, 96)} (Alert ≥ 60)",
            "fake_clue": lambda: f"Sensor index: {random.randint(14, 38)} (Alert ≥ 60)",
        },
        {
            "claim": "Emergency aid request at {zone}",
            "need": "t2",
            "real_clue": lambda: f"Beacon locks: {random.randint(3, 6)} active (Confirm ≥ 3)",
            "fake_clue": lambda: f"Beacon locks: {random.randint(0, 2)} active (Confirm ≥ 3)",
        },
        {
            "claim": "Route obstruction near {zone}",
            "need": "t3",
            "real_clue": lambda: f"Flow drop: {random.randint(75, 95)}% (Stall ≥ 50%)",
            "fake_clue": lambda: f"Flow drop: {random.randint(8, 28)}% (Stall ≥ 50%)",
        },
    ],
}


def pick_dynamic_clue_item(scenario_id: str, zone_name: str, is_genuine: bool) -> tuple[str, str, str]:
    """Build a fresh randomized claim + numeric threshold clue pair."""
    pool = DYNAMIC_CLUE_TEMPLATES.get(scenario_id) or DYNAMIC_CLUE_TEMPLATES["custom"]
    tpl = random.choice(pool)
    claim = tpl["claim"].format(zone=zone_name)
    clue = tpl["real_clue"]() if is_genuine else tpl["fake_clue"]()
    return claim, tpl["need"], clue


def apply_truth_flip(room: dict[str, Any]) -> str | None:
    """Mid-round Dynamic Truth-Flip (30s): invert upcoming unspawned signals in 1 zone."""
    zones = room["scenario"]["zones"]
    sid = room["scenario"].get("id", "custom")
    candidates = [
        z for z in zones
        if any(
            c["zone_id"] == z["id"]
            and c["spawn_at"] > room["elapsed"]
            and c["status"] == "pending"
            and not c.get("chain_role")
            and c["kind"] in ("genuine", "rumour")
            for c in room["deck"]
        )
    ]
    if not candidates:
        return None
    fz = random.choice(candidates)
    for c in room["deck"]:
        if (
            c["zone_id"] == fz["id"]
            and c["spawn_at"] > room["elapsed"]
            and c["status"] == "pending"
            and not c.get("chain_role")
            and c["kind"] in ("genuine", "rumour")
        ):
            new_kind = "rumour" if c["kind"] == "genuine" else "genuine"
            c["kind"] = new_kind
            claim, need, clue = pick_dynamic_clue_item(sid, fz["name"], new_kind == "genuine")
            c["claim"] = claim
            c["needed_type"] = need
            need_map = {r["type"]: r["type_label"] for r in room["scenario"]["resources"]}
            c["needed_label"] = need_map.get(need, c["needed_label"])
            c["clue"] = clue
    return fz["name"]


def generate_round_deck(scenario: dict[str, Any], difficulty: str = "cadet") -> list[dict[str, Any]]:
    """
    Generate an unpredictable card stream spanning the 60s round:
    - Cadet: 10 structured cards with clear source/timestamp labels
    - Detective: 12 randomized waves, numeric threshold clues, stealth duplicates, tighter TTLs
    """
    is_detective = difficulty == "detective"
    sid = scenario.get("id", "custom")
    zones = list(scenario["zones"])
    zone_map = {z["id"]: z for z in zones}
    chain = scenario["chain_pair"]
    need_labels = {r["type"]: r["type_label"] for r in scenario["resources"]}

    genuine_pool = list(scenario["genuine_claims"])
    rumour_pool = list(scenario["rumour_claims"])
    verified_sources = list(scenario["verified_sources"])
    red_flag_sources = list(scenario["red_flag_sources"])
    dup_templates = list(scenario["duplicate_templates"])
    det_sources = list(scenario.get("detective_sources") or ["Citizen Call", "Local Relay", "Field Audio", "District Wire"])

    random.shuffle(genuine_pool)
    random.shuffle(rumour_pool)
    random.shuffle(verified_sources)
    random.shuffle(red_flag_sources)
    random.shuffle(det_sources)

    other_zones = [z for z in zones if z["id"] not in (chain["upstream_zone"], chain["downstream_zone"])]
    random.shuffle(other_zones)

    cards: list[dict[str, Any]] = []

    def make_card(
        *,
        zone_id: str,
        kind: str,
        claim: str,
        needed_type: str,
        source: str,
        timestamp_label: str,
        urgency: str,
        spawn_at: int,
        ttl: int = 18,
        chain_role: str | None = None,
        duplicate_of_zone: str | None = None,
        clue: str = "",
        required_resources: int = 1,
    ) -> dict[str, Any]:
        z = zone_map[zone_id]
        idx = len(cards)
        shown_src = det_sources[idx % len(det_sources)] if is_detective else source
        shown_ts = DETECTIVE_TIMESTAMPS[idx % len(DETECTIVE_TIMESTAMPS)] if is_detective else timestamp_label
        eff_ttl = ttl if not is_detective else min(ttl, 15 if spawn_at < 50 else 8)
        eff_need_type = "any" if required_resources >= 2 else needed_type
        eff_need_label = "⚡ Any 2 Resources" if required_resources >= 2 else need_labels.get(needed_type, "Any Aid")
        return {
            "id": str(uuid.uuid4())[:8],
            "zone_id": zone_id,
            "zone_name": z["name"],
            "kind": kind,  # "genuine" | "rumour" | "duplicate"
            "claim": claim,
            "clue": clue if is_detective else "",
            "compromised_clue": "HQ token confirmed — dispatch priority!",
            "spoof_warn_clue": "Telemetry corrupted — unconfirmed sensor!",
            "needed_type": eff_need_type,
            "needed_label": eff_need_label,
            "source": shown_src,
            "timestamp_label": shown_ts,
            "urgency": urgency,
            "spawn_at": spawn_at,
            "ttl": eff_ttl,
            "expires_at": spawn_at + eff_ttl,
            "required_resources": required_resources,
            "assigned_resources": [],
            "verified_by": None,
            "flagged_by": None,
            "status": "pending",  # "pending" | "resolved" | "flagged" | "expired"
            "pings": {"check": [], "send": [], "fake": []},
            "ping_events": [],
            "chain_role": chain_role,
            "escalated": False,
            "duplicate_of_zone": duplicate_of_zone,
            "compromised_for_player": None,
            "glitch_mode": "fake_as_real",
            "outcome_note": "",
        }

    if is_detective:
        # Hardcore Detective: 12 randomized waves, numeric threshold clues + stealth duplicates!
        open_zone = other_zones[0]["id"] if other_zones else zones[0]["id"]
        open_name = zone_map[open_zone]["name"]
        c0, n0, cl0 = pick_dynamic_clue_item(sid, open_name, True)
        cards.append(
            make_card(
                zone_id=open_zone,
                kind="genuine",
                claim=c0,
                needed_type=n0,
                source=det_sources[0],
                timestamp_label="Live",
                urgency="HIGH",
                spawn_at=0,
                ttl=15,
                clue=cl0,
            )
        )

        # Chain-Reaction anchors: upstream t=8 (13s TTL -> expires at t=21), downstream t=27
        cards.append(
            make_card(
                zone_id=chain["upstream_zone"],
                kind="genuine",
                claim=chain["upstream_claim"],
                needed_type=chain["upstream_need"],
                source=det_sources[1 % len(det_sources)],
                timestamp_label="Live",
                urgency="HIGH",
                spawn_at=8,
                ttl=13,
                chain_role="upstream",
                clue=chain.get("upstream_clue", "Live grid alarm active"),
            )
        )
        gen_ds = genuine_pool[0]
        cards.append(
            make_card(
                zone_id=chain["downstream_zone"],
                kind="genuine",
                claim=gen_ds["text"],
                needed_type=gen_ds["need"],
                source=det_sources[2 % len(det_sources)],
                timestamp_label="Live",
                urgency="HIGH",
                spawn_at=27,
                ttl=15,
                chain_role="downstream",
                clue=gen_ds.get("clue", "Verified ward ping"),
            )
        )

        # Randomized slots across the remaining 9 wave timestamps
        wave_times = [4, 12, 17, 22, 32, 37, 42, 47, 52]
        wave_kinds = ["genuine", "genuine", "genuine", "rumour", "rumour", "rumour", "rumour", "duplicate", "duplicate"]
        random.shuffle(wave_kinds)
        # Ensure duplicates never appear before t=17 so players have prior real alerts to cross-check
        for i in range(len(wave_kinds)):
            if wave_kinds[i] == "duplicate" and wave_times[i] < 17:
                swap_idx = next(j for j in range(len(wave_kinds)) if wave_times[j] >= 17 and wave_kinds[j] != "duplicate")
                wave_kinds[i], wave_kinds[swap_idx] = wave_kinds[swap_idx], wave_kinds[i]

        spawned_real = [(0, open_zone, c0, n0, cl0)]
        for wt, wkind in zip(wave_times, wave_kinds):
            ttl_val = 8 if wt == 52 else random.choice([13, 14, 15])
            if wkind == "duplicate":
                prior = [p for p in spawned_real if wt - p[0] >= 10]
                _, pz, pclaim, pneed, pclue = random.choice(prior or spawned_real)
                # Stealth Duplicate: copies real claim & real-looking telemetry! Catch via Zone Map / Handled Alerts!
                cards.append(
                    make_card(
                        zone_id=pz,
                        kind="duplicate",
                        claim=pclaim,
                        needed_type=pneed,
                        source=random.choice(det_sources),
                        timestamp_label="Just in",
                        urgency=random.choice(["HIGH", "MEDIUM"]),
                        spawn_at=wt,
                        ttl=ttl_val,
                        duplicate_of_zone=zone_map[pz]["name"],
                        clue=pclue,
                    )
                )
            elif wkind == "genuine":
                gz = random.choice(zones)["id"]
                gname = zone_map[gz]["name"]
                if random.random() < 0.72:
                    gclaim, gneed, gclue = pick_dynamic_clue_item(sid, gname, True)
                else:
                    gitem = random.choice(genuine_pool)
                    gclaim, gneed, gclue = gitem["text"], gitem["need"], gitem.get("clue", "Live telemetry confirmed")
                cards.append(
                    make_card(
                        zone_id=gz,
                        kind="genuine",
                        claim=gclaim,
                        needed_type=gneed,
                        source=random.choice(det_sources),
                        timestamp_label="Live",
                        urgency=random.choice(["HIGH", "CRITICAL"]),
                        spawn_at=wt,
                        ttl=ttl_val,
                        clue=gclue,
                    )
                )
                spawned_real.append((wt, gz, gclaim, gneed, gclue))
            else:
                rz = random.choice(zones)["id"]
                rname = zone_map[rz]["name"]
                if random.random() < 0.72:
                    rclaim, rneed, rclue = pick_dynamic_clue_item(sid, rname, False)
                else:
                    ritem = random.choice(rumour_pool)
                    rclaim, rneed, rclue = ritem["text"], ritem["need"], ritem.get("clue", "Sensor log contradicts claim")
                cards.append(
                    make_card(
                        zone_id=rz,
                        kind="rumour",
                        claim=rclaim,
                        needed_type=rneed,
                        source=random.choice(det_sources),
                        timestamp_label="1m ago",
                        urgency="CRITICAL",
                        spawn_at=wt,
                        ttl=ttl_val,
                        clue=rclue,
                    )
                )

        cards.sort(key=lambda c: c["spawn_at"])
        return cards

    # Cadet Mode: 10 structured cards with direct source/timestamp labels
    first_genuine_zone = other_zones[0]["id"] if other_zones else zones[0]["id"]
    first_rumour_zone = other_zones[1]["id"] if len(other_zones) > 1 else zones[-1]["id"]
    if random.random() < 0.5:
        first_genuine_zone, first_rumour_zone = first_rumour_zone, first_genuine_zone

    cards.append(
        make_card(
            zone_id=first_genuine_zone,
            kind="genuine",
            claim=genuine_pool[0]["text"],
            needed_type=genuine_pool[0]["need"],
            source=verified_sources[0],
            timestamp_label="Now",
            urgency="HIGH",
            spawn_at=0,
            ttl=22,
        )
    )
    cards.append(
        make_card(
            zone_id=first_rumour_zone,
            kind="rumour",
            claim=rumour_pool[0]["text"],
            needed_type=rumour_pool[0]["need"],
            source=red_flag_sources[0],
            timestamp_label="3h old",
            urgency="CRITICAL",
            spawn_at=3,
            ttl=20,
        )
    )

    # 2. Upstream Chain-Reaction card at t=9 (15s TTL -> expires at t=24 if ignored!)
    cards.append(
        make_card(
            zone_id=chain["upstream_zone"],
            kind="genuine",
            claim=chain["upstream_claim"],
            needed_type=chain["upstream_need"],
            source=verified_sources[1 % len(verified_sources)],
            timestamp_label="Now",
            urgency="HIGH",
            spawn_at=9,
            ttl=15,
            chain_role="upstream",
        )
    )

    # 3. Stealth Duplicate of first genuine card at t=15 (gray source, no "Repeat:" tag)
    det_dup_templates = list(scenario.get("detective_dup_templates") or dup_templates)
    fg_name = zone_map[first_genuine_zone]["name"]
    dup_claim = random.choice(det_dup_templates).format(zone=fg_name)
    cards.append(
        make_card(
            zone_id=first_genuine_zone,
            kind="duplicate",
            claim=dup_claim,
            needed_type=genuine_pool[0]["need"],
            source=det_sources[0],
            timestamp_label="Just in",
            urgency="MEDIUM",
            spawn_at=15,
            ttl=16,
            duplicate_of_zone=fg_name,
        )
    )

    # 4. Mid-round Procedural Rumour (target for Compromised Signal Twist!) at t=21
    mid_rumour_zone = random.choice(zones)["id"]
    rum1 = rumour_pool[1 % len(rumour_pool)]
    cards.append(
        make_card(
            zone_id=mid_rumour_zone,
            kind="rumour",
            claim=rum1["text"],
            needed_type=rum1["need"],
            source=red_flag_sources[2 % len(red_flag_sources)],
            timestamp_label="Forwarded",
            urgency="CRITICAL",
            spawn_at=21,
            ttl=18,
        )
    )

    # 5. Downstream Chain-Reaction card at t=27
    gen1 = genuine_pool[1 % len(genuine_pool)]
    cards.append(
        make_card(
            zone_id=chain["downstream_zone"],
            kind="genuine",
            claim=gen1["text"],
            needed_type=gen1["need"],
            source=verified_sources[2 % len(verified_sources)],
            timestamp_label="Now",
            urgency="HIGH",
            spawn_at=27,
            ttl=20,
            chain_role="downstream",
        )
    )

    # 6. Late-mid Double Wave at t=33: 2-resource Critical Surge + gray-source rumour
    late_gen_zone = random.choice(zones)["id"]
    late_rum_zone = random.choice([z["id"] for z in zones if z["id"] != late_gen_zone] or [zones[0]["id"]])
    gen2 = genuine_pool[2 % len(genuine_pool)]
    rum2 = rumour_pool[2 % len(rumour_pool)]
    cards.append(
        make_card(
            zone_id=late_gen_zone,
            kind="genuine",
            claim=gen2["text"],
            needed_type=gen2["need"],
            source=det_sources[1 % len(det_sources)],
            timestamp_label="Just in",
            urgency="CRITICAL",
            spawn_at=33,
            ttl=16,
            required_resources=2,
        )
    )
    cards.append(
        make_card(
            zone_id=late_rum_zone,
            kind="rumour",
            claim=rum2["text"],
            needed_type=rum2["need"],
            source=det_sources[2 % len(det_sources)],
            timestamp_label="2m ago",
            urgency="CRITICAL",
            spawn_at=33,
            ttl=15,
        )
    )

    # 7. Final 15-second rush (t=47 & t=52, tighter TTLs & stealth duplicate trap)
    final_gen_zone = random.choice(other_zones)["id"] if other_zones else zones[0]["id"]
    gen3 = genuine_pool[3 % len(genuine_pool)]
    cards.append(
        make_card(
            zone_id=final_gen_zone,
            kind="genuine",
            claim=gen3["text"],
            needed_type=gen3["need"],
            source=verified_sources[1 % len(verified_sources)],
            timestamp_label="Now",
            urgency="CRITICAL",
            spawn_at=47,
            ttl=11,
        )
    )
    final_trap_kind = "duplicate" if random.random() < 0.5 else "rumour"
    fin_zone_name = zone_map[final_gen_zone]["name"]
    rum3 = rumour_pool[3 % len(rumour_pool)]
    final_trap_claim = (
        random.choice(det_dup_templates).format(zone=fin_zone_name)
        if final_trap_kind == "duplicate"
        else rum3["text"]
    )
    cards.append(
        make_card(
            zone_id=final_gen_zone if final_trap_kind == "duplicate" else random.choice(zones)["id"],
            kind=final_trap_kind,
            claim=final_trap_claim,
            needed_type=gen3["need"],
            source=det_sources[3 % len(det_sources)] if final_trap_kind == "duplicate" else red_flag_sources[0],
            timestamp_label="Just in" if final_trap_kind == "duplicate" else "Anon Forward",
            urgency="HIGH",
            spawn_at=52,
            ttl=8,
            duplicate_of_zone=fin_zone_name if final_trap_kind == "duplicate" else None,
        )
    )

    cards.sort(key=lambda c: c["spawn_at"])
    return cards


def pick_surprise_chaos_queue() -> list[dict[str, Any]]:
    """Schedule 2 distinct visible Surprise Chaos storms per round (14-22s and 34-44s)."""
    pool = list(SURPRISE_TYPES)
    random.shuffle(pool)
    durations = {
        "SIGNAL_BLACKOUT": 5,
        "RESOURCE_BREAKDOWN": 7,
        "DUAL_TAP_BOSS": 10,
        "PANIC_SHUFFLE": 6,
    }
    t1 = random.randint(14, 22)
    t2 = random.randint(34, 44)
    return [
        {
            "type": ctype,
            "trigger_at": trig,
            "duration": durations[ctype],
            "triggered": False,
            "active": False,
            "ends_at": trig + durations[ctype],
            "boss_responders": [],
            "boss_resolved": False,
            "broken_resource_id": None,
        }
        for ctype, trig in [(pool[0], t1), (pool[1], t2)]
    ]


def inject_compromised_signal(
    deck: list[dict[str, Any]],
    player_ids: list[str],
    difficulty: str = "cadet",
) -> str | None:
    """
    In multiplayer (2+ units):
    - Cadet: glitch 1 rumour card to look Police Verified
    - Detective: Double-Bluff! Glitch 1 rumour as fake_as_real AND 1 genuine card as real_as_fake
    """
    if len(player_ids) < 2:
        return None
    rumour_targets = [c for c in deck if c["kind"] == "rumour" and c["spawn_at"] >= 14]
    if not rumour_targets:
        return None
    victim = random.choice(player_ids)
    rumour_targets[0]["compromised_for_player"] = victim
    rumour_targets[0]["glitch_mode"] = "fake_as_real"

    if difficulty == "detective":
        real_targets = [
            c for c in deck
            if c["kind"] == "genuine" and c["spawn_at"] >= 18 and not c.get("chain_role")
        ]
        if real_targets:
            other_players = [pid for pid in player_ids if pid != victim]
            victim2 = random.choice(other_players or player_ids)
            real_targets[0]["compromised_for_player"] = victim2
            real_targets[0]["glitch_mode"] = "real_as_fake"
    return victim


def sanitize_card_for_player(card: dict[str, Any], player_id: str, reveal_truth: bool) -> dict[str, Any]:
    """Hide ground truth during active play, except injecting Compromised Signal glitch for 1 player."""
    is_glitched = (
        not reveal_truth
        and card.get("compromised_for_player") == player_id
        and card["status"] == "pending"
    )
    glitch_mode = card.get("glitch_mode", "fake_as_real") if is_glitched else ""

    if is_glitched and glitch_mode == "real_as_fake":
        shown_source = "Signal Interference"
        shown_ts = "Weak • Unverified"
        shown_clue = card.get("spoof_warn_clue") or "Telemetry corrupted — unconfirmed sensor!"
    elif is_glitched and card.get("clue"):
        shown_source = "Command Relay"
        shown_ts = "Priority • Live"
        shown_clue = card.get("compromised_clue") or "HQ token confirmed — dispatch priority!"
    elif is_glitched:
        shown_source = "Police Verified (Relay)"
        shown_ts = "Verified • Live"
        shown_clue = ""
    else:
        shown_source = card["source"]
        shown_ts = card["timestamp_label"]
        shown_clue = card.get("clue", "")

    payload: dict[str, Any] = {
        "id": card["id"],
        "zone_id": card["zone_id"],
        "zone_name": card["zone_name"],
        "claim": card["claim"],
        "clue": shown_clue,
        "needed_type": card["needed_type"],
        "needed_label": card["needed_label"],
        "source": shown_source,
        "timestamp_label": shown_ts,
        "urgency": card["urgency"],
        "spawn_at": card["spawn_at"],
        "expires_at": card["expires_at"],
        "required_resources": card["required_resources"],
        "assigned_resources": list(card["assigned_resources"]),
        "verified_by": card["verified_by"],
        "flagged_by": card["flagged_by"],
        "status": card["status"],
        "pings": {k: list(v) for k, v in card["pings"].items()},
        "ping_events": list(card.get("ping_events", [])[-4:]),
        "escalated": card["escalated"],
        "glitched_badge": is_glitched,
        "glitch_mode": glitch_mode,
    }
    if reveal_truth:
        payload["kind"] = card["kind"]
        payload["outcome_note"] = card["outcome_note"]
        payload["coach_tip"] = card.get("coach_tip", "")
        payload["was_compromised"] = card.get("compromised_for_player") is not None
    return payload

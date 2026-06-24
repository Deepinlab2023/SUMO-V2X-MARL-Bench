"""
Generate SUMO network, route, and config files for an ETSI scenario.

Network layout (x-axis):
  x= -1        x=0              x=2000      x=2001
  nNW ──────── e_N (east, 3 lanes, 2002 m) ──────── nNE
   │   [viewport: 0 ─────── 2000]              e_E  │  (30 m, off-screen right)
  nSW ──────── e_S (west, 3 lanes, 2002 m) ──────── nSE

Speed strategy:
  Road speed limit  = target_speed × 1.2   (per scenario, set in the net)
  speedFactor       = 1 / 1.2 = 0.833      (constant, above SUMO min of 0.20)
  → mean desired speed ≈ target_speed ± 10 %  (via speedDev=0.1)
  ACC (default headwayTime=1.5 s) maintains safe following distance;
  for etsi1-4 the spacing exceeds the ACC desired gap so vehicles cruise freely.

ETSI density is total (both directions combined):
  n_per_dir = round-up to multiple of N_LANES for even lane distribution

Usage: python generate_sumo_files.py --scenario etsi1
"""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import (SCENARIOS, ROAD_LENGTH_M, N_LANES, ACC_MIN_GAP,
                    SIM_STEP_S, WARMUP_S, SIM_DURATION_S)

REPO_ROOT         = Path(__file__).parent.parent
SUMO_DIR          = REPO_ROOT / "sumo"

CONN_SPEED_MS     = 90.0    # connector speed (irrelevant, traversed in <1 step)
HIGHWAY_Y         = 15.0    # y-offset separating the two parallel roads (m)
VIEWPORT_BUF      = 1.0     # nodes sit 1 m outside viewport → connectors off-screen
ROAD_HEADROOM     = 1.2     # road speed limit = target × this; speedFactor = 1/this
SPEED_FACTOR      = round(1 / ROAD_HEADROOM, 4)   # 0.8333

ROUTE_REPS        = 30      # 30 loops × ~4 km = 120 km  (covers 250 km/h × 1260 s)
LOOP_EDGES        = ["e_N", "e_E", "e_S", "e_W"]


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _nodes_xml() -> str:
    b  = VIEWPORT_BUF
    L  = ROAD_LENGTH_M + b
    dy = HIGHWAY_Y
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nodes>
    <node id="nNW" x="-{b}"  y="{dy}"   type="priority"/>
    <node id="nNE" x="{L}"   y="{dy}"   type="priority"/>
    <node id="nSE" x="{L}"   y="-{dy}"  type="priority"/>
    <node id="nSW" x="-{b}"  y="-{dy}"  type="priority"/>
</nodes>
"""

def _edges_xml(road_speed_ms: float) -> str:
    s = round(road_speed_ms, 3)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<edges>
    <edge id="e_N" from="nNW" to="nNE" numLanes="{N_LANES}" speed="{s}" spreadType="right" width="4"/>
    <edge id="e_E" from="nNE" to="nSE" numLanes="{N_LANES}" speed="{CONN_SPEED_MS}" width="4"/>
    <edge id="e_S" from="nSE" to="nSW" numLanes="{N_LANES}" speed="{s}" spreadType="right" width="4"/>
    <edge id="e_W" from="nSW" to="nNW" numLanes="{N_LANES}" speed="{CONN_SPEED_MS}" width="4"/>
</edges>
"""

def build_net(scenario: str, road_speed_ms: float) -> Path:
    nod = SUMO_DIR / "tmp.nod.xml"
    edg = SUMO_DIR / "tmp.edg.xml"
    net = SUMO_DIR / f"{scenario}.net.xml"
    nod.write_text(_nodes_xml())
    edg.write_text(_edges_xml(road_speed_ms))
    r = subprocess.run(
        ["netconvert",
         f"--node-files={nod}", f"--edge-files={edg}",
         "--no-turnarounds",
         "--junctions.limit-turn-speed", "0",
         "-o", str(net)],
        capture_output=True, text=True
    )
    nod.unlink(missing_ok=True)
    edg.unlink(missing_ok=True)
    if r.returncode != 0:
        print("netconvert error:\n", r.stderr)
        sys.exit(1)
    return net


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _loop_route(start_idx: int) -> str:
    return " ".join(
        LOOP_EDGES[(start_idx + i) % 4]
        for _ in range(ROUTE_REPS)
        for i in range(4)
    )

def build_routes(scenario: str, sc: dict) -> tuple[Path, int]:
    speed_ms       = sc["speed_kmh"] / 3.6
    road_speed_ms  = speed_ms * ROAD_HEADROOM   # road speed limit

    # Round up to nearest multiple of N_LANES for even per-lane distribution
    n_raw      = round(sc["density_veh_km"] * ROAD_LENGTH_M / 1000 / 2)
    n_per_dir  = ((n_raw + N_LANES - 1) // N_LANES) * N_LANES
    n_per_lane = n_per_dir // N_LANES
    spacing    = ROAD_LENGTH_M / n_per_lane

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<routes>",
        # speedFactor=0.833 × road_limit = target_speed (mean desired speed)
        # ACC (default headwayTime=1.5 s) keeps safe following distance
        f'    <vType id="car" carFollowModel="ACC"',
        f'           minGap="{ACC_MIN_GAP}" tau="1.5"',
        f'           accel="2.0" decel="4.5"',
        f'           maxSpeed="{round(road_speed_ms, 2)}"',
        f'           speedFactor="{SPEED_FACTOR}" speedDev="0.1"/>',
        "",
        f'    <route id="ring_N" edges="{_loop_route(0)}"/>',
        f'    <route id="ring_S" edges="{_loop_route(2)}"/>',
        "",
    ]

    # If the actual bumper-to-bumper gap is smaller than the ACC safe departure
    # gap at target speed, vehicles can't insert at speed → start from rest.
    # SUMO will naturally develop stop-and-go dynamics for these congested cases.
    VEHICLE_LENGTH_M = 5.0
    safe_depart_gap  = 1.5 * speed_ms + ACC_MIN_GAP   # ACC gap at target speed
    actual_gap       = spacing - VEHICLE_LENGTH_M
    depart_speed     = f"{speed_ms:.2f}" if actual_gap >= safe_depart_gap else "0"

    vid = 0
    for lane_idx in range(N_LANES):
        for j in range(n_per_lane):
            pos = VIEWPORT_BUF + j * spacing
            lines.append(
                f'    <vehicle id="N_{vid}" type="car" route="ring_N" '
                f'depart="0" departPos="{pos:.2f}" '
                f'departSpeed="{depart_speed}" departLane="{lane_idx}"/>'
            )
            vid += 1
    vid = 0
    for lane_idx in range(N_LANES):
        for j in range(n_per_lane):
            pos = VIEWPORT_BUF + j * spacing
            lines.append(
                f'    <vehicle id="S_{vid}" type="car" route="ring_S" '
                f'depart="0" departPos="{pos:.2f}" '
                f'departSpeed="{depart_speed}" departLane="{lane_idx}"/>'
            )
            vid += 1

    lines += ["</routes>", ""]
    rou = SUMO_DIR / f"{scenario}.rou.xml"
    rou.write_text("\n".join(lines))
    return rou, 2 * n_per_dir


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def build_cfg(scenario: str) -> Path:
    total_s = WARMUP_S + SIM_DURATION_S
    cfg = SUMO_DIR / f"{scenario}.sumocfg"
    cfg.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<configuration>
    <input>
        <net-file    value="{scenario}.net.xml"/>
        <route-files value="{scenario}.rou.xml"/>
    </input>
    <time>
        <begin       value="0"/>
        <end         value="{total_s:.1f}"/>
        <step-length value="{SIM_STEP_S}"/>
    </time>
    <processing>
        <ignore-route-errors value="true"/>
    </processing>
</configuration>
""")
    return cfg


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True, choices=list(SCENARIOS.keys()))
    args = parser.parse_args()

    sc = SCENARIOS[args.scenario]
    SUMO_DIR.mkdir(exist_ok=True)

    speed_ms      = sc["speed_kmh"] / 3.6
    road_speed_ms = speed_ms * ROAD_HEADROOM
    n_raw         = round(sc["density_veh_km"] * ROAD_LENGTH_M / 1000 / 2)
    n_per_dir     = ((n_raw + N_LANES - 1) // N_LANES) * N_LANES
    n_per_lane    = n_per_dir // N_LANES
    spacing       = ROAD_LENGTH_M / n_per_lane
    acc_eq_speed  = (spacing - ACC_MIN_GAP) / 1.5  # m/s at default 1.5 s headway

    print(f"[{args.scenario}]  {sc['speed_kmh']} km/h  {sc['density_veh_km']} veh/km")
    print(f"  {n_per_dir} veh/dir ({n_per_lane}/lane)  "
          f"spacing={spacing:.1f}m  "
          f"ACC_eq={acc_eq_speed*3.6:.0f} km/h  "
          f"road_limit={road_speed_ms*3.6:.0f} km/h")

    net = build_net(args.scenario, road_speed_ms)
    print(f"  net → {net.name}")

    rou, n_total = build_routes(args.scenario, sc)
    print(f"  rou → {rou.name}  ({n_total} total vehicles)")

    cfg = build_cfg(args.scenario)
    print(f"  cfg → {cfg.name}")
    print("Done.")


if __name__ == "__main__":
    main()

"""
Run a SUMO simulation for an ETSI scenario and write vehicle trajectory CSV.
Usage:
    python run_simulation.py --scenario etsi1
    python run_simulation.py --scenario etsi1 --sim-duration 10  # short test run
Output: data/raw/{scenario}_trace.csv
Columns: t, id, x, y, speed, angle, lane
Only vehicles in the visible window x ∈ [0, ROAD_LENGTH_M] are collected.
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import (SCENARIOS, ROAD_LENGTH_M, SIM_STEP_S, WARMUP_S, SIM_DURATION_S)

import traci

REPO_ROOT = Path(__file__).parent.parent
SUMO_DIR  = REPO_ROOT / "sumo"
DATA_DIR  = REPO_ROOT / "data" / "raw"


def run(scenario: str, sim_duration: float, gui: bool = False):
    cfg = SUMO_DIR / f"{scenario}.sumocfg"
    if not cfg.exists():
        print(f"ERROR: {cfg} not found — run generate_sumo_files.py first.")
        sys.exit(1)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = DATA_DIR / f"{scenario}_trace.csv"

    warmup_steps = round(WARMUP_S / SIM_STEP_S)
    total_steps  = round(sim_duration / SIM_STEP_S)

    binary = "sumo-gui" if gui else "sumo"
    traci.start([
        binary, "-c", str(cfg),
        "--no-step-log",
        "--no-warnings",
        "--collision.action", "teleport",
    ])

    # warm-up
    print(f"Warm-up: {warmup_steps} steps ({WARMUP_S:.0f} s) ...", flush=True)
    for _ in range(warmup_steps):
        traci.simulationStep()

    n_active = traci.vehicle.getIDCount()
    print(f"Collecting: {total_steps} steps ({sim_duration:.0f} s)  "
          f"active vehicles: {n_active}")
    print(f"Output → {out_csv}", flush=True)

    with open(out_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["t", "id", "x", "y", "speed", "angle", "lane"])

        for step in range(total_steps):
            traci.simulationStep()
            t = round(WARMUP_S + (step + 1) * SIM_STEP_S, 3)

            rows = []
            for vid in traci.vehicle.getIDList():
                x, y  = traci.vehicle.getPosition(vid)
                # Only collect vehicles inside the 2 km evaluation window
                if not (0.0 <= x <= ROAD_LENGTH_M):
                    continue
                speed = traci.vehicle.getSpeed(vid)
                angle = traci.vehicle.getAngle(vid)
                lane  = traci.vehicle.getLaneID(vid)
                rows.append([t, vid, f"{x:.3f}", f"{y:.3f}",
                              f"{speed:.3f}", f"{angle:.2f}", lane])
            writer.writerows(rows)

            if step % 500 == 0 or step == total_steps - 1:
                pct = 100 * (step + 1) / total_steps
                n_window = len(rows)
                print(f"  [{pct:5.1f}%] step {step+1}/{total_steps}  "
                      f"total={traci.vehicle.getIDCount()}  "
                      f"in_window={n_window}", flush=True)

    traci.close()
    print(f"\nDone. → {out_csv}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True, choices=list(SCENARIOS.keys()))
    parser.add_argument("--sim-duration", type=float, default=SIM_DURATION_S,
                        help=f"Override sim duration in seconds (default {SIM_DURATION_S})")
    parser.add_argument("--gui", action="store_true",
                        help="Open sumo-gui so you can watch while data is collected")
    args = parser.parse_args()
    run(args.scenario, args.sim_duration, gui=args.gui)


if __name__ == "__main__":
    main()

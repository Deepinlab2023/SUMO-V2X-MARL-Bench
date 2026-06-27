"""
preprocess.py – Generate SUMO-V2X-MARL-Bench topology datasets.

Usage
─────
    python3 scripts/preprocess.py           # generate K=4, 8, 16
    python3 scripts/preprocess.py --k 8     # generate only K=8

Output
──────
    data/processed/dataset_k4.csv
    data/processed/dataset_k8.csv
    data/processed/dataset_k16.csv

Columns
───────
    snapshot_id : unique integer per topology sample
    scenario    : 'etsi1' … 'etsi6'
    node_id     : 0 … (2K+3), consistent within one snapshot
    role        : 'V2I' | 'Tx' | 'Rx'
    x           : longitudinal position (m), road centre = 0, range [−1000, 1000]
    y           : lateral position (m), unchanged from simulation
    speed_ms    : speed (m/s)

Algorithm
─────────
    1. Load trace; convert x: x_user = x_sumo − 1000
    2. Subsample at 1 s intervals (every 10 frames at Δt = 100 ms)
    3. For each time step, try 5 window centres along the road
    4. Select 2K+4 vehicles nearest to each window centre (by |Δx|)
    5. Assign roles:
         4 randomly chosen  → V2I
         K randomly chosen  → Tx
         K remaining        → Rx candidates;
         each Tx claims its nearest available Rx (greedy nearest-neighbour)
    6. Collect until per-scenario target is reached, then move on
"""

import argparse
import csv
import random
from pathlib import Path

import pandas as pd

# ── Paths ───────────────────────────────────────────────────────────────────
REPO_ROOT = Path(__file__).parent.parent
RAW_DIR   = REPO_ROOT / "data" / "raw"
OUT_DIR   = REPO_ROOT / "data" / "processed"

# ── Coordinate system ───────────────────────────────────────────────────────
X_OFFSET = 1000.0       # x_user = x_sumo − X_OFFSET  (road ∈ [−1000, 1000])

# ── Sampling ────────────────────────────────────────────────────────────────
SAMPLE_FRAMES = 10      # keep every 10th frame → 1 s intervals at Δt = 100 ms

# ── Spatial windows (user coordinates) ─────────────────────────────────────
# 5 centres × 400 m coverage; window at 0 has BS (0, −35) directly below
WINDOW_CENTERS = [-800, -400, 0, 400, 800]

# ── Role configuration ──────────────────────────────────────────────────────
N_V2I = 4

# ── Dataset sizes and scenario weights ─────────────────────────────────────
WEIGHTS = {
    'etsi1': 10, 'etsi2': 15, 'etsi3': 15,
    'etsi4': 10, 'etsi5':  5, 'etsi6':  5,
}
W_SUM = sum(WEIGHTS.values())   # 60

K_TOTALS = {4: 30_000, 8: 60_000, 16: 60_000}

RANDOM_SEED = 42


# ── Helpers ─────────────────────────────────────────────────────────────────

def n_target(k: int, scenario: str) -> int:
    return round(K_TOTALS[k] * WEIGHTS[scenario] / W_SUM)


Y_SPLIT = 15.0   # e_N vehicles have y > 15; e_S vehicles have y < 15


def assign_roles(sel: pd.DataFrame, k: int, rng: random.Random) -> tuple:
    """
    Direction-aware role assignment (no cross-direction communication).

    Each direction contributes:
      • 2 V2I  (random from that direction)
      • K/2 Tx-Rx pairs  (sorted by x, then paired consecutively)

    Window must contain exactly K+2 vehicles per direction.
    Consecutive pairing prevents crossed links:
      sorted [v0, v1, v2, v3] → (v0,v1) and (v2,v3), never (v0,v2).

    Returns (roles, pair_ids):
      roles    – list of 'Tx'/'Rx'/'V2I' indexed by position in sel
      pair_ids – list of int; Tx and Rx in the same pair share the same id,
                 V2I nodes get -1
    """
    roles    = [''] * len(sel)
    pair_ids = [-1]  * len(sel)
    k_half   = k // 2   # pairs per direction
    pair_counter = 0

    for direction in ('N', 'S'):
        if direction == 'N':
            idx = sel.index[sel['y'] > Y_SPLIT].tolist()
        else:
            idx = sel.index[sel['y'] <= Y_SPLIT].tolist()

        # Random shuffle → pick 2 V2I
        rng.shuffle(idx)
        for i in idx[:2]:
            roles[i] = 'V2I'

        # Sort remaining K vehicles by x, pair consecutively
        pair_pool = sorted(idx[2:], key=lambda i: sel.at[i, 'x'])
        for p in range(k_half):
            a, b = pair_pool[2 * p], pair_pool[2 * p + 1]
            if rng.random() < 0.5:
                roles[a], roles[b] = 'Tx', 'Rx'
            else:
                roles[a], roles[b] = 'Rx', 'Tx'
            pair_ids[a] = pair_ids[b] = pair_counter
            pair_counter += 1

    return roles, pair_ids


# ── Per-scenario processing ─────────────────────────────────────────────────

def process_scenario(scenario: str, k: int,
                     n_needed: int, rng: random.Random) -> list:
    """
    Extract up to n_needed snapshots from one scenario's raw trace.

    Returns a list of snapshots; each snapshot is a list of (2K+4) dicts
    with keys: node_id, role, x, y, speed_ms.
    """
    path = RAW_DIR / f"{scenario}_trace.csv"
    print(f"    loading {path.name} ...", end=" ", flush=True)
    df = pd.read_csv(path, dtype={"id": str})
    print(f"{len(df):,} rows", flush=True)

    # Coordinate transform
    df["x"] = df["x"] - X_OFFSET

    # Subsample times
    all_times = sorted(df["t"].unique())
    sampled_times = all_times[::SAMPLE_FRAMES]
    print(f"    {len(sampled_times)} time steps × {len(WINDOW_CENTERS)} windows"
          f" = {len(sampled_times)*len(WINDOW_CENTERS):,} candidates", flush=True)

    # Group by time for O(1) frame access
    df_s = df[df["t"].isin(sampled_times)].copy()
    grouped = {t: g.reset_index(drop=True) for t, g in df_s.groupby("t")}

    # Shuffle time order for temporal diversity
    time_list = list(grouped.keys())
    rng.shuffle(time_list)

    # Need K+2 vehicles per direction (K for Tx-Rx pairs + 2 for V2I)
    n_per_dir = k + 2
    snapshots = []

    for t in time_list:
        if len(snapshots) >= n_needed:
            break
        frame = grouped[t]
        frame_N = frame[frame["y"] > Y_SPLIT]
        frame_S = frame[frame["y"] <= Y_SPLIT]

        for cx in WINDOW_CENTERS:
            if len(snapshots) >= n_needed:
                break
            # Select n_per_dir nearest vehicles from each direction
            sel_N = frame_N.loc[(frame_N["x"] - cx).abs()
                                 .nsmallest(n_per_dir).index]
            sel_S = frame_S.loc[(frame_S["x"] - cx).abs()
                                 .nsmallest(n_per_dir).index]
            if len(sel_N) < n_per_dir or len(sel_S) < n_per_dir:
                continue
            sel = pd.concat([sel_N, sel_S]).reset_index(drop=True)

            roles, pair_ids = assign_roles(sel, k, rng)
            n_veh = len(sel)
            snap = [
                {
                    "node_id":  nid,
                    "role":     roles[nid],
                    "pair_id":  pair_ids[nid],
                    "x":        round(float(sel.at[nid, "x"]),     3),
                    "y":        round(float(sel.at[nid, "y"]),     3),
                    "speed_ms": round(float(sel.at[nid, "speed"]), 3),
                }
                for nid in range(n_veh)
            ]
            snapshots.append(snap)

    if len(snapshots) < n_needed:
        print(f"    WARNING: only {len(snapshots)} collected (target {n_needed})")

    return snapshots


# ── Dataset builder ─────────────────────────────────────────────────────────

def build_dataset(k: int) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"dataset_k{k}.csv"

    rng = random.Random(RANDOM_SEED)
    all_rows: list = []
    snapshot_id = 0

    print(f"\n{'='*60}")
    print(f"  dataset_k{k}.csv  "
          f"(target {K_TOTALS[k]:,} snapshots, {2*k+N_V2I} veh/snapshot)")
    print(f"{'='*60}")

    for scenario in WEIGHTS:
        target = n_target(k, scenario)
        print(f"\n  [{scenario}]  target = {target:,}")
        snaps = process_scenario(scenario, k, target, rng)
        print(f"    → {len(snaps):,} snapshots collected")

        for snap in snaps:
            for row in snap:
                all_rows.append({"snapshot_id": snapshot_id,
                                  "scenario": scenario, **row})
            snapshot_id += 1

    print(f"\n  Writing {out_path.name}  "
          f"({snapshot_id:,} snapshots / {len(all_rows):,} rows) ...", flush=True)
    fields = ["snapshot_id", "scenario", "node_id", "role", "pair_id", "x", "y", "speed_ms"]
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"  Saved → {out_path}\n")


# ── Entry point ─────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description="Generate SUMO-V2X-MARL-Bench topology datasets.")
    ap.add_argument("--k", type=int, choices=[4, 8, 16],
                    help="Agent count to process (default: all three)")
    args = ap.parse_args()

    for k in ([args.k] if args.k else [4, 8, 16]):
        build_dataset(k)


if __name__ == "__main__":
    main()

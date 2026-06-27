"""
visualize_topology.py – Draw one topology snapshot from a processed dataset.

Usage
─────
    python3 scripts/visualize_topology.py --k 8
    python3 scripts/visualize_topology.py --k 16 --snapshot 42
    python3 scripts/visualize_topology.py --k 8 --scenario etsi3
    python3 scripts/visualize_topology.py --k 8 --out topo.png
"""

import argparse
import random
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.lines as mlines
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).parent.parent
DATA_DIR  = REPO_ROOT / "data" / "processed"

# Base station position (user coordinates)
BS_X, BS_Y = 0.0, -35.0

Y_SPLIT = 15.0   # N direction: y > Y_SPLIT; S direction: y <= Y_SPLIT

# Visual style
COLORS = {"V2I": "#F1C40F", "Tx": "#E74C3C", "Rx": "#3498DB"}
MARKERS = {"V2I": "D", "Tx": "^", "Rx": "o"}
SIZES   = {"V2I": 220, "Tx": 120, "Rx": 100}
ROAD_C  = "#2C3E50"
BG      = "#1C2833"
LINE_C  = "#FDFEFE"


# ── Tx→Rx matching (mirrors preprocess.py logic) ────────────────────────────

def match_tx_rx(snap: pd.DataFrame):
    """
    Reconstruct Tx→Rx pairs using the same logic as preprocess.py:
    split by direction (y > Y_SPLIT), sort by x, pair consecutively.
    """
    pairs = []
    for direction in ("N", "S"):
        sub = snap[snap["y"] > Y_SPLIT] if direction == "N" else snap[snap["y"] <= Y_SPLIT]
        pool = sub[sub["role"].isin(["Tx", "Rx"])].sort_values("x")
        idxs = pool.index.tolist()
        for i in range(0, len(idxs) - 1, 2):
            a, b = snap.loc[idxs[i]], snap.loc[idxs[i + 1]]
            pairs.append((a, b) if a["role"] == "Tx" else (b, a))
    return pairs


# ── Road background ─────────────────────────────────────────────────────────

def draw_road(ax, snap: pd.DataFrame, x_margin: float):
    y_N = snap[snap["y"] > 10]["y"].values
    y_S = snap[snap["y"] <= 10]["y"].values
    if len(y_N) == 0 or len(y_S) == 0:
        return

    half = 2.0
    y_N_lo, y_N_hi = y_N.min() - half, y_N.max() + half
    y_S_lo, y_S_hi = y_S.min() - half, y_S.max() + half
    x_lo = snap["x"].min() - x_margin
    x_hi = snap["x"].max() + x_margin
    width = x_hi - x_lo

    for y_lo, y_hi in [(y_N_lo, y_N_hi), (y_S_lo, y_S_hi)]:
        ax.add_patch(mpatches.Rectangle(
            (x_lo, y_lo), width, y_hi - y_lo, color=ROAD_C, zorder=0))
        for i in range(1, 3):
            y_line = y_lo + i * (y_hi - y_lo) / 3
            ax.axhline(y_line, color=LINE_C, lw=0.4,
                       ls=(0, (6, 4)), alpha=0.5, zorder=1)
        ax.axhline(y_lo, color=LINE_C, lw=0.8, alpha=0.6, zorder=1)
        ax.axhline(y_hi, color=LINE_C, lw=0.8, alpha=0.6, zorder=1)

    # Median strip
    med_lo = min(y_N_lo, y_S_hi)
    med_hi = max(y_N_lo, y_S_hi)
    if med_hi > med_lo:
        ax.add_patch(mpatches.Rectangle(
            (x_lo, med_lo), width, med_hi - med_lo,
            color="#1E8449", alpha=0.25, zorder=0))


# ── Main plot ───────────────────────────────────────────────────────────────

def plot_snapshot(snap: pd.DataFrame, snapshot_id: int, scenario: str, k: int,
                  out):
    pairs = match_tx_rx(snap)
    x_margin = 60.0

    # ── layout: fix to road area only, cap figure width ───────────────────
    x_lo  = snap["x"].min() - x_margin
    x_hi  = snap["x"].max() + x_margin
    y_lo  = snap["y"].min() - 10
    y_hi  = snap["y"].max() + 10

    fig_w = min(16, max(10, (x_hi - x_lo) / 60))
    fig_h = 5.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), facecolor=BG)
    ax.set_facecolor(BG)
    ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(y_lo, y_hi)
    ax.set_aspect("auto")

    # ── road ──────────────────────────────────────────────────────────────
    draw_road(ax, snap, x_margin)

    # ── BS label (axis-coordinates, never expands figure) ─────────────────
    ax.text(0.01, 0.04, "▲ BS at (0, −35)", transform=ax.transAxes,
            color="#2ECC71", fontsize=7.5, va="bottom", zorder=10)

    # ── Tx → Rx links ─────────────────────────────────────────────────────
    for tx, rx in pairs:
        ax.plot([tx["x"], rx["x"]], [tx["y"], rx["y"]],
                color="#E74C3C", lw=0.9, ls="--", alpha=0.55, zorder=3)



    # ── Vehicles ──────────────────────────────────────────────────────────
    for role in ["V2I", "Tx", "Rx"]:
        sub = snap[snap["role"] == role]
        ax.scatter(sub["x"], sub["y"],
                   c=COLORS[role], marker=MARKERS[role], s=SIZES[role],
                   edgecolors="white", linewidths=0.6,
                   zorder=7, label=f"{role} (n={len(sub)})")
        for _, row in sub.iterrows():
            ax.text(row["x"], row["y"] + 2.2,
                    f"{row['node_id']}",
                    color="white", fontsize=6, ha="center", va="bottom", zorder=9)

    # ── Speed annotation (Tx only) ────────────────────────────────────────
    for _, row in snap[snap["role"] == "Tx"].iterrows():
        ax.text(row["x"], row["y"] - 2.8,
                f"{row['speed_ms']*3.6:.0f}", color="#E74C3C",
                fontsize=5.5, ha="center", va="top", zorder=9, alpha=0.8)

    # ── Labels & legend ───────────────────────────────────────────────────
    ax.set_xlabel("x (m) — road centre = 0", color="white", fontsize=9)
    ax.set_ylabel("y (m)", color="white", fontsize=9)
    ax.tick_params(colors="white", labelsize=8)
    for spine in ax.spines.values():
        spine.set_edgecolor("#555")

    n_veh = 2 * k + 4
    ax.set_title(
        f"Snapshot #{snapshot_id}  |  scenario: {scenario}  |  K={k}  "
        f"({n_veh} vehicles: {N_V2I(k)} V2I + {k} Tx + {k} Rx)",
        color="white", fontsize=10, pad=8)

    legend = ax.legend(loc="upper right", fontsize=8,
                       framealpha=0.3, facecolor=BG, labelcolor="white")

    fig.tight_layout(pad=1.0)

    if out:
        fig.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
        print(f"Saved → {out}")
        plt.close(fig)
    else:
        plt.show()


def N_V2I(k):  # helper for title
    return 4


# ── Entry point ─────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description="Visualise one topology snapshot from a processed dataset.")
    ap.add_argument("--k",        type=int, choices=[4, 8, 16], required=True)
    ap.add_argument("--snapshot", type=int, default=None,
                    help="snapshot_id to draw (default: random)")
    ap.add_argument("--scenario", default=None,
                    choices=["etsi1","etsi2","etsi3","etsi4","etsi5","etsi6"],
                    help="Filter by scenario before sampling")
    ap.add_argument("--out",      default=None,
                    help="Output image path (default: topology_k{K}_{id}.png)")
    args = ap.parse_args()

    path = DATA_DIR / f"dataset_k{args.k}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} — run preprocess.py first.")

    df = pd.read_csv(path)

    if args.scenario:
        df = df[df["scenario"] == args.scenario]
        if df.empty:
            raise ValueError(f"No data for scenario {args.scenario}")

    if args.snapshot is None:
        sid = random.choice(df["snapshot_id"].unique().tolist())
    else:
        sid = args.snapshot

    snap = df[df["snapshot_id"] == sid].copy()
    if snap.empty:
        raise ValueError(f"snapshot_id {sid} not found.")

    scenario = snap["scenario"].iloc[0]
    print(f"Drawing snapshot {sid}  scenario={scenario}  K={args.k}  "
          f"({len(snap)} vehicles)")

    out = Path(args.out) if args.out else None
    plot_snapshot(snap, sid, scenario, args.k, out)


if __name__ == "__main__":
    main()

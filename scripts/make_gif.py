"""
Render a highway animation GIF from a trace CSV.

Usage:
    python3 scripts/make_gif.py --scenario etsi3
    python3 scripts/make_gif.py --scenario etsi1 --x-center 800 --x-width 400
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.animation import FuncAnimation, PillowWriter

REPO_ROOT = Path(__file__).parent.parent
DATA_DIR  = REPO_ROOT / "data" / "raw"

COLOR_N  = "#E74C3C"   # red  — eastbound
COLOR_S  = "#3498DB"   # blue — westbound
ROAD_C   = "#2C3E50"
MEDIAN_C = "#1E8449"
LINE_C   = "#FDFEFE"
BG       = "#1C2833"

VEH_LEN  = 5.0
VEH_WID  = 2.5
N_LANES  = 3


def load_frames(csv_path, x_lo, x_hi, t_lo, t_hi):
    frames = defaultdict(list)
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            t = float(row["t"])
            x = float(row["x"])
            if not (t_lo <= t <= t_hi and x_lo <= x <= x_hi):
                continue
            lane = row["lane"]
            if "e_N" in lane:
                d = "N"
            elif "e_S" in lane:
                d = "S"
            else:
                continue
            frames[round(t, 3)].append(
                (x, float(row["y"]), float(row["speed"]), d)
            )
    return dict(sorted(frames.items()))


def make_gif(scenario, x_center, x_width, t_start, t_end, fps, out):
    csv_path = DATA_DIR / f"{scenario}_trace.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"{csv_path} not found — run the simulation first.")

    x_lo, x_hi = x_center - x_width / 2, x_center + x_width / 2
    frames = load_frames(csv_path, x_lo, x_hi, t_start, t_end)
    times  = list(frames.keys())
    if not times:
        raise RuntimeError("No data in the specified range.")

    # --- auto-detect road y-extent from actual data ---
    all_y_N = [y for fr in frames.values() for (_, y, _, d) in fr if d == "N"]
    all_y_S = [y for fr in frames.values() for (_, y, _, d) in fr if d == "S"]

    half = 2.0  # half lane width (m), approximate
    y_N_lo, y_N_hi = min(all_y_N) - half, max(all_y_N) + half
    y_S_lo, y_S_hi = min(all_y_S) - half, max(all_y_S) + half
    PAD = 2.0
    y_bot = min(y_S_lo, y_N_lo) - PAD
    y_top = max(y_S_hi, y_N_hi) + PAD

    print(f"  {len(times)} frames | "
          f"e_N y=[{y_N_lo:.0f},{y_N_hi:.0f}]  e_S y=[{y_S_lo:.0f},{y_S_hi:.0f}]")

    # --- figure ---
    fig_w = max(8, x_width / 35)
    fig_h = 3.5
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), facecolor=BG)
    ax.set_facecolor(BG)
    ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(y_bot, y_top)
    ax.set_aspect("auto")
    ax.axis("off")

    # road bands
    for y_lo_r, y_hi_r in [(y_N_lo, y_N_hi), (y_S_lo, y_S_hi)]:
        ax.add_patch(mpatches.Rectangle(
            (x_lo, y_lo_r), x_hi - x_lo, y_hi_r - y_lo_r,
            color=ROAD_C, zorder=0))

    # median strip
    med_lo = min(y_N_lo, y_S_hi)
    med_hi = max(y_N_lo, y_S_hi)
    if med_hi > med_lo:
        ax.add_patch(mpatches.Rectangle(
            (x_lo, med_lo), x_hi - x_lo, med_hi - med_lo,
            color=MEDIAN_C, alpha=0.35, zorder=0))

    # lane lines (3 evenly spaced per road)
    for y_lo_r, y_hi_r in [(y_N_lo, y_N_hi), (y_S_lo, y_S_hi)]:
        w = y_hi_r - y_lo_r
        for i in range(1, N_LANES):
            y = y_lo_r + i * w / N_LANES
            ax.axhline(y, color=LINE_C, lw=0.4, ls=(0, (6, 4)), alpha=0.6, zorder=1)
        ax.axhline(y_lo_r, color=LINE_C, lw=0.8, alpha=0.7, zorder=1)
        ax.axhline(y_hi_r, color=LINE_C, lw=0.8, alpha=0.7, zorder=1)

    # legend
    handles = [
        mpatches.Rectangle((0,0),1,1, color=COLOR_N, label="Eastbound"),
        mpatches.Rectangle((0,0),1,1, color=COLOR_S, label="Westbound"),
    ]
    ax.legend(handles=handles, loc="upper right", fontsize=7,
              framealpha=0.3, facecolor=BG, labelcolor="white")

    title = ax.text(x_lo + 10, y_top - 0.5, f"{scenario.upper()}  t = {times[0]:.1f} s",
                    color="white", fontsize=8, va="top", fontfamily="monospace", zorder=10)

    car_patches = []

    def update(fi):
        for p in car_patches:
            p.remove()
        car_patches.clear()
        t = times[fi]
        title.set_text(f"{scenario.upper()}  t = {t:.1f} s")
        for (x, y, speed, d) in frames[t]:
            dx = VEH_LEN * 0.5 if d == "N" else -VEH_LEN * 0.5
            p = mpatches.FancyArrow(
                x, y, dx, 0,
                width=VEH_WID, head_width=VEH_WID * 1.1,
                head_length=abs(dx), length_includes_head=True,
                color=COLOR_N if d == "N" else COLOR_S,
                alpha=0.92, zorder=5,
            )
            ax.add_patch(p)
            car_patches.append(p)
        return car_patches + [title]

    ani = FuncAnimation(fig, update, frames=len(times), interval=1000/fps, blit=False)
    ani.save(str(out), writer=PillowWriter(fps=fps), dpi=120)
    plt.close(fig)
    print(f"  Saved → {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario",  required=True)
    ap.add_argument("--x-center",  type=float, default=1000.0)
    ap.add_argument("--x-width",   type=float, default=400.0)
    ap.add_argument("--t-start",   type=float, default=60.0)
    ap.add_argument("--t-end",     type=float, default=70.0)
    ap.add_argument("--fps",       type=int,   default=10)
    ap.add_argument("--out",       type=str,   default=None)
    args = ap.parse_args()
    out = Path(args.out) if args.out else REPO_ROOT / f"{args.scenario}_animation.gif"
    print(f"Rendering {args.scenario}  "
          f"x=[{args.x_center-args.x_width/2:.0f},{args.x_center+args.x_width/2:.0f}]  "
          f"t=[{args.t_start},{args.t_end}]")
    make_gif(args.scenario, args.x_center, args.x_width,
             args.t_start, args.t_end, args.fps, out)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
plot_ensemble.py
================
Draw the figure for the majority-vote section: does combining several fuzzy
hashes beat the best single one?

Two panels, because the answer has two parts.

  Left   which pairs each algorithm misses, rows ordered by how many and
         columns by how many algorithms miss them. If the failures were
         independent the red would scatter; instead it forms a staircase,
         because the sets nest.

  Right  every combination of relaxed threshold and vote count, plotted as
         false accepts against pairs recognised. This is the decisive panel:
         an ensemble is worth having only if some point sits above and to the
         left of the best single algorithm, and the reader can check that
         directly rather than take it on trust.

The computation lives in ensemble_vote.py and is imported rather than
repeated, so the figure and the tables cannot disagree.

    python3 poc/plot_ensemble.py
    python3 poc/plot_ensemble.py --out results/ensemble_vote
"""

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                                    # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import ensemble_vote as EV                                         # noqa: E402

TEAL, RUST, INK, MID = "#0F7B6C", "#C4622D", "#1B2A33", "#5A6B73"
PALE, LINE = "#DDE6E4", "#D6DDE0"


def panel_nesting(ax, miss, total):
    # Rows are drawn bottom-up by matplotlib, so `reverse=True` puts the
    # algorithm with the MOST failures at the bottom and the best at the top.
    # The subtitle is derived from that ordering rather than written by hand,
    # because it has twice been left describing the previous arrangement.
    order = sorted(EV.ALGOS, key=lambda a: len(miss[a]), reverse=True)
    best = order[-1]                       # fewest failures, drawn topmost
    nests = all(miss[best] <= miss[a] for a in EV.ALGOS if a != best)
    # columns ordered by how many algorithms miss the pair, so nesting reads
    # as a staircase rather than as noise
    pairs = sorted(total, key=lambda pr: sum(pr in miss[a] for a in EV.ALGOS))
    for i, a in enumerate(order):
        for j, pr in enumerate(pairs):
            ax.add_patch(plt.Rectangle((j, i), 0.9, 0.8,
                         facecolor=RUST if pr in miss[a] else PALE))
        ax.text(-0.8, i + 0.4, f"{a}  ({len(miss[a])})", ha="right",
                va="center", fontsize=9.5, color=INK)
    ax.set_xlim(-14, len(pairs))
    ax.set_ylim(-0.4, len(order))
    ax.set_xlabel(f"the {len(total)} same-software pairs", fontsize=10, color=MID)
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    sub = (f"red = missed; the {len(miss[best])} pairs {best} misses (top row) are "
           f"missed by every algorithm below"
           if nests else
           "red = missed; failures overlap only partially")
    ax.set_title("Failures nest rather than differ\n" + sub,
                 fontsize=11, color=INK, pad=10)


def panel_vote(ax, rows):
    ks = sorted({k for _, k, _, _, _, _ in rows})
    cmap = plt.get_cmap("viridis")
    for k in ks:
        pts = sorted((fp, tp) for p, kk, tp, n, fp, nc in rows if kk == k)
        ax.plot([x for x, _ in pts], [y for _, y in pts], "o-", ms=5, lw=1.2,
                color=cmap((k - 1) / max(1, len(ks) - 1)), label=f"k={k}")
    ref = max(tp for p, k, tp, n, fp, nc in rows if fp == 0)
    n_same = rows[0][3]
    n_ctrl = rows[0][5]
    ax.axhline(ref, ls="--", lw=1.2, color=RUST, zorder=1)
    ax.plot([0], [ref], "*", ms=18, color=RUST, zorder=5)
    ax.annotate(f"best single algorithm\n{ref}/{n_same} at zero false accepts",
                xy=(0, ref), xytext=(0.22 * n_ctrl, ref - 13), fontsize=9,
                color=RUST, arrowprops=dict(arrowstyle="->", color=RUST, lw=1))
    ax.set_xlabel(f"control pairs wrongly accepted (of {n_ctrl})",
                  fontsize=10, color=MID)
    ax.set_ylabel(f"same-software pairs recognised (of {n_same})",
                  fontsize=10, color=MID)
    ax.set_title("No vote setting reaches the upper-left corner\n"
                 "each line is one vote threshold, swept over relaxations",
                 fontsize=11, color=INK, pad=10)
    ax.legend(fontsize=8.5, frameon=False, loc="lower right")
    ax.grid(alpha=0.25, lw=0.6); ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(LINE)
    ax.tick_params(labelsize=9, colors=MID)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="poc/results/all_results_v2.json")
    ap.add_argument("--out", default="poc/results/ensemble_vote")
    a = ap.parse_args()

    D = EV.load(a.json)
    miss, total = EV.compute_nesting(D)
    rows, _ = EV.compute_vote(D)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.4, 5.0),
                                   gridspec_kw={"width_ratios": [1.15, 1]})
    panel_nesting(ax1, miss, total)
    panel_vote(ax2, rows)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        f = ROOT / f"{a.out}.{ext}"
        f.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(f, dpi=200 if ext == "png" else None,
                    bbox_inches="tight", facecolor="white")
        print("written:", f.relative_to(ROOT))


if __name__ == "__main__":
    main()

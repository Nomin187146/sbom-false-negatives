#!/usr/bin/env python3
"""
ensemble_vote.py
================
Does running several fuzzy hashes and taking a majority vote beat the best
single algorithm?

The idea is standard and worth testing: independent classifiers that fail on
different inputs can be combined into one that fails on fewer. The question is
whether these classifiers are independent. They are not all looking at
different things — every algorithm here consumes the same input, the .text
mnemonic stream, and differs only in how it compresses it.

Two experiments:

  1. NESTING. Which pairs does each algorithm miss, and do those sets overlap
     or nest? If the failures nest, voting cannot help, because adding a voter
     only adds an opinion that is wrong wherever the better one already was.

  2. RELAXED THRESHOLDS. The obvious test is unfair to the ensemble: at each
     algorithm's own control-derived threshold no control is ever accepted, so
     there are no false positives for a vote to remove and voting can only lose
     recall. The fairer test loosens every threshold to admit some controls,
     then asks whether the vote filters them back out while keeping the extra
     same-software pairs. That is the case in which an ensemble genuinely wins,
     so it is the case that has to be checked before concluding it does not.

    python3 poc/ensemble_vote.py
    python3 poc/plot_ensemble.py      draws the figure
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ["bins", "libs", "debian_vs_fedora", "compiled_vs_apt"]
SHORT = {"bins": "Deb/Ubu bins", "libs": "Deb/Ubu libs",
         "debian_vs_fedora": "Deb/Fedora", "compiled_vs_apt": "source/apt"}
ALGOS = ["ngram-fh", "LZJD", "TLSH", "TLSH/xlen", "Nilsimsa"]


def load(path="poc/results/all_results_v2.json"):
    return json.loads((ROOT / path).read_text())


def pull(D, corpus, algo, enc="ascii"):
    """Same-software scores by package, control scores by pair, and direction."""
    same = {p["package"]: p["score"] for p in D["code_pairs"]
            if p["corpus"] == corpus and p["algorithm"] == algo
            and p["encoding"] == enc and p["score"] is not None}
    ctrl = {c["pair"]: c["score"] for c in D["code_controls"]
            if c["corpus"] == corpus and c["algorithm"] == algo
            and c["encoding"] == enc and c["score"] is not None}
    t = next(x for x in D["thresholds"] if x["corpus"] == corpus
             and x["algorithm"] == algo and x["encoding"] == enc)
    return same, ctrl, t["direction"] == "lower"


def percentile(vals, p):
    """The p-th percentile by nearest rank; p=100 is the maximum."""
    s = sorted(vals)
    if not s:
        return None
    i = min(len(s) - 1, max(0, int(round((p / 100) * len(s) + 0.5)) - 1))
    return s[i]


def accepts(score, thr, lower):
    return (score < thr) if lower else (score > thr)


# ---------------------------------------------------------------------------
# 1. do the failures nest?
# ---------------------------------------------------------------------------

def compute_nesting(D):
    """Which pairs each algorithm misses at its own operating threshold."""
    miss = {a: set() for a in ALGOS}
    total = set()
    for c in DATASETS:
        for a in ALGOS:
            same, ctrl, lower = pull(D, c, a)
            thr = min(ctrl.values()) if lower else max(ctrl.values())
            for pkg, sc in same.items():
                total.add((c, pkg))
                if not accepts(sc, thr, lower):
                    miss[a].add((c, pkg))
    return miss, total


def experiment_nesting(D):
    miss, total = compute_nesting(D)
    print("=" * 78)
    print("1  WHICH PAIRS EACH ALGORITHM MISSES")
    print("=" * 78)
    print(f"{'algorithm':14}{'misses':>8}{'recognised':>13}")
    print("-" * 78)
    for a in ALGOS:
        print(f"{a:14}{len(miss[a]):>8}{len(total) - len(miss[a]):>9}/{len(total)}")

    print(f"\n{'containment: is the row a subset of the column?':<78}")
    print(f"{'':14}" + "".join(f"{a[:10]:>12}" for a in ALGOS))
    print("-" * 78)
    for a in ALGOS:
        cells = []
        for b in ALGOS:
            if a == b:
                cells.append("-")
            elif miss[a] <= miss[b]:
                cells.append("yes")
            else:
                cells.append(f"{len(miss[a] & miss[b])}/{len(miss[a])}")
        print(f"{a:14}" + "".join(f"{c:>12}" for c in cells))
    return miss, total


# ---------------------------------------------------------------------------
# 2. voting, at strict and at relaxed thresholds
# ---------------------------------------------------------------------------

def compute_vote(D, percentiles=(100, 98, 95, 90, 80)):
    """(p, k, recognised, n_same, false_accepts, n_ctrl) for every setting."""
    rows, best = [], {}
    for p in percentiles:
        same_votes, ctrl_votes = {}, {}
        for c in DATASETS:
            for a in ALGOS:
                same, ctrl, lower = pull(D, c, a)
                thr = percentile(list(ctrl.values()), 100 - p if lower else p)
                for pkg, sc in same.items():
                    k = (c, pkg)
                    same_votes[k] = same_votes.get(k, 0) + accepts(sc, thr, lower)
                for pair, sc in ctrl.items():
                    k = (c, pair)
                    ctrl_votes[k] = ctrl_votes.get(k, 0) + accepts(sc, thr, lower)
        if p == 100:
            for a in ALGOS:
                tp = fp = 0
                for c in DATASETS:
                    same, ctrl, lower = pull(D, c, a)
                    thr = min(ctrl.values()) if lower else max(ctrl.values())
                    tp += sum(1 for x in same.values() if accepts(x, thr, lower))
                    fp += sum(1 for x in ctrl.values() if accepts(x, thr, lower))
                best[a] = (tp, fp)
        for k in range(1, len(ALGOS) + 1):
            rows.append((p, k,
                         sum(1 for v in same_votes.values() if v >= k),
                         len(same_votes),
                         sum(1 for v in ctrl_votes.values() if v >= k),
                         len(ctrl_votes)))
    return rows, best


def experiment_vote(D, percentiles=(100, 98, 95, 90, 80)):
    print("\n" + "=" * 78)
    print("2  MAJORITY VOTE, AS THE PER-ALGORITHM THRESHOLD IS RELAXED")
    print("=" * 78)
    print(f"{'p':>5}{'k':>4}{'recognised':>14}{'false accepts':>16}{'':4}{'verdict':<20}")
    print("-" * 78)

    best_single = None
    rows = []
    for p in percentiles:
        # votes per same-software pair and per control pair, across datasets
        same_votes, ctrl_votes = {}, {}
        for c in DATASETS:
            for a in ALGOS:
                same, ctrl, lower = pull(D, c, a)
                thr = percentile(list(ctrl.values()), 100 - p if lower else p)
                for pkg, sc in same.items():
                    key = (c, pkg)
                    same_votes[key] = same_votes.get(key, 0) + accepts(sc, thr, lower)
                for pair, sc in ctrl.items():
                    key = (c, pair)
                    ctrl_votes[key] = ctrl_votes.get(key, 0) + accepts(sc, thr, lower)
        n_same, n_ctrl = len(same_votes), len(ctrl_votes)

        # the single best algorithm at this same p, for comparison
        if best_single is None or p == 100:
            hits = {}
            for a in ALGOS:
                tp = fp = 0
                for c in DATASETS:
                    same, ctrl, lower = pull(D, c, a)
                    thr = percentile(list(ctrl.values()), 100 - p if lower else p)
                    tp += sum(1 for s in same.values() if accepts(s, thr, lower))
                    fp += sum(1 for s in ctrl.values() if accepts(s, thr, lower))
                hits[a] = (tp, fp)
            best_single = hits

        for k in range(1, len(ALGOS) + 1):
            tp = sum(1 for v in same_votes.values() if v >= k)
            fp = sum(1 for v in ctrl_votes.values() if v >= k)
            rows.append((p, k, tp, n_same, fp, n_ctrl))
            note = ""
            if p == 100 and k == 1:
                note = "= best single algorithm"
            print(f"{p:>5}{k:>4}{tp:>8}/{n_same:<5}{fp:>10}/{n_ctrl:<5}{'':4}{note:<20}")
        print()

    # the comparison that decides it
    print("-" * 78)
    ref_tp = max(t for t, f in best_single.values() if f == 0) if best_single else 0
    winners = [(p, k, tp, fp) for p, k, tp, n, fp, nc in rows if fp == 0 and tp > ref_tp]
    print(f"Best single algorithm with no false accepts: {ref_tp} pairs.")
    if winners:
        print("Vote settings that beat it with no false accepts:")
        for p, k, tp, fp in winners:
            print(f"   p={p} k={k}: {tp} pairs")
    else:
        print("No relaxed-threshold, vote-count combination recognises more pairs")
        print("than the best single algorithm without admitting a control.")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="poc/results/all_results_v2.json")
    a = ap.parse_args()
    D = load(a.json)
    experiment_nesting(D)
    experiment_vote(D)


if __name__ == "__main__":
    main()

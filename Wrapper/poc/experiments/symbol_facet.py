#!/usr/bin/env python3
"""
symbol_facet.py
===============
Measure the one facet the chapter describes but does not collect.

The method section lists five facets and reports four. Symbols were left out
on the belief that the distribution references are stripped and therefore
carry no symbol names. That is wrong: `strip` removes .symtab but must leave
.dynsym, because the dynamic loader needs it, so the names a binary imports
and exports survive. This script measures what that facet would contribute.

It deliberately does NOT modify collect_all_results.py or all_results_v2.json.
The existing results are read to find out which pairs the collected facets
already recognise, and the symbol scores are computed alongside, so the
question it answers is the only one that matters for the chapter:

    does the symbol facet recognise any pair that code and strings miss?

Everything follows the study's existing conventions. Containment is the
measure, matching the other set facets. The threshold is the worst control in
the same dataset. Controls are every pair of different packages except those
from one upstream project, so that a tool is never compared with its own
library.

    python3 poc/symbol_facet.py
    python3 poc/symbol_facet.py --json results/symbol_facet.json
"""

import argparse
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))

import multi_facet_fuzzy as mf                                  # noqa: E402
import confirm_algos as CA                                      # noqa: E402
from collect_all_results import CORPORA                         # noqa: E402


def pairs_in(d: Path, va: str, vb: str):
    return sorted({p.name.split("__")[0] for p in d.iterdir()
                   if "__" in p.name and p.name != "versions.csv"
                   and (d / f"{p.name.split('__')[0]}__{va}").is_file()
                   and (d / f"{p.name.split('__')[0]}__{vb}").is_file()})


def collect(corpus, va, vb):
    """Symbol sets, the control-derived threshold, and each pair's score."""
    d = HERE.parents[1] / "poc" / "datasets" / corpus
    if not d.is_dir():
        return None
    pkgs = pairs_in(d, va, vb)
    syms = {}
    for n in pkgs:
        for v in (va, vb):
            syms[(n, v)] = mf.extract_symbol_set(str(d / f"{n}__{v}"))

    # controls: different packages, same variant, excluding same-project pairs
    combos = [(x, y) for x, y in itertools.combinations(pkgs, 2)
              if not CA.same_project(x, y)]
    ctrl = {}
    for x, y in combos:
        if syms[(x, vb)] and syms[(y, vb)]:
            ctrl[f"{x}/{y}"] = mf.set_overlap(syms[(x, vb)],
                                              syms[(y, vb)])["containment"]
    if not ctrl:
        return None
    tau = max(ctrl.values())

    rows = {}
    for n in pkgs:
        a, b = syms[(n, va)], syms[(n, vb)]
        if not a or not b:
            rows[n] = {"score": None, "count_a": 0, "count_b": 0}
            continue
        rows[n] = {"score": mf.set_overlap(a, b)["containment"],
                   "count_a": len(a), "count_b": len(b)}
    return {"threshold": tau, "controls": ctrl, "pairs": rows,
            "n_controls": len(ctrl)}


def existing_facets(path="poc/results/all_results_v2.json"):
    """What the collected facets already decide, per (corpus, package)."""
    f = ROOT / path
    if not f.is_file():
        return {}
    D = json.loads(f.read_text())
    return {(r["corpus"], r["package"]): r for r in D.get("facets", [])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="poc/results/symbol_facet.json")
    a = ap.parse_args()

    prior = existing_facets()
    out, total, recog = {}, 0, 0
    rescued, agree, worse = [], 0, 0

    print("=" * 84)
    print("THE SYMBOL FACET, MEASURED")
    print("=" * 84)
    print(f"  {'dataset':20}{'recognised':>12}{'threshold':>11}"
          f"{'same-software range':>24}{'symbols/file':>14}")
    print("-" * 84)

    for corpus, va, vb, _ in CORPORA:
        r = collect(corpus, va, vb)
        if r is None:
            print(f"  {corpus:20}  missing or unreadable")
            continue
        out[corpus] = r
        scores = [v["score"] for v in r["pairs"].values() if v["score"] is not None]
        counts = [v["count_a"] for v in r["pairs"].values() if v["count_a"]]
        ok = [n for n, v in r["pairs"].items()
              if v["score"] is not None and v["score"] > r["threshold"]]
        total += len(r["pairs"])
        recog += len(ok)
        print(f"  {corpus:20}{len(ok):>7}/{len(r['pairs']):<4}"
              f"{r['threshold']:>11}"
              f"{min(scores):>15}–{max(scores):<8}"
              f"{min(counts):>7}–{max(counts):<6}")

        for n, v in r["pairs"].items():
            p = prior.get((corpus, n))
            if p is None:
                continue
            sym_ok = v["score"] is not None and v["score"] > r["threshold"]
            others_ok = p.get("decided_by") not in (None, "", "NONE")
            if sym_ok and not others_ok:
                rescued.append((corpus, n, v["score"], r["threshold"]))
            elif sym_ok and others_ok:
                agree += 1
            elif not sym_ok and others_ok:
                worse += 1

    print("-" * 84)
    print(f"  overall {recog}/{total} recognised at zero false accepts\n")

    print("=" * 84)
    print("DOES IT ADD ANYTHING THE COLLECTED FACETS MISS?")
    print("=" * 84)
    print(f"  symbols and the existing facets both recognise   {agree}")
    print(f"  existing facets recognise, symbols do not        {worse}")
    print(f"  SYMBOLS RECOGNISE, EXISTING FACETS DO NOT        {len(rescued)}")
    if rescued:
        for c, n, s, t in rescued:
            print(f"     {c:20}{n:16}score {s} vs threshold {t}")
        print("\n  These are pairs the chapter currently reports as unrecognised.")
    else:
        print("\n  The symbol facet recognises nothing the collected facets miss,")
        print("  so adding it would not change any claim in the chapter.")

    f = ROOT / a.json
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=1))
    print(f"\n  written {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

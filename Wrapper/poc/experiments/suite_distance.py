#!/usr/bin/env python3
"""
suite_distance.py
=================
Does a similarity score track how far apart two builds are?

version_ranking.py asked whether the correct *version* ranks first, and got a
mixed answer: on Ubuntu 24.04 targets the code facet chose the newest Debian
suite every time, regardless of which version was correct. That could mean the
measure has no ordering, or it could mean it has an ordering that follows
something other than the version. This script separates the two.

The design uses only material extract_versions.sh already produced, and never
compares a binary with itself. For each package, each Debian suite is taken as
the target and its own reference is dropped, leaving one adjacent suite and one
distant one:

    target bullseye   ->   near bookworm,  far trixie
    target trixie     ->   near bookworm,  far bullseye

bookworm as target is skipped: both remaining suites are one step away, so
there is no correct answer to have.

The question is then simply whether the adjacent suite scores higher than the
distant one, which a coin would get right half the time.

WHAT MAKES THIS MORE THAN A DISTANCE CHECK is the last table. A few packages
carry the *same upstream version* in all three suites --- bzip2 is 1.0.8
throughout --- so for those comparisons the version is held constant and only
the build differs. If the adjacent suite still wins there, the score is
responding to build proximity rather than to version, which is what the Ubuntu
result looked like and what this measures directly.

Two caveats belong with any result from this script. A Debian suite changes its
packages and its toolchain together, so "build distance" here is a bundle and
not a single variable. And the version-held-constant subset is small; it is
reported separately rather than folded into the headline count so its size
stays visible.

    bash poc/extract_versions.sh        # first, needs docker
    python3 poc/suite_distance.py
"""

import argparse
import csv
import json
import re
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERS = ROOT / "poc" / "datasets" / "versions"
sys.path.insert(0, str(ROOT / "wrapper" / "src"))
sys.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))

import multi_facet_fuzzy as mf                                    # noqa: E402

SUITE_ORDER = ["bullseye", "bookworm", "trixie"]

# target -> (adjacent, distant). bookworm is absent by design: it sits between
# the other two, so neither remaining suite is nearer.
PROBES = [
    ("bullseye", "bookworm", "trixie"),
    ("trixie",   "bookworm", "bullseye"),
]

FACETS = ["ngfh_mnemonic", "tlsh_mnemonic", "strings"]


def upstream(version: str) -> str:
    v = version.split(":", 1)[1] if ":" in version else version
    v = v.split("-", 1)[0]
    return re.sub(r"\+really.*$", "", v).strip()


def scores(a: Path, b: Path) -> dict:
    """All three facets as 'higher is more alike', so one comparison suffices."""
    ma, mb = (mf.text_mnemonic_stream(str(a)), mf.text_mnemonic_stream(str(b)))
    ngfh = mf.ngfh_similarity(ma, mb) if ma and mb else None
    d = mf.tlsh_distance(ma, mb) if ma and mb else None
    ov = mf.set_overlap(mf.extract_string_set(str(a)),
                        mf.extract_string_set(str(b)))
    c = ov.get("containment")
    return {
        "ngfh_mnemonic": ngfh,
        # TLSH is a distance; negated so every facet points the same way.
        "tlsh_mnemonic": -d if isinstance(d, (int, float)) else None,
        "strings": c if isinstance(c, (int, float)) else None,
    }


def binomial_tail(k: int, n: int, p: float = 0.5) -> float:
    """P(X >= k) for X ~ Binomial(n, p). Chance here is a coin toss."""
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def collect():
    manifest = VERS / "versions.csv"
    if not manifest.is_file():
        sys.exit(f"no manifest at {manifest}\nrun: bash poc/extract_versions.sh")

    versions = {}
    for r in csv.DictReader(manifest.open()):
        versions.setdefault(r["binary"], {})[r["label"]] = upstream(r["version"])

    rows, skipped = [], []
    for binary in sorted(versions):
        have = versions[binary]
        if not all(s in have for s in SUITE_ORDER):
            skipped.append((binary, "not present in all three suites"))
            continue
        for target, near, far in PROBES:
            paths = {k: VERS / k / binary for k in (target, near, far)}
            if not all(p.is_file() for p in paths.values()):
                skipped.append((f"{binary} ({target})", "a binary is missing"))
                continue
            s_near = scores(paths[target], paths[near])
            s_far = scores(paths[target], paths[far])
            rows.append({
                "binary": binary,
                "target": target, "near": near, "far": far,
                "versions": {k: have[k] for k in (target, near, far)},
                # True when the two candidates carry the same upstream version,
                # so that only the build differs between them.
                "version_held": have[near] == have[far],
                "near_scores": s_near, "far_scores": s_far,
                "near_wins": {f: (None if s_near[f] is None or s_far[f] is None
                                  else s_near[f] > s_far[f]) for f in FACETS},
            })
    return rows, skipped


def report(rows, skipped, out_path):
    print(f"\n{'package':10}{'target':10}{'near':10}{'far':10}"
          f"{'ngfh':>14}{'tlsh':>13}{'strings':>11}   versions")
    print("-" * 108)
    for r in rows:
        n, f_ = r["near_scores"], r["far_scores"]
        mark = "=" if r["version_held"] else " "
        print(f"{r['binary']:10}{r['target']:10}{r['near']:10}{r['far']:10}"
              f"{n['ngfh_mnemonic']:7.1f}/{f_['ngfh_mnemonic']:<6.1f}"
              f"{n['tlsh_mnemonic']:6.0f}/{f_['tlsh_mnemonic']:<6.0f}"
              f"{n['strings']:5}/{f_['strings']:<5}{mark}  "
              f"{r['versions'][r['near']]} vs {r['versions'][r['far']]}")

    print("\n" + "=" * 108)
    print("Does the ADJACENT suite score higher than the DISTANT one?")
    print("=" * 108)
    print(f"  {'facet':16}{'adjacent wins':>15}{'p (coin toss)':>16}")
    print("  " + "-" * 45)
    summary = {}
    for f in FACETS:
        vals = [r["near_wins"][f] for r in rows if r["near_wins"][f] is not None]
        k, n = sum(vals), len(vals)
        summary[f] = {"wins": k, "n": n, "p": binomial_tail(k, n) if n else None}
        p = f"{binomial_tail(k, n):.2e}" if n else "n/a"
        print(f"  {f:16}{f'{k}/{n}':>15}{p:>16}")

    held = [r for r in rows if r["version_held"]]
    print(f"\n  version held constant ({len(held)} comparisons, only build differs):")
    for f in FACETS:
        vals = [r["near_wins"][f] for r in held if r["near_wins"][f] is not None]
        k, n = sum(vals), len(vals)
        summary[f]["version_held"] = {"wins": k, "n": n}
        print(f"    {f:16}{f'{k}/{n}':>10}")

    if skipped:
        print(f"\n  not compared ({len(skipped)}):")
        for what, why in skipped:
            print(f"    {what:22} {why}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(
        {"suites": SUITE_ORDER, "probes": PROBES,
         "summary": summary, "rows": rows, "skipped": skipped}, indent=1))
    print(f"\n  written {out_path.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="poc/results/suite_distance.json")
    a = ap.parse_args()
    rows, skipped = collect()
    if not rows:
        sys.exit("nothing to compare")
    report(rows, skipped, ROOT / a.out)


if __name__ == "__main__":
    main()

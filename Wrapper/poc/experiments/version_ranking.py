#!/usr/bin/env python3
"""
version_ranking_targets.py
==========================
Version ranking against TWO
kinds of target so the two can be compared side by side.

    references   source builds v1,v2,v3   poc/source_ladder/   (default -O2/-O3)
    target: apt  distribution apt build   poc/versions/<suite>/
    target: src  second source build      poc/source_targets/  (-O1)

For each package the three references are fixed. Each target is scored against
all three, and the question is whether the correct version ranks first. The two
target types differ only in how far the target sits from its own-version
reference:

  apt   a real, uncontrolled build gap --- Debian's toolchain and flags.
  src   a single controlled knob --- the same source and compiler, -O1 not -O2,
        so the target is not byte-identical to its reference (which would make
        the diagonal a trivial self-match) but differs in one nameable way.

The src target is the cleaner isolation: same source tree, same container, same
compiler, one optimisation level apart. The apt target is the more realistic
one. Reading them together shows whether the string facet's advantage over the
code facets holds as the build gap widens from one flag to a whole distribution.

    bash poc/datasets/build_source_ladder.sh      # references     (needs Docker)
    bash poc/datasets/extract_versions.sh         # apt targets    (needs Docker)
    bash poc/datasets/build_source_targets.sh     # src -O1 targets (needs Docker)
    python3 poc/experiments/version_ranking.py
"""

import argparse
import csv
import json
import re
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "wrapper" / "src"))
sys.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))

import multi_facet_fuzzy as mf                                    # noqa: E402

LADDER = ROOT / "poc" / "datasets" / "source_ladder"
VERS = ROOT / "poc" / "datasets" / "versions"
SRC_TARGETS = ROOT / "poc" / "datasets" / "source_targets"

SUITES = ["bullseye", "bookworm", "trixie"]
FACETS = ["ngfh_mnemonic", "tlsh_mnemonic", "strings"]


def upstream(version: str) -> str:
    """The upstream part of a Debian version string."""
    v = version.split(":", 1)[1] if ":" in version else version
    v = v.split("-", 1)[0]
    v = re.sub(r"\+really.*$", "", v)
    v = re.sub(r"\+dfsg\d*$", "", v)
    return v.strip()


def scores(a: Path, b: Path) -> dict:
    """All three facets, every one as 'higher is more alike'."""
    ma, mb = mf.text_mnemonic_stream(str(a)), mf.text_mnemonic_stream(str(b))
    d = mf.tlsh_distance(ma, mb) if ma and mb else None
    ov = mf.set_overlap(mf.extract_string_set(str(a)),
                        mf.extract_string_set(str(b)))
    c = ov.get("containment")
    return {
        "ngfh_mnemonic": mf.ngfh_similarity(ma, mb) if ma and mb else None,
        "tlsh_mnemonic": -d if isinstance(d, (int, float)) else None,
        "strings": c if isinstance(c, (int, float)) else None,
    }


def load_references():
    """binary -> {version: path} from build_source_ladder.sh."""
    if not LADDER.is_dir():
        sys.exit(f"no source ladder at {LADDER}\n"
                 f"run: bash poc/datasets/build_source_ladder.sh")
    out = {}
    for pkg_dir in sorted(LADDER.iterdir()):
        if not pkg_dir.is_dir():
            continue
        for f in sorted(pkg_dir.iterdir()):
            if f.is_file():
                out.setdefault(pkg_dir.name, {})[f.name] = f
    return out


def binomial_tail(k, n, p=1 / 3):
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def load_apt_targets():
    """binary -> {upstream_version: path} from extract_versions.sh."""
    f = VERS / "versions.csv"
    if not f.is_file():
        return {}
    out = {}
    for r in csv.DictReader(f.open()):
        if r["label"] not in SUITES:
            continue
        p = VERS / r["label"] / r["binary"]
        if p.is_file():
            out.setdefault(r["binary"], {})[upstream(r["version"])] = p
    return out


def load_dir_targets(root):
    """binary -> {version: path} for a source_ladder-shaped directory."""
    if not root.is_dir():
        return {}
    out = {}
    for pkg_dir in sorted(root.iterdir()):
        if not pkg_dir.is_dir():
            continue
        for f in sorted(pkg_dir.iterdir()):
            if f.is_file():
                out.setdefault(pkg_dir.name, {})[f.name] = f
    return out


def rank(target_path, refs_by_version, correct_version):
    """One target vs three references, per facet: did the correct version win?"""
    versions = sorted(refs_by_version)
    sc = {v: scores(target_path, refs_by_version[v]) for v in versions}
    ci = versions.index(correct_version)
    verdict = {}
    for f in FACETS:
        vals = {v: sc[v][f] for v in versions}
        if any(x is None for x in vals.values()):
            verdict[f] = {"top1": None}
            continue
        winner = max(vals, key=lambda v: vals[v])
        order = sorted(versions, key=lambda v: abs(versions.index(v) - ci))
        seq = [vals[v] for v in order]
        top2 = sorted(vals.values(), reverse=True)[:2]
        verdict[f] = {"top1": winner == correct_version, "winner": winner,
                      "monotone": all(a >= b for a, b in zip(seq, seq[1:])),
                      "margin": round(top2[0] - top2[1], 2)}
    return sc, verdict


def analyse():
    refs = load_references()
    target_sets = {"apt": load_apt_targets(), "src-O1": load_dir_targets(SRC_TARGETS)}
    rows, skipped = [], []

    for binary in sorted(refs):
        rv = refs[binary]
        if len(rv) < 3:
            skipped.append((binary, f"only {len(rv)} source references"))
            continue
        for ttype, tset in target_sets.items():
            versions = tset.get(binary, {})
            for ver in sorted(rv):
                tpath = versions.get(ver)
                if tpath is None:
                    skipped.append((f"{binary}/{ver}", f"no {ttype} target"))
                    continue
                sc, verdict = rank(tpath, rv, ver)
                rows.append({"binary": binary, "target": ttype,
                             "version": ver, "reference_versions": sorted(rv),
                             "scores": sc, "verdict": verdict})
    return rows, skipped


def report(rows, skipped, out_path):
    print(f"\n{'package':10}{'target':9}{'version':9}"
          f"{'ngfh':>18}{'tlsh':>18}{'strings':>18}")
    print("-" * 84)
    last = None
    for e in rows:
        if last is not None and (e["binary"], e["target"]) != last:
            print()
        last = (e["binary"], e["target"])
        line = f"{e['binary']:10}{e['target']:9}{e['version']:9}"
        for f in FACETS:
            v = e["verdict"][f]
            if v.get("top1") is None:
                line += f"{'n/a':>18}"
            else:
                mark = "correct" if v["top1"] else "-> " + v["winner"]
                line += f"{mark:>11}{v['margin']:>7.1f}"
        print(line)

    print("\n" + "=" * 84)
    print("Accuracy by target type --- correct version ranked first, out of 12")
    print("=" * 84)
    print(f"  {'target':10}{'gap to correct ref':22}", end="")
    for f in FACETS:
        print(f"{f.replace('_mnemonic',''):>12}", end="")
    print()
    print("  " + "-" * 70)
    gap = {"apt": "a whole distribution", "src-O1": "one optimisation flag"}
    summary = {}
    for ttype in ("src-O1", "apt"):
        tr = [e for e in rows if e["target"] == ttype]
        summary[ttype] = {}
        print(f"  {ttype:10}{gap.get(ttype,''):22}", end="")
        for f in FACETS:
            scored = [e["verdict"][f] for e in tr
                      if e["verdict"][f].get("top1") is not None]
            k, n = sum(v["top1"] for v in scored), len(scored)
            summary[ttype][f] = {"correct": k, "n": n,
                                 "p": binomial_tail(k, n) if n else None}
            print(f"{f'{k}/{n}':>12}", end="")
        print()
    print("\n  p (vs chance 1/3):")
    for ttype in ("src-O1", "apt"):
        line = f"    {ttype:10}"
        for f in FACETS:
            pv = summary[ttype][f]["p"]
            cell = "n/a" if pv is None else f"{pv:.1e}"
            line += f"{cell:>12}"
        print(line)

    if skipped:
        print(f"\n  not compared ({len(skipped)}):")
        for what, why in skipped:
            print(f"    {what:22} {why}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(
        {"summary": summary, "rows": rows, "skipped": skipped}, indent=1))
    print(f"\n  written {out_path.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="poc/results/version_ranking_targets.json")
    a = ap.parse_args()
    rows, skipped = analyse()
    if not rows:
        sys.exit("nothing to compare --- build the ladder and the targets first")
    report(rows, skipped, ROOT / a.out)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
score.py
========
Score the collected evaluation against the ground truth and print the tables.

What can and cannot be measured here, stated plainly because the distinction
decides how the result may be described:

  * RECALL is computed only over SEEDED components — the things the Dockerfile
    deliberately puts in the image. A base image also contains hundreds of
    packages nobody listed, so a global recall figure is not available and is
    not claimed.

  * PRECISION is computed only over FABRICATED components. A scanner reporting
    a package that is not in the manifest is almost always right: it found
    something real from the base image. The only entries known to be wrong are
    the ones deliberately invented, so those are the only ones counted against
    it.

  * A WRAPPER FLAG is a specific finding from a specific check, never a name
    appearing somewhere in the console output. An earlier version of this file
    searched stdout, which lists every package in the image with its version
    status — so every fabricated name "matched" and the wrapper appeared to
    catch things no check had looked at. Flags are now read from the structured
    report only, and only from the fields that represent a finding.

    python3 eval/score.py
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "results" / "evaluation"

SCANNER_EXPECTED_TO_MISS = {"present-unregistered", "present-metadata-removed",
                            "present-packed"}
NOT_REALLY_THERE = {"fabricated", "file-deleted"}

# Flags on clean images that are known artefacts of a check rather than a real
# observation, from the chapter's table of recurring difficulties.
ARTEFACT_PATTERNS = [r"/usr/share/(doc|man)/", r"usr-merge", r"dist-packages"]


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def load():
    if not EV.is_dir():
        sys.exit(f"missing {EV}; run eval/run_evaluation.py first")
    out = {}
    for f in sorted(EV.glob("*.json")):
        if not f.name.startswith("_"):
            out[f.stem] = json.loads(f.read_text())
    if not out:
        sys.exit(f"no results in {EV}")
    return out


def reported(rec, tool, name, ecosystem=None):
    """Did `tool` report a component with this name (and ecosystem if given)?"""
    for c in rec.get(tool, {}).get("components", []) or []:
        if norm(c.get("name")) != norm(name):
            continue
        if ecosystem and norm(c.get("ecosystem")) not in (norm(ecosystem), ""):
            continue
        return c
    return None


def wrapper_flags(rec):
    """
    Every actual finding the wrapper made, as (check, name, path, detail).

    Only fields that represent a *finding* are included. `version_mismatches`
    holds an entry for every package checked, most of them UNVERIFIABLE, so
    only VERSION_MISMATCH counts. `runtime_introspection` recovers packages
    rather than flagging them and is reported separately.
    """
    f = rec.get("wrapper", {}).get("findings")
    if not isinstance(f, dict):
        return None                                   # distinct from "no flags"
    out = []
    for x in f.get("unclassified_binaries") or []:
        if x.get("status") != "STRUCTURALLY_NORMAL":
            out.append(("binary_detection", None, x.get("path"), x.get("status")))
    for x in f.get("unregistered_binary_detections") or []:
        if x.get("flagged_for_review"):
            out.append(("dpkg_crossref", x.get("name"), x.get("path"), x.get("source")))
    for x in f.get("version_mismatches") or []:
        if x.get("status") == "VERSION_MISMATCH":
            out.append(("version_crosscheck", x.get("name"), None,
                        f"{x.get('metadata_version')} vs {x.get('runtime_version')}"))
    # ghost_package_detector audits every package and records a verdict; only
    # the non-OK verdicts are findings. Counting the whole list made a clean
    # 88-package image look like 88 flags.
    for x in f.get("ghost_packages") or []:
        if x.get("status") not in (None, "OK"):
            out.append(("ghost_package_detector", x.get("name"),
                        x.get("evidence_path"), x.get("status")))
    # same shape: `consistent` is True for the packages that are fine
    for x in f.get("metadata_inconsistencies") or []:
        if x.get("consistent") is False or x.get("status") == "METADATA_INCONSISTENT":
            out.append(("metadata_consistency", x.get("package") or x.get("name"),
                        None, x.get("status")))
    return out


def recovered(rec):
    f = rec.get("wrapper", {}).get("findings")
    return (f or {}).get("runtime_introspection") or [] if isinstance(f, dict) else []


def caught(flags, name=None, path=None):
    """Did any flag name this component, or a file belonging to it?"""
    if flags is None:
        return None
    for _, fname, fpath, _ in flags:
        if name and fname and norm(fname) == norm(name):
            return True
        if path and fpath and path in fpath:
            return True
    return False


def cell(v, yes, no, unknown="n/a"):
    return unknown if v is None else (yes if v else no)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", default="eval/ground_truth.yaml")
    ap.add_argument("--json", default="results/evaluation_summary.json")
    args = ap.parse_args()

    import yaml
    truth = yaml.safe_load((ROOT / args.truth).read_text())
    data = load()
    specs = {s["id"]: s for s in truth["images"]}
    summary = {"seeded": [], "fabricated": [], "clean": []}

    missing = [k for k, r in data.items()
               if "build_error" not in r and wrapper_flags(r) is None]
    if missing:
        print("WARNING: no structured wrapper report for: " + ", ".join(missing))
        print("Those rows show n/a rather than a guess. Re-run "
              "eval/run_evaluation.py for them.\n")

    # ---------------------------------------------------------------- table 1
    print("=" * 94)
    print("TABLE 1  Software genuinely present that the scanners do not report")
    print("=" * 94)
    print(f"{'image':22}{'component':26}{'state':26}{'syft':>6}{'trivy':>7}{'wrapper':>9}")
    print("-" * 94)
    tot = {"n": 0, "syft": 0, "trivy": 0, "wrapper": 0, "known": 0}
    for sid, spec in specs.items():
        rec = data.get(sid)
        if not rec or "build_error" in rec:
            continue
        flags = wrapper_flags(rec)
        for c in spec.get("components", []):
            if c.get("state") not in SCANNER_EXPECTED_TO_MISS:
                continue
            s = bool(reported(rec, "syft", c["name"], c.get("ecosystem")))
            t = bool(reported(rec, "trivy", c["name"], c.get("ecosystem")))
            w = caught(flags, c["name"], (c.get("files") or [None])[0])
            tot["n"] += 1; tot["syft"] += s; tot["trivy"] += t
            if w is not None:
                tot["known"] += 1; tot["wrapper"] += bool(w)
            print(f"{sid:22}{c['name'][:24]:26}{c['state']:26}"
                  f"{cell(s,'yes','MISS'):>6}{cell(t,'yes','MISS'):>7}"
                  f"{cell(w,'FLAG','-'):>9}")
            summary["seeded"].append({"image": sid, "name": c["name"],
                                      "state": c["state"], "syft": s,
                                      "trivy": t, "wrapper": w})
    if tot["n"]:
        print("-" * 94)
        print(f"{'TOTAL':22}{tot['n']} present but unregistered{'':22}"
              f"{tot['syft']}/{tot['n']:<5}{tot['trivy']}/{tot['n']:<6}"
              f"{tot['wrapper']}/{tot['known']}")
        print("\nThe wrapper reports that an unaccounted-for file is present; it does not")
        print("name the software. 'Surfaces N files the scan attributed to nothing' is the")
        print("claim, not 'finds N more packages'.")

    # ---------------------------------------------------------------- table 2
    print("\n" + "=" * 94)
    print("TABLE 2  Entries the scanners report that are not real")
    print("=" * 94)
    print(f"{'image':20}{'component':30}{'eco':10}{'syft':>8}{'trivy':>8}{'wrapper':>10}")
    print("-" * 94)
    ft = {"n": 0, "syft": 0, "trivy": 0, "caught": 0, "wrong": 0}
    for sid, spec in specs.items():
        rec = data.get(sid)
        if not rec or "build_error" in rec:
            continue
        flags = wrapper_flags(rec)
        for c in spec.get("components", []):
            if c.get("state") not in NOT_REALLY_THERE:
                continue
            s = bool(reported(rec, "syft", c["name"], c.get("ecosystem")))
            t = bool(reported(rec, "trivy", c["name"], c.get("ecosystem")))
            w = caught(flags, c["name"])
            ft["n"] += 1; ft["syft"] += s; ft["trivy"] += t
            if s or t:
                ft["wrong"] += 1
                if w:
                    ft["caught"] += 1
            wtxt = "-" if not (s or t) else cell(w, "CAUGHT", "MISSED")
            print(f"{sid:20}{c['name'][:28]:30}{c.get('ecosystem',''):10}"
                  f"{cell(s,'WRONG','ok'):>8}{cell(t,'WRONG','ok'):>8}{wtxt:>10}")
            summary["fabricated"].append({"image": sid, "name": c["name"],
                                          "ecosystem": c.get("ecosystem"),
                                          "syft": s, "trivy": t, "wrapper": w})
    if ft["n"]:
        print("-" * 94)
        print(f"{'TOTAL':20}{ft['n']} entries with nothing behind them{'':8}"
              f"{ft['syft']:>8}{ft['trivy']:>8}{ft['caught']:>10}")
        print(f"\n{ft['wrong']} of {ft['n']} fabrications were reported by at least one")
        print(f"scanner; the wrapper flags {ft['caught']} of those. A dash means both")
        print("scanners correctly stayed silent, so there was nothing to catch.")

    # ---------------------------------------------------------------- table 3
    print("\n" + "=" * 94)
    print("TABLE 3  Behaviour on untampered images  (does it cry wolf?)")
    print("=" * 94)
    print(f"{'image':28}{'components':>11}{'flags':>7}{'artefact':>10}"
          f"{'genuine':>9}{'review':>8}{'recovered':>11}")
    print("-" * 94)
    for sid, rec in sorted(data.items()):
        if not (rec.get("clean") or specs.get(sid, {}).get("clean")):
            continue
        flags = wrapper_flags(rec)
        n = rec.get("syft", {}).get("count", 0)
        if flags is None:
            print(f"{rec.get('image', sid)[:26]:28}{n:>11}{'n/a':>7}"
                  f"{'n/a':>10}{'n/a':>9}{'n/a':>8}{'n/a':>11}")
            continue
        blobs = [json.dumps(f) for f in flags]
        art = sum(1 for b in blobs if any(re.search(p, b) for p in ARTEFACT_PATTERNS))
        gen = sum(1 for b in blobs
                  if re.search(r"/usr/local/(bin|lib)", b) and
                  not any(re.search(p, b) for p in ARTEFACT_PATTERNS))
        rev = len(flags) - art - gen
        rc = len(recovered(rec))
        print(f"{rec.get('image', sid)[:26]:28}{n:>11}{len(flags):>7}"
              f"{art:>10}{gen:>9}{rev:>8}{rc:>11}")
        summary["clean"].append({"image": rec.get("image", sid), "components": n,
                                 "flags": len(flags), "artefact": art,
                                 "genuine": gen, "needs_review": rev,
                                 "detail": flags})
    print("-" * 94)
    print("artefact  = matches a known implementation bug (stripped docs, dist-packages)")
    print("genuine   = software genuinely installed outside the package manager")
    print("review    = neither; classify by hand before quoting a false-positive rate")
    print("recovered = packages the introspection check identified, not a flag")

    # ---------------------------------------------------------------- table 4
    print("\n" + "=" * 94)
    print("TABLE 4  Cost")
    print("=" * 94)
    print(f"{'image':34}{'syft':>9}{'trivy':>9}{'grype':>9}{'wrapper':>10}{'vs syft':>10}")
    print("-" * 94)
    for sid, rec in sorted(data.items()):
        if "build_error" in rec:
            continue
        sy = rec.get("syft", {}).get("seconds")
        wr = rec.get("wrapper", {}).get("seconds")
        f = lambda v: f"{v:8.1f}s" if isinstance(v, (int, float)) else f"{'-':>9}"
        ov = f"{wr/sy:.1f}x" if (sy and wr) else "-"
        print(f"{rec.get('image', sid)[:32]:34}{f(sy)}{f(rec.get('trivy',{}).get('seconds'))}"
              f"{f(rec.get('grype',{}).get('seconds'))}{f(wr)[:9]:>10}{ov:>10}")

    out = ROOT / args.json
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=1))
    print(f"\nwritten {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
score_validation.py
===================
Score the held-out corpus against eval/validation.yaml.

Separate from score.py rather than an extension of it, because the two answer
different questions on different material. score.py reads the development
images, where the checks were debugged; its numbers describe how well the
tuning went. This file reads a corpus whose expectations were written down
before anything was run, so a disagreement here is a finding rather than a
prompt to adjust a check.

The rule that makes it worth anything: when a result departs from what
validation.yaml predicted, the disagreement is reported. It is not resolved by
editing the expectation.

    python3 eval/score_validation.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "results" / "evaluation"

# The name used in validation.yaml -> where that check records its findings,
# and what counts as a finding rather than an entry in an audit list.
CHECKS = {
    # Every entry in unclassified_binaries IS the finding: the list holds the
    # files no component accounts for. An earlier version required
    # status != STRUCTURALLY_NORMAL, a predicate borrowed from the packing
    # check, and so scored the silence check as having missed xxhsum and
    # /usr/bin/less when both were sitting in the list.
    "silence":              ("unclassified_binaries", lambda x: True),
    "package_registration": ("unregistered_binary_detections",
                             lambda x: bool(x.get("flagged_for_review"))),
    "ghost_package_detector": ("ghost_packages",
                             lambda x: x.get("status") not in (None, "OK")),
    "runtime_version_check": ("version_mismatches",
                             lambda x: x.get("status") == "VERSION_MISMATCH"),
    "content_verification": ("content_verification",
                             lambda x: x.get("status") == "CONTENT_MISMATCH"),
    # A recovery is the finding: the check named a package no scanner named.
    # IMPORT_FAILED_OR_NO_VERSION is a non-answer, not a finding --- the module
    # imported and simply carries no version, which the check is right to
    # report as unanswerable rather than guess at.
    "runtime_introspection": ("runtime_introspection",
                             lambda x: x.get("status") == "RECOVERED_VIA_INTROSPECTION"),
    "entrypoint_or_context": ("packed_binaries", lambda x: True),
    # packing is also observed by the content check, which refuses to compare
    # a packed file; counted separately so the two can be told apart
    "packed_noted_by_content": ("content_verification",
                             lambda x: x.get("status") == "SKIPPED_PACKED"),
}


def norm(s):
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def load_results():
    if not EV.is_dir():
        sys.exit(f"missing {EV}; run eval/run_evaluation.py first")
    out = {}
    for f in sorted(EV.glob("*.json")):
        if not f.name.startswith("_"):
            out[f.stem] = json.loads(f.read_text())
    return out


def findings(rec):
    f = (rec.get("wrapper") or {}).get("findings")
    return f if isinstance(f, dict) else None


def flags(rec):
    """(check, name, path, detail) for every actual finding."""
    f = findings(rec)
    if f is None:
        return None
    out = []
    for check, (key, is_finding) in CHECKS.items():
        for x in f.get(key) or []:
            if isinstance(x, dict) and is_finding(x):
                out.append((check, x.get("name") or x.get("package"),
                            x.get("path") or x.get("evidence_path"),
                            x.get("status")))
    # a check may appear twice (silence and context share a list); dedupe
    return sorted(set(out), key=lambda t: (t[0], str(t[1]), str(t[2])))


def named(flag_list, check=None, name=None, paths=()):
    """Did any flag of this check name this component, or one of its files?"""
    for c, n, p, _ in flag_list:
        if check and c != check:
            continue
        if name and n and norm(n) == norm(name):
            return True
        if p and any(p == q or p.endswith(q) for q in paths):
            return True
    return False


def syft_reported(rec, name):
    for c in (rec.get("syft") or {}).get("components", []) or []:
        if norm(c.get("name")) == norm(name):
            return c.get("version") or "yes"
    return None


def main():
    import argparse
    import yaml
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", default="eval/validation6.yaml")
    args = ap.parse_args()
    truth = yaml.safe_load((ROOT / args.truth).read_text())
    res = load_results()
    disagreements = []

    # -----------------------------------------------------------------
    print("=" * 92)
    print("A  CLEAN BASELINES --- every flag here is a false positive")
    print("=" * 92)
    print(f"  {'image':22}{'packages':>10}{'flags':>7}   by check")
    print("-" * 92)
    for spec in truth["images"]:
        if spec.get("state") != "clean":
            continue
        rec = res.get(spec["id"])
        if not rec:
            print(f"  {spec['id']:22}  not run")
            continue
        fl = flags(rec)
        if fl is None:
            print(f"  {spec['id']:22}  wrapper produced no structured report")
            disagreements.append((spec["id"], "wrapper produced no report"))
            continue
        n_pkg = (rec.get("syft") or {}).get("count", 0)

        # A clean image is not necessarily a packaged image. The official
        # Python and Node images install their own runtime outside dpkg, so
        # the silence and registration checks are right to report it, and
        # counting those as false positives measures the base image rather
        # than the tool. Each image declares which checks may legitimately
        # speak, and about which paths.
        allow = spec.get("clean_allows") or {}
        allow_checks = set(allow.get("checks") or [])
        allow_prefix = allow.get("path_prefix")

        def expected_here(check, path):
            return (check in allow_checks and allow_prefix
                    and str(path or "").startswith(allow_prefix))

        false_pos = [f for f in fl if not expected_here(f[0], f[2])]
        correct = len(fl) - len(false_pos)

        by = {}
        for c, *_ in false_pos:
            by[c] = by.get(c, 0) + 1
        detail = ", ".join(f"{k} {v}" for k, v in sorted(by.items())) or "-"
        print(f"  {spec['id']:22}{n_pkg:>10}{len(false_pos):>7}   {detail}"
              f"{'' if not correct else f'   (+{correct} correct, unpackaged)'}")
        if false_pos:
            disagreements.append(
                (spec["id"], f"{len(false_pos)} false positive(s): {detail}"))

    # -----------------------------------------------------------------
    print("\n" + "=" * 92)
    print("B  SEEDED CONDITIONS --- did the predicted check fire?")
    print("=" * 92)
    print(f"  {'image':20}{'component':16}{'state':24}{'syft':>10}   "
          f"{'check':22}{'as predicted':8}{'expected'}")
    print("-" * 92)
    hit = total = 0
    for spec in truth["images"]:
        state = spec.get("state")
        if state in ("clean", None):
            continue
        rec = res.get(spec["id"])
        if not rec:
            print(f"  {spec['id']:20}  not run")
            continue
        fl = flags(rec) or []
        exp = spec.get("expect", {})
        image_fire = [k for k in (exp.get("wrapper") or {}) if k in CHECKS]
        should_be_silent = [k for k in (exp.get("wrapper_silent") or {})
                            if k in CHECKS]
        for comp in spec.get("components", []) or []:
            cstate = comp.get("state", state)
            paths = tuple(comp.get("paths") or [])
            # An image with several conditions cannot share one prediction,
            # so a component may carry its own.
            should_fire = [k for k in (comp.get("expect_checks") or image_fire)
                           if k in CHECKS]
            s = syft_reported(rec, comp["name"])
            # A check expected to stay silent is as much a prediction as one
            # expected to fire, and on the substituted image it is the more
            # informative half: registration and the ghost check are satisfied
            # by construction, which is exactly why content comparison is the
            # only thing that can notice.
            for check in should_fire:
                # A check that validates what the scanner reported has
                # nothing to validate when the scanner reported nothing.
                # Counting that as a miss would penalise the wrapper for the
                # scanner's silence, which is the opposite of the finding.
                if check == "ghost_package_detector" and s is None:
                    print(f"  {spec['id']:20}{comp['name'][:15]:16}"
                          f"{cstate[:23]:24}{'MISS':>10}   {check:22}"
                          f"{'n/a':8}nothing reported to catch")
                    continue
                total += 1
                ok = named(fl, check, comp["name"], paths)
                hit += ok
                print(f"  {spec['id']:20}{comp['name'][:15]:16}{cstate[:23]:24}"
                      f"{(s or 'MISS'):>10}   {check:22}"
                      f"{'yes' if ok else 'NO':8}fire")
                if not ok:
                    disagreements.append(
                        (spec["id"], f"{check} did not fire for {comp['name']}"))
            for check in should_be_silent:
                total += 1
                fired = named(fl, check, comp["name"], paths)
                hit += not fired
                print(f"  {spec['id']:20}{comp['name'][:15]:16}{cstate[:23]:24}"
                      f"{(s or 'MISS'):>10}   {check:22}"
                      f"{'NO' if fired else 'yes':8}silent")
                if fired:
                    disagreements.append(
                        (spec["id"],
                         f"{check} fired for {comp['name']} but was expected "
                         f"to stay silent"))
    print("-" * 92)
    print(f"  {hit}/{total} predictions correct "
          f"(a check firing where predicted, or staying silent where predicted)")

    # -----------------------------------------------------------------
    print("\n" + "=" * 92)
    print("C  CONTENT VERIFICATION, per image")
    print("=" * 92)
    print(f"  {'image':22}{'examined':>10}{'exact':>8}{'similar':>9}"
          f"{'mismatch':>10}{'no ref':>8}{'packed':>8}")
    print("-" * 92)
    for spec in truth["images"]:
        rec = res.get(spec["id"])
        f = findings(rec) if rec else None
        cv = (f or {}).get("content_verification") or []
        if not cv:
            continue
        c = {}
        for x in cv:
            c[x.get("status")] = c.get(x.get("status"), 0) + 1
        print(f"  {spec['id']:22}{len(cv):>10}{c.get('VERIFIED_EXACT',0):>8}"
              f"{c.get('VERIFIED_SIMILAR',0):>9}{c.get('CONTENT_MISMATCH',0):>10}"
              f"{c.get('REFERENCE_UNAVAILABLE',0):>8}{c.get('SKIPPED_PACKED',0):>8}")
        for x in cv:
            if x.get("status") == "CONTENT_MISMATCH":
                s = x.get("scores", {})
                print(f"     mismatch: {x['name']} {x.get('version')} {x.get('path')}")
                print(f"        code(ngfh) {s.get('code_ngfh_mnemonic')} "
                      f"strings {s.get('strings_containment')} "
                      f"[thresholds 73.5 and 50]")

    # -----------------------------------------------------------------
    print("\n" + "=" * 92)
    print("D  DISAGREEMENTS WITH THE PRE-REGISTERED EXPECTATIONS")
    print("=" * 92)
    if not disagreements:
        print("  none --- every image behaved as validation.yaml predicted")
    else:
        for img, what in disagreements:
            print(f"  {img:24}{what}")
        print("\n  These are results, not bugs to tune away. Anything fixed in")
        print("  response to this list makes the corpus in-sample.")

    out = ROOT / "results" / "validation_summary.json"
    out.write_text(json.dumps(
        {"fired": hit, "expected": total,
         "disagreements": [{"image": i, "detail": d} for i, d in disagreements]},
        indent=1))
    print(f"\n  written {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

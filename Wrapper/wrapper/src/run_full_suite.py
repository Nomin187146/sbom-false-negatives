"""
run_full_suite.py
===================
Runs every check against every test case defined in TEST_CASES below, in
one command. Each test case can be specified three ways, from least to
most automated:

  1. Fully manual (original behavior): provide "image" and "syft_json"
     directly, using a syft scan you already ran and saved yourself.
        {"image": "rq1-ssl-b", "syft_json": "./syft/syft_output_base.json", "test_id": "rq1-ssl-b"}

  2. Image name only: provide "image" with no "syft_json". Syft is run
     automatically against the already-built image.
        {"image": "rq1-ssl-b", "test_id": "rq1-ssl-b"}

  3. Dockerfile: provide "dockerfile" (and optionally "build_context",
     "no_cache"). The image is built, tagged as "image" (or an
     auto-generated tag if "image" is omitted), then scanned and tested
     the same as case 2.
        {"dockerfile": "./dockerfiles/Dockerfile.RQ1-SSL-B", "image": "rq1-ssl-b", "test_id": "rq1-ssl-b"}

In every case, the filesystem is exported fresh at the start of each
run, so there is never a stale export path to track manually.

Usage:
    python3 run_full_suite.py

Edit TEST_CASES below to add, remove, or change which images are tested.
"""

import json
import os
import sys
import traceback
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "checks"))

from shared_utils import (
    export_image_filesystem,
    build_image_from_dockerfile,
    run_syft,
    get_results_dir,
    save_findings_json,
)

import binary_detection
import dpkg_crossref
import version_crosscheck
import metadata_consistency
import ghost_package_detector
import entrypoint_opacity
import runtime_introspection
import fuzzy_hash_baseline


# Repository root, so paths below work regardless of the current directory.
# This file lives at <repo>/src/run_full_suite.py, so parent.parent is the root.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGES = os.path.join(REPO_ROOT, "images")
SCANS = os.path.join(REPO_ROOT, "scans")

# Edit this list to match your actual test cases. Any of the three
# formats described in the module docstring above can be mixed freely.
# TEST_CASES = [
#     {"image": "rq1-ssl-b", "syft_json": os.path.join(SCANS, "syft/syft_output_base.json"), "test_id": "rq1-ssl-b"},
#     {"image": "rq3-ssl-co-upx-dls", "syft_json": os.path.join(SCANS, "syft/syft_output.json"), "test_id": "rq3-ssl-co-upx-dls"},
#     {"image": "rq3-ssl-co-msb", "syft_json": os.path.join(SCANS, "syft/msb_syft_output.json"), "test_id": "rq3-ssl-co-msb"},
# ]

TEST_CASES = [
    {"dockerfile": os.path.join(IMAGES, "comprehensive/Dockerfile.baseline"), "image": "wrapper-baseline", "test_id": "comprehensive-baseline"},
    {"dockerfile": os.path.join(IMAGES, "comprehensive/Dockerfile.comprehensive-test"), "image": "wrapper-comprehensive", "test_id": "comprehensive-test"},
]
def run_check_safely(label, fn, *args):
    """
    Runs a single check, catching any exception so one failing check
    doesn't stop the rest of the suite from running. Returns the result,
    or an error marker if the check itself crashed.
    """
    print(f"  Running {label}...")
    try:
        return fn(*args)
    except Exception as e:
        print(f"    ERROR in {label}: {e}")
        traceback.print_exc()
        return {"error": str(e)}


def compact_results(results, status_field, clean_statuses, name_field="name"):
    """
    Collapses a list of check results down to just the entries worth a
    human actually reading, entries whose status is NOT in
    clean_statuses (i.e. anything flagged) keep their full detail.
    Entries whose status IS clean are replaced with a short summary:
    a count, plus the bare list of names, so the finding is still
    auditable and searchable without repeating full location lists,
    version claims, or other per-entry detail thousands of times over
    for results that all say the same thing: nothing wrong here.

    This does not change what any check itself returns, run() functions
    are untouched and still return full detail when called directly,
    this only affects how the combined report gets assembled for saving.
    """
    if isinstance(results, dict) and "error" in results:
        return results  # pass errors through untouched

    if not isinstance(results, list):
        return results  # not a list of per-item results (e.g. entrypoint_opacity)

    flagged = [r for r in results if r.get(status_field) not in clean_statuses]
    clean = [r for r in results if r.get(status_field) in clean_statuses]

    return {
        "flagged": flagged,
        "clean_count": len(clean),
        "clean_names": [c.get(name_field) for c in clean],
    }


def resolve_test_case(case: dict) -> dict:
    """
    Normalizes any of the three supported test case formats into a
    fully resolved {"image": ..., "syft_json": ..., "test_id": ...}
    dict, building the image and/or running syft automatically wherever
    those steps weren't already done for this case. Raises RuntimeError
    with a clear message if a required step fails, so the caller can
    report it and move on to the next test case rather than crashing.
    """
    test_id = case.get("test_id") or case.get("image") or f"unnamed-{uuid.uuid4().hex[:8]}"
    image = case.get("image")

    # Step 1: build from a Dockerfile, if one was given and no image
    # name was pre-supplied as an already-built tag.
    if "dockerfile" in case:
        image = image or f"wrapper-suite-{uuid.uuid4().hex[:8]}"
        print(f"  Building image '{image}' from {case['dockerfile']}...")
        ok = build_image_from_dockerfile(
            case["dockerfile"], image,
            build_context=case.get("build_context"),
            no_cache=case.get("no_cache", False),
        )
        if not ok:
            raise RuntimeError(f"docker build failed for {case['dockerfile']}")

    if image is None:
        raise RuntimeError(f"Test case '{test_id}' has neither 'image' nor 'dockerfile' specified.")

    # Step 2: run syft, if a pre-scanned JSON path wasn't already given.
    syft_json = case.get("syft_json")
    if syft_json is None:
        print(f"  Running syft against '{image}'...")
        syft_json = run_syft(image)
        if syft_json is None:
            raise RuntimeError(f"syft scan failed for image '{image}' (is syft installed and the image built?)")

    return {"image": image, "syft_json": syft_json, "test_id": test_id}


def run_full_suite_for_case(case: dict) -> dict:
    resolved = resolve_test_case(case)
    image, syft_json, test_id = resolved["image"], resolved["syft_json"], resolved["test_id"]

    print(f"\n{'=' * 70}")
    print(f"FULL SUITE: {test_id}  (image: {image})")
    print(f"{'=' * 70}")

    print("Exporting filesystem (fresh export, every run)...")
    fs_root = export_image_filesystem(image)
    print(f"  -> {fs_root}")

    raw_results = {
        "binary_detection": run_check_safely("binary_detection (L1+L2)", binary_detection.run, fs_root, syft_json),
        "dpkg_crossref": run_check_safely("dpkg_crossref (L3)", dpkg_crossref.run, fs_root, syft_json),
        "version_crosscheck": run_check_safely("version_crosscheck (L4)", version_crosscheck.run, image, syft_json),
        "metadata_consistency": run_check_safely("metadata_consistency (New-1)", metadata_consistency.run, fs_root),
        "ghost_package_detector": run_check_safely("ghost_package_detector (New-2)", ghost_package_detector.run, fs_root, syft_json),
        "entrypoint_opacity": run_check_safely("entrypoint_opacity (New-4)", entrypoint_opacity.run, image),
        "runtime_introspection": run_check_safely("runtime_introspection (New-3)", runtime_introspection.run, fs_root, image, syft_json),
        "fuzzy_hash_baseline": run_check_safely("fuzzy_hash_baseline (New-5)", fuzzy_hash_baseline.run, fs_root, syft_json),
    }

    # Compact the checks whose result count scales with total package
    # count (potentially thousands on a large image), keeping full
    # detail only for flagged/interesting entries. binary_detection,
    # runtime_introspection, and fuzzy_hash_baseline are left untouched,
    # every entry in those is already an interesting finding by
    # definition, there is no "clean" majority to collapse.
    results = {
        "test_id": test_id,
        "image": image,
        "syft_json": syft_json,
        "exported_fs_root": fs_root,
        "binary_detection": raw_results["binary_detection"],
        "dpkg_crossref": compact_results(raw_results["dpkg_crossref"], "source", {"registered_system_package"}),
        # UNVERIFIABLE is deliberately NOT treated as clean. Collapsing it
        # together with MATCH hides the one number that says how much this
        # check actually verified, as opposed to how much it could not
        # answer. A package the check could not evaluate is an open
        # question, not a pass.
        "version_crosscheck": compact_results(raw_results["version_crosscheck"], "status", {"MATCH"}),
        "metadata_consistency": compact_results(raw_results["metadata_consistency"], "status", {"CONSISTENT"}, name_field="package"),
        "ghost_package_detector": compact_results(raw_results["ghost_package_detector"], "status", {"OK"}),
        "entrypoint_opacity": raw_results["entrypoint_opacity"],
        "runtime_introspection": raw_results["runtime_introspection"],
        "fuzzy_hash_baseline": raw_results["fuzzy_hash_baseline"],
    }

    out_dir = get_results_dir("FULLSUITE", test_id)
    save_findings_json(results, os.path.join(out_dir, "full_report.json"))
    print(f"\nSaved full report: {out_dir}/full_report.json")

    return results


def print_summary(all_results: list[dict]) -> None:
    print(f"\n\n{'#' * 70}")
    print("SUITE SUMMARY")
    print(f"{'#' * 70}")
    for r in all_results:
        bd = r["binary_detection"]
        dc = r["dpkg_crossref"]
        vc = r["version_crosscheck"]
        mc = r["metadata_consistency"]
        gp = r["ghost_package_detector"]
        ep = r["entrypoint_opacity"]
        ri = r["runtime_introspection"]
        fh = r["fuzzy_hash_baseline"]

        def flagged_and_total(compacted):
            """Works with both the compacted {'flagged': [...], 'clean_count': N}
            shape and a plain list (for checks left uncompacted)."""
            if isinstance(compacted, dict) and "error" in compacted:
                return "ERROR", "ERROR"
            if isinstance(compacted, dict) and "flagged" in compacted:
                return len(compacted["flagged"]), len(compacted["flagged"]) + compacted["clean_count"]
            if isinstance(compacted, list):
                return len(compacted), len(compacted)
            return "-", "-"

        def plain_count(x):
            if isinstance(x, dict) and "error" in x:
                return "ERROR"
            if not isinstance(x, list):
                return "-"
            return len(x)

        dc_flagged, dc_total = flagged_and_total(dc)
        vc_flagged, vc_total = flagged_and_total(vc)
        mc_flagged, mc_total = flagged_and_total(mc)
        gp_flagged, gp_total = flagged_and_total(gp)

        print(f"\n{r['test_id']}:")
        print(f"  L1+L2 unclassified:        {plain_count(bd)}")
        print(f"  L3 unregistered:           {dc_flagged} / {dc_total}")
        print(f"  L4 version mismatches:     {vc_flagged} / {vc_total}")
        print(f"  New-1 inconsistent npm:    {mc_flagged} / {mc_total}")
        print(f"  New-2 ghost entries:       {gp_flagged} / {gp_total}")
        print(f"  New-4 entrypoint:          {ep.get('status') if isinstance(ep, dict) else 'ERROR'}")
        print(f"  New-3 introspection found: {plain_count(ri)}")
        if isinstance(fh, list) and fh and "error" in fh[0]:
            print(f"  New-5 fuzzy hash:          SKIPPED ({fh[0]['error']})")
        else:
            print(f"  New-5 low similarity:      {plain_count(fh)}")


if __name__ == "__main__":
    all_results = []
    for case in TEST_CASES:
        try:
            all_results.append(run_full_suite_for_case(case))
        except RuntimeError as e:
            print(f"SKIPPING test case: {e}")
            continue
        except Exception as e:
            print(f"FATAL ERROR running suite for {case.get('test_id', case)}: {e}")
            traceback.print_exc()
            continue

    print_summary(all_results)
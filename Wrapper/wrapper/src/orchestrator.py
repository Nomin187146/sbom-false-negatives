"""
orchestrator.py
================
Runs every available check against a single image and merges their output
into one combined report.

Note on inputs: the filesystem checks (binary_detection, dpkg_crossref)
work from a static filesystem export (`docker export`); runtime_introspection
and content_verification additionally need a *live, runnable* image name.

Design note: checks are grouped into report *sections*, not force-merged
into one flat list, because different checks examine different
populations of files/packages:
    - unclassified_binaries   (L1+L2): files Syft found NOTHING for
    - unregistered_binary_detections (L3): files Syft classified via
      fingerprinting, but with no dpkg backing

The runtime version cross-check (version_crosscheck) was removed: it obtained
its version by executing the image's own binary, which an adversary with build
access controls, and it duplicated a code-execution risk the reference-based
checks avoid. Its module is retained but no longer wired in.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "checks"))

from shared_utils import capture_console_output, get_results_dir, save_findings_json

import binary_detection
import dpkg_crossref
# import version_crosscheck   # runtime version cross-check removed; see thesis Section w-validation
import ghost_package_detector
import metadata_consistency
import runtime_introspection
import entrypoint_opacity
import content_verification


def run_all(exported_fs_root: str, image_name: str, syft_json_path: str) -> dict:
    """
    Runs every available check and returns one combined report dict.

    Each check is called defensively: one of them raising must not cost the
    other eight their results, since some depend on a runnable image and some
    on tools that may not be installed. A check that fails records the reason
    under `errors` rather than disappearing, because a silently absent check
    reads as a clean pass.
    """
    report, errors = {}, {}

    def attempt(key, fn, *args):
        try:
            report[key] = fn(*args)
        except Exception as exc:                                # noqa: BLE001
            report[key] = []
            errors[key] = f"{type(exc).__name__}: {exc}"

    attempt("unclassified_binaries", binary_detection.run, exported_fs_root, syft_json_path)
    attempt("packed_binaries", binary_detection.run_packed, exported_fs_root, syft_json_path)
    attempt("unregistered_binary_detections", dpkg_crossref.run, exported_fs_root, syft_json_path)
    # Runtime version cross-check removed: it obtains its "independent" version by
    # executing the image's own binary, which an adversary with build access
    # controls, and it duplicates a code-execution risk the reference-based checks
    # avoid. Version spoofing is covered by metadata_consistency and
    # content_verification instead.
    # attempt("version_mismatches", version_crosscheck.run, image_name, syft_json_path)
    attempt("ghost_packages", ghost_package_detector.run, exported_fs_root, syft_json_path)
    attempt("metadata_inconsistencies", metadata_consistency.run, exported_fs_root)
    attempt("runtime_introspection", runtime_introspection.run,
            exported_fs_root, image_name, syft_json_path)
    attempt("entrypoint", entrypoint_opacity.run, image_name)
    # Last, because it is the only check that fetches over the network and
    # starts a container per package. Everything above answers from what is
    # already on disk; this one pays for what none of them can see.
    attempt("content_verification", content_verification.run,
            exported_fs_root, syft_json_path)

    report["errors"] = errors
    return report


def print_combined_report(report: dict) -> None:
    print("=" * 70)
    print("WRAPPER TOOL -- COMBINED REPORT")
    print("=" * 70)

    # --- Section 1: Binary detection (L1 + L2) ---
    ub = report["unclassified_binaries"]
    print(f"\n[Binary Detection -- Unclassified & Structural Analysis]  {len(ub)} finding(s)\n")
    if not ub:
        print("  None found.")
    else:
        for f in ub:
            print(f"  {f['path']}")
            print(f"    SHA256:               {f['sha256']}")
            print(f"    Section header table: {'PRESENT' if f['section_header_present'] else 'ABSENT'}")
            print(f"    UPX signature:        {'YES' if f['upx_signature_found'] else 'NO'}")
            print(f"    Build ID:             {'PRESENT' if f['build_id_present'] else 'NOT PRESENT'}")
            print(f"    Status:               {f['status']}")
            print()

    # --- Section 1b: packing (registered binaries that are packed) ---
    pk = report.get("packed_binaries") or []
    packed = [f for f in pk if f.get("status") == "UPX_PACKED"
              or f.get("upx_signature_found")]
    print(f"[Packing]  {len(packed)} packed binary(ies)\n")
    if not packed:
        print("  None found.")
    else:
        for f in packed:
            print(f"  {f.get('path')}  [{f.get('status')}]")
    print()

    # --- Section 2: dpkg cross-reference (L3) ---
    ur = report["unregistered_binary_detections"]
    flagged_l3 = sum(1 for f in ur if f["flagged_for_review"])
    print(f"[dpkg Cross-Reference]  {len(ur)} binary-type detection(s), {flagged_l3} unregistered\n")
    if not ur:
        print("  No binary-type detections in this image.")
    else:
        for f in ur:
            marker = "  <-- flagged for review" if f["flagged_for_review"] else ""
            print(f"  {f['name']} {f['version']}  ({f['path']})  --  {f['source']}{marker}")
        print()

    # --- Section 3: version cross-check (L4) --- removed; see run_all() ---
    # vm = report["version_mismatches"]
    # mismatches = sum(1 for f in vm if f["status"] == "VERSION_MISMATCH")
    # print(f"[Runtime Version Cross-Check]  {len(vm)} package(s) checked, {mismatches} mismatch(es)\n")
    # if not vm:
    #     print("  No metadata-detected packages with a known check command.")
    # else:
    #     for f in vm:
    #         marker = "  <-- MISMATCH" if f["status"] == "VERSION_MISMATCH" else ""
    #         print(f"  {f['name']}: metadata={f['metadata_version']}  runtime={f['runtime_version']}  ({f['status']}){marker}")
    #     print()

    # --- Section 4: ghost packages ---
    # run() returns one finding per artifact; only the non-OK statuses are
    # actual detections. OK and UNVERIFIABLE/METADATA_ONLY are not ghosts.
    gp = report.get("ghost_packages") or []
    GHOST_FLAGGED = {
        "GHOST_PACKAGE_ENTRY",
        "DUPLICATE_METADATA_RECORD",
        "PARTIAL_FILES_MISSING",
    }
    flagged_gp = [f for f in gp if f.get("status") in GHOST_FLAGGED]
    print(f"[Ghost Package Detection]  {len(gp)} package(s) checked, "
          f"{len(flagged_gp)} without package-owned files\n")
    if not flagged_gp:
        print("  None found.")
    else:
        for f in flagged_gp:
            print(f"  {f.get('name')} {f.get('version', '')}  ({f.get('type', '?')})"
                  f"  [{f.get('status')}]  --  {f.get('note', '')}")
    print()

    # --- Section 5: metadata self-consistency ---
    mi = report.get("metadata_inconsistencies") or []
    print(f"[Metadata Self-Consistency]  {len(mi)} inconsistency(ies)\n")
    for f in mi:
        print(f"  {f.get('name')}  --  {f.get('reason', f)}")
    if not mi:
        print("  None found.")
    print()

    # --- Section 6: sandboxed runtime introspection ---
    ri = report.get("runtime_introspection") or []
    print(f"[Sandboxed Runtime Introspection]  {len(ri)} package(s) recovered\n")
    for f in ri:
        print(f"  {f.get('name')}  {f.get('version', '')}  ({f.get('ecosystem', '?')})")
    if not ri:
        print("  None found.")
    print()

    # --- Section 7: content verification (deciding facet) ---
    cv = report.get("content_verification") or []
    CV_MISMATCH = {"CONTENT_MISMATCH"}
    cv_mismatch = [f for f in cv if f.get("status") in CV_MISMATCH]
    cv_verified = sum(1 for f in cv if f.get("status") in ("VERIFIED_EXACT", "VERIFIED_SIMILAR"))
    cv_noref = sum(1 for f in cv if f.get("status") in ("REFERENCE_UNAVAILABLE", "NO_VERDICT"))
    cv_skipped = sum(1 for f in cv if f.get("status") == "SKIPPED_PACKED")
    print(f"[Content Verification]  {len(cv)} file(s) compared, "
          f"{cv_verified} verified, {len(cv_mismatch)} mismatch(es), "
          f"{cv_noref} without reference, {cv_skipped} skipped (packed)\n")
    if not cv_mismatch:
        print("  No content mismatches.")
    else:
        for f in cv_mismatch:
            print(f"  {f.get('name')} {f.get('version', '')}  ({f.get('path')})"
                  f"  [{f.get('status')}]  verdict={f.get('verdict', '')}")
    print()

    # --- Section 8: entrypoint opacity (a flag, not a detection) ---
    ep = report.get("entrypoint") or {}
    if ep:
        print(f"[Entrypoint Opacity]  {'OPAQUE' if ep.get('opaque') else 'direct'}"
              f"  --  {ep.get('entrypoint', '')}\n")

    # --- checks that could not run at all ---
    errs = report.get("errors") or {}
    if errs:
        print("[Checks that failed to run]")
        for k, v in errs.items():
            print(f"  {k}: {v}")
        print()

    # --- Overall summary ---
    print("=" * 70)
    ghost_n = len(flagged_gp)
    meta_n = len(mi)
    total_flagged = (
        sum(1 for f in ub if f["status"] != "STRUCTURALLY_NORMAL")
        + len(packed)
        + flagged_l3
        + ghost_n
        + meta_n
        + len(cv_mismatch)
    )
    print(f"SUMMARY: {len(ub)} unclassified, {len(packed)} packed, "
          f"{flagged_l3} unregistered, {ghost_n} ghost, {meta_n} inconsistent, "
          f"{len(cv_mismatch)} content mismatch, {len(ri)} recovered by introspection")
    if errs:
        print(f"WARNING: {len(errs)} check(s) did not run: {', '.join(errs)}")
    print(f"TOTAL FLAGGED ACROSS ALL CHECKS: {total_flagged}")
    print("=" * 70)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python3 orchestrator.py <exported_fs_root> <image_name> <syft.json> [test_id]")
        print()
        print("  exported_fs_root : path from export_image_filesystem(), used by L1/L2/L3")
        print("  image_name       : the actual image tag/name, used by L4 (docker run)")
        print("  syft.json        : Syft's JSON output for this image")
        sys.exit(1)

    fs_root, image_name, syft_json = sys.argv[1], sys.argv[2], sys.argv[3]
    test_id = sys.argv[4] if len(sys.argv) > 4 else "unnamed"

    out_dir = get_results_dir("COMBINED", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        report = run_all(fs_root, image_name, syft_json)
        print_combined_report(report)

    save_findings_json(report, os.path.join(out_dir, "report.json"))
    print(f"\nSaved combined console log and report.json to: {out_dir}")
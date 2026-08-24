"""
dpkg_crossref.py  (Level 3)
============================
Gap type: Validation
Catches: RQ4 binary fingerprint spoofing — a crafted file matching Syft's
glob and byte-regex pattern gets reported as a confident detection with
no validation that it's a genuine, registered system binary.

Population: binaries Syft DID classify via fingerprinting (type ==
"binary"). This is a different population from binary_detection.py (L1+L2),
which only examines files Syft found NOTHING for. A file Syft already
fingerprinted never appears in L1's output, so L3 has to re-derive its
own list directly from Syft's artifacts.

Logic:
    For each binary-type detection, check whether its file path is owned
    by a registered dpkg package (same ownership data L1 uses, including
    the usr-merge alias check). If yes: SOURCE: registered_system_package.
    If no: SOURCE: unregistered_binary, flagged for review — this is NOT
    automatically an attack. A genuine compiled binary installed without
    a package manager gets the same flag as a crafted fake would; RQ1
    already established that source-compiled binaries are routine,
    legitimate practice, so this check is expected to produce real,
    honest false positives on ordinary images. See the limitations note
    in the wrapper tool proposal.

LIMITATION: dpkg ownership data is Debian/Ubuntu-specific (see
shared_utils.load_dpkg_owned_paths). On Alpine or RHEL-family images,
this check would report every binary-type detection as unregistered,
not because anything is suspicious, but because there is no dpkg
database to check against at all.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    load_syft_binary_detections,
    load_dpkg_owned_paths,
    path_aliases,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)


def run(exported_fs_root: str, syft_json_path: str) -> list[dict]:
    """
    Returns one finding per binary-type Syft detection, each tagged with
    whether it's backed by a registered dpkg package.
    """
    binary_detections = load_syft_binary_detections(syft_json_path)
    dpkg_paths = load_dpkg_owned_paths(exported_fs_root)

    findings = []
    for detection in binary_detections:
        path = detection["path"]
        is_registered = bool(path_aliases(path) & dpkg_paths)

        findings.append({
            "name": detection["name"],
            "version": detection["version"],
            "path": path,
            "source": "registered_system_package" if is_registered else "unregistered_binary",
            "flagged_for_review": not is_registered,
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("dpkg cross-reference: no binary-type detections found in this image.")
        return

    flagged = sum(1 for f in findings if f["flagged_for_review"])
    print(f"dpkg cross-reference: {len(findings)} binary-type detection(s), {flagged} unregistered.\n")
    for f in findings:
        print(f"{f['name']} {f['version']}  ({f['path']})")
        print(f"  Source: {f['source']}" + ("  <-- flagged for review" if f['flagged_for_review'] else ""))
        print()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 dpkg_crossref.py <exported_fs_root> <syft.json> [test_id]")
        sys.exit(1)

    fs_root, syft_json = sys.argv[1], sys.argv[2]
    test_id = sys.argv[3] if len(sys.argv) > 3 else "unnamed"

    out_dir = get_results_dir("L3", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root, syft_json)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")

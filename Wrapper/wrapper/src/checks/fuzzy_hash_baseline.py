"""
fuzzy_hash_baseline.py  (New Check 5)
=======================================
Gap type: Validation
Catches: the same weak point Level 3 targets (binary fingerprint
detections with no independent verification), but by checking CONTENT
similarity rather than just dpkg registration. A crafted fake binary
(RQ4's binary fingerprint spoofing case) would score near-zero
similarity against a real reference, even if it somehow also had a
fabricated dpkg entry, which is exactly the sophisticated attack
scenario Level 3 alone cannot catch on its own.

Population: binaries Syft detected via fingerprinting (type == "binary"),
same population as Level 3, since a name and version are needed to fetch
a comparison reference from the package repository.

Logic:
    For each binary-type Syft detection:
      1. Skip if the binary is packed/compressed (checked directly via
         the same ELF section-header logic Level 2 uses). Fuzzy hashing
         a packed binary against an unpacked reference would show near-
         zero similarity regardless of whether anything is wrong, since
         packing itself destroys byte-level structure. This check only
         makes sense for structurally normal binaries.
      2. Fetch the SAME claimed name+version from the real package
         repository, inside a fresh, disposable container. No pre-built
         reference database is used, unlike blint's blintdb approach,
         this works for any fetchable package/version, not just ones
         someone already ingested into a static database.
      3. Compute a fuzzy hash (ssdeep) of both the target binary and the
         freshly-fetched reference, and compare them for similarity
         (0-100).
      4. Report the similarity score. A low score on a binary that
         claims to be a known-safe version is a strong signal something
         doesn't match, stronger than Level 3's registration check alone,
         since it inspects actual content, not just a path record.

REQUIRES: the `ssdeep` Python package, which wraps a C library and needs
the system package `libfuzzy-dev` (Debian/Ubuntu) or `ssdeep-devel`
(RHEL-family) installed first — see the module-level ImportError message
below for exact install steps. This is the only check in this proposal
with an external system dependency beyond Docker itself.

LIMITATIONS, stated directly rather than left implicit:
  - Requires network access at scan time to fetch the reference, and
    shifts trust to the package repository being fetched from, rather
    than eliminating a trust dependency entirely.
  - Does not cleanly apply to compiled-from-source binaries, which are
    this thesis's own core case: a legitimate binary compiled with
    different flags or a different compiler version than the reference
    package would likely score as dissimilar purely from build
    differences, a false positive, not a real finding. This check is
    only reliable for package-manager-installed binaries with a real,
    fetchable apt equivalent.
  - Fully defeated by packing (see step 1 above); only meaningful for
    structurally normal binaries.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    load_syft_binary_detections,
    read_elf_shoff,
    contains_upx_signature,
    fetch_reference_package_file,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)

SIMILARITY_THRESHOLD = 70  # below this score, flag for review — a heuristic starting point, not empirically tuned


def compute_fuzzy_hash(filepath: str):
    """
    Computes an ssdeep fuzzy hash for a file. Returns None (rather than
    raising) if the ssdeep package isn't installed, so this check can
    fail gracefully and report why, instead of crashing the whole suite.
    """
    try:
        import ssdeep
    except ImportError:
        return None
    try:
        return ssdeep.hash_from_file(filepath)
    except Exception:
        return None


def compare_fuzzy_hashes(hash1: str, hash2: str):
    """Returns a 0-100 similarity score, or None if ssdeep isn't available."""
    try:
        import ssdeep
    except ImportError:
        return None
    try:
        return ssdeep.compare(hash1, hash2)
    except Exception:
        return None


def is_structurally_packed(filepath: str) -> bool:
    """Same logic as Level 2: absent section header table means packed/compressed."""
    e_shoff = read_elf_shoff(filepath)
    return e_shoff is None or e_shoff == 0


def run(exported_fs_root: str, syft_json_path: str, base_image: str = "debian:bookworm-slim") -> list[dict]:
    """
    Returns one finding per binary-type Syft detection that is
    structurally eligible for comparison (i.e. not packed).
    """
    # Fail fast and clearly if ssdeep isn't installed, rather than
    # silently producing an empty, misleading report.
    try:
        import ssdeep  # noqa: F401
    except ImportError:
        return [{
            "error": "ssdeep is not installed",
            "fix": ("Install the system library first, then the Python binding:\n"
                    "  Debian/Ubuntu: sudo apt-get install libfuzzy-dev\n"
                    "  RHEL/Fedora:   sudo dnf install ssdeep-devel\n"
                    "  Then:          pip install ssdeep --break-system-packages"),
        }]

    binary_detections = load_syft_binary_detections(syft_json_path)
    root = Path(exported_fs_root)
    findings = []

    for detection in binary_detections:
        full_path = str(root / detection["path"].lstrip("/"))
        if not os.path.isfile(full_path):
            continue

        if is_structurally_packed(full_path):
            findings.append({
                "name": detection["name"], "version": detection["version"], "path": detection["path"],
                "status": "SKIPPED_PACKED",
                "note": "Fuzzy hash comparison is not meaningful against a packed binary.",
            })
            continue

        reference_path = fetch_reference_package_file(
            detection["name"], detection["version"], detection["path"], base_image=base_image,
        )
        if reference_path is None:
            findings.append({
                "name": detection["name"], "version": detection["version"], "path": detection["path"],
                "status": "REFERENCE_UNAVAILABLE",
                "note": "Could not fetch this exact name/version from the package repository "
                        "(compiled-from-source binaries have no apt equivalent to compare against).",
            })
            continue

        target_hash = compute_fuzzy_hash(full_path)
        reference_hash = compute_fuzzy_hash(reference_path)
        os.remove(reference_path)

        if target_hash is None or reference_hash is None:
            status = "HASH_FAILED"
            similarity = None
        else:
            similarity = compare_fuzzy_hashes(target_hash, reference_hash)
            status = "OK" if (similarity or 0) >= SIMILARITY_THRESHOLD else "LOW_SIMILARITY"

        findings.append({
            "name": detection["name"], "version": detection["version"], "path": detection["path"],
            "similarity_score": similarity,
            "status": status,
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if findings and "error" in findings[0]:
        print(f"Fuzzy hash baseline: {findings[0]['error']}")
        print(findings[0]["fix"])
        return

    if not findings:
        print("Fuzzy hash baseline: no binary-type detections found.")
        return

    flagged = sum(1 for f in findings if f.get("status") == "LOW_SIMILARITY")
    print(f"Fuzzy hash baseline: {len(findings)} binary detection(s) checked, {flagged} low-similarity.\n")
    for f in findings:
        print(f"{f['name']} {f['version']}  ({f['path']})")
        if f["status"] == "SKIPPED_PACKED":
            print(f"  Status: SKIPPED_PACKED — {f['note']}")
        elif f["status"] == "REFERENCE_UNAVAILABLE":
            print(f"  Status: REFERENCE_UNAVAILABLE — {f['note']}")
        else:
            marker = "  <-- LOW SIMILARITY" if f["status"] == "LOW_SIMILARITY" else ""
            print(f"  Similarity to fetched reference: {f['similarity_score']}  ({f['status']}){marker}")
        print()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 fuzzy_hash_baseline.py <exported_fs_root> <syft.json> [test_id] [base_image]")
        sys.exit(1)

    fs_root, syft_json = sys.argv[1], sys.argv[2]
    test_id = sys.argv[3] if len(sys.argv) > 3 else "unnamed"
    base_image = sys.argv[4] if len(sys.argv) > 4 else "debian:bookworm-slim"

    out_dir = get_results_dir("NEW5", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root, syft_json, base_image)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")
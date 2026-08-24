"""
metadata_consistency.py  (New Check 1)
========================================
Gap type: Validation
Catches: RQ4 Case 2 (metadata version spoofing) — the lockfile's
'resolved' field still pointed to the original version's download URL
even after the 'version' field was edited to claim a patch. No execution
required, this is pure text/JSON cross-referencing.

Population: npm packages found directly on disk (node_modules), not
routed through Syft's output, since the whole point is to catch
inconsistencies a scanner never checks in the first place.

Logic:
    For each npm package directory found:
      1. Read package.json's own "version" field.
      2. Read node_modules/.package-lock.json's entry for this package
         (both its "version" and "resolved" fields, if present).
      3. Read the root package-lock.json's entry for this package
         (same two fields).
      4. Extract the version embedded in each "resolved" URL.
      5. Compare every version claim found against every other one.
         Any disagreement is flagged as METADATA_INCONSISTENT.

LIMITATION: this only checks npm's specific redundant-record pattern.
Other ecosystems have different (or no) equivalent redundancy; this
check does not generalize automatically to deb/python metadata.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    find_npm_package_dirs,
    read_json_safe,
    extract_version_from_resolved_url,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)


def run(exported_fs_root: str) -> list[dict]:
    """
    Returns one finding per npm package directory found on disk, noting
    every version claim discovered and whether they all agree.
    """
    findings = []
    root = Path(exported_fs_root)

    for pkg_dir in find_npm_package_dirs(exported_fs_root):
        pkg_name = os.path.basename(pkg_dir)
        pkg_json = read_json_safe(os.path.join(pkg_dir, "package.json"))
        if pkg_json is None:
            continue

        own_version = pkg_json.get("version")
        claims = {"package.json": own_version}

        # Search upward from this package dir for the nearest
        # node_modules/.package-lock.json and root package-lock.json,
        # since either may sit several directories above a nested package.
        for lockfile_name, label in [
            (".package-lock.json", "node_modules/.package-lock.json"),
            ("package-lock.json", "package-lock.json"),
        ]:
            for candidate_dir in [root] + list(root.rglob("node_modules")):
                candidate = candidate_dir / lockfile_name if lockfile_name.startswith(".") \
                    else candidate_dir.parent / lockfile_name
                lock_data = read_json_safe(str(candidate))
                if lock_data is None:
                    continue
                entry = lock_data.get("packages", {}).get(f"node_modules/{pkg_name}") \
                    or lock_data.get("dependencies", {}).get(pkg_name)
                if entry:
                    claims[f"{label}:version"] = entry.get("version")
                    resolved = entry.get("resolved")
                    if resolved:
                        claims[f"{label}:resolved_url_version"] = extract_version_from_resolved_url(resolved)
                    break  # first matching lockfile found is enough

        distinct_versions = set(v for v in claims.values() if v is not None)
        consistent = len(distinct_versions) <= 1

        findings.append({
            "package": pkg_name,
            "claims": claims,
            "consistent": consistent,
            "status": "CONSISTENT" if consistent else "METADATA_INCONSISTENT",
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("Metadata consistency: no npm packages found.")
        return

    flagged = sum(1 for f in findings if not f["consistent"])
    print(f"Metadata consistency: {len(findings)} npm package(s) checked, {flagged} inconsistent.\n")
    for f in findings:
        marker = "  <-- INCONSISTENT" if not f["consistent"] else ""
        print(f"{f['package']}{marker}")
        for source, version in f["claims"].items():
            print(f"    {source}: {version}")
        print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 metadata_consistency.py <exported_fs_root> [test_id]")
        sys.exit(1)

    fs_root = sys.argv[1]
    test_id = sys.argv[2] if len(sys.argv) > 2 else "unnamed"

    out_dir = get_results_dir("NEW1", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")

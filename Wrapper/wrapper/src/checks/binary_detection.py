"""
binary_detection.py
=====================
Combines what were previously two separate checks (Level 1 and Level 2)
into one, since Level 2 always runs on top of Level 1's own output —
keeping them in separate files added an import dependency between them
for no real benefit.

Gap types covered: Silence (is anything present the scanner never
mentioned at all) and Context (for anything unclassified, is it
structurally packed/compressed, so an analyst knows whether fingerprint
matching could ever have worked on it).

Logic:
    1. Enumerate every ELF binary actually present in the image filesystem.
    2. Determine which are already "accounted for" — either because Syft
       reported them directly, or because a dpkg package genuinely owns
       them (checked via .list files, with usr-merge path aliasing, since
       dpkg and the real filesystem sometimes disagree on whether a file
       lives at /bin/x or /usr/bin/x).
    3. For anything left over (unclassified), parse its ELF header to
       check whether the section header table is present. Its absence
       (e_shoff == 0) is a reliable structural signal of packing or
       compression, further tagged UPX_PACKED if UPX's signature is
       found, or UNKNOWN_PACKER otherwise.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    find_all_elf_binaries,
    load_syft_accounted_paths,
    load_dpkg_owned_paths,
    path_aliases,
    read_elf_shoff,
    sha256_of_file,
    contains_upx_signature,
    has_build_id_marker,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)


def run_packed(exported_fs_root: str, syft_json_path: str) -> list[dict]:
    """
    Every packed ELF file in the image, whether or not a package accounts
    for it.

    run() below reports only files nothing accounts for, which is the right
    population for the silence question but the wrong one for packing. A
    binary can be UPX-packed while its dpkg record sits untouched: the
    scanner still names it, so it is never unattributed, so the packing was
    never reported. That happened on the validation corpus, where a packed
    `tree` with an intact record went unmentioned by this check and was
    noticed only by the content comparison refusing to compare it.

    Whether a packed file is accounted for is recorded rather than used to
    filter, because the two facts mean different things: an unattributed
    packed file is a fingerprint that could not have worked, and an
    attributed one is a detection whose evidence cannot be checked.
    """
    all_elf_paths = find_all_elf_binaries(exported_fs_root)
    accounted = (load_syft_accounted_paths(syft_json_path)
                 | load_dpkg_owned_paths(exported_fs_root))

    findings = []
    for elf_path in all_elf_paths:
        full_path = str(Path(exported_fs_root) / elf_path.lstrip("/"))
        e_shoff = read_elf_shoff(full_path)
        if e_shoff is None or e_shoff != 0:
            continue                       # section headers present: not packed
        upx_found = contains_upx_signature(full_path)
        findings.append({
            "path": elf_path,
            "accounted_for": bool(path_aliases(elf_path) & accounted),
            "upx_signature": upx_found,
            "status": "UPX_PACKED" if upx_found else "PACKED_UNKNOWN_PACKER",
            "note": ("a fingerprint could not have matched this file, and its "
                     "content cannot be compared against a reference"),
        })
    return findings


def run(exported_fs_root: str, syft_json_path: str) -> list[dict]:
    """
    Returns one finding per unclassified ELF binary, each already
    carrying both the basic identification fields (path, hash, UPX,
    Build ID) and the structural analysis fields (e_shoff, section
    header presence, final status), in a single record.
    """
    all_elf_paths = find_all_elf_binaries(exported_fs_root)
    syft_paths = load_syft_accounted_paths(syft_json_path)
    dpkg_paths = load_dpkg_owned_paths(exported_fs_root)
    accounted_paths = syft_paths | dpkg_paths

    findings = []
    for elf_path in all_elf_paths:
        if path_aliases(elf_path) & accounted_paths:
            continue  # already tracked, under this path or a usr-merge alias

        full_path = str(Path(exported_fs_root) / elf_path.lstrip("/"))

        e_shoff = read_elf_shoff(full_path)
        upx_found = contains_upx_signature(full_path)
        section_header_present = e_shoff is not None and e_shoff != 0

        if section_header_present:
            status = "STRUCTURALLY_NORMAL"
        else:
            status = "FINGERPRINT_UNRELIABLE | UPX_PACKED" if upx_found \
                else "FINGERPRINT_UNRELIABLE | UNKNOWN_PACKER"

        findings.append({
            "path": elf_path,
            "sha256": sha256_of_file(full_path),
            "build_id_present": has_build_id_marker(full_path),
            "e_shoff": e_shoff,
            "section_header_present": section_header_present,
            "upx_signature_found": upx_found,
            "status": status,
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("Binary detection: no unclassified executables found.")
        return

    flagged = sum(1 for f in findings if f["status"] != "STRUCTURALLY_NORMAL")
    print(f"Binary detection: {len(findings)} unclassified executable(s), {flagged} structurally anomalous.\n")
    for f in findings:
        print(f"UNCLASSIFIED: {f['path']}")
        print(f"  SHA256:               {f['sha256']}")
        print(f"  Build ID:             {'PRESENT' if f['build_id_present'] else 'NOT PRESENT'}")
        print(f"  Section header table: {'PRESENT' if f['section_header_present'] else 'ABSENT'}")
        print(f"  UPX signature:        {'YES' if f['upx_signature_found'] else 'NO'}")
        print(f"  Status:               {f['status']}")
        print()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 binary_detection.py <exported_fs_root> <syft.json> [test_id]")
        sys.exit(1)

    fs_root, syft_json = sys.argv[1], sys.argv[2]
    test_id = sys.argv[3] if len(sys.argv) > 3 else "unnamed"

    out_dir = get_results_dir("BINARY", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root, syft_json)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")

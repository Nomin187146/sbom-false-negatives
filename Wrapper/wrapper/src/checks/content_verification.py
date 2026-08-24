"""
content_verification.py
=======================
Gap type: Validation.

Catches: a detection whose metadata is genuine and whose file is not. Every
other check in the wrapper reads a record --- does a package manager own this
path, does the file exist, does the version agree. All of them are satisfied
by an image where the dpkg record is exactly as apt wrote it and the binary at
that path has been replaced. Only a comparison of the bytes can notice.

Population: any detection carrying a name, a version and a path that resolves
to an ELF file. This is deliberately wider than fuzzy_hash_baseline, which
looks only at Syft's fingerprint detections (`type == "binary"`). A substituted
file under a real dpkg record is detected from metadata, not by fingerprinting,
so it never enters that population --- which would make the very case this
check exists for invisible to it.

Order of operations, following the chapter: the exact test first. If the file
is byte-identical to the archive's copy the question is settled at no cost,
with no threshold and no possibility of a false match. Only when that fails is
a similarity score computed, and only then are its costs --- disassembly, a
calibrated threshold, and the possibility of rejecting a genuine rebuild ---
worth paying.

Requires Docker and network access, to fetch the reference at scan time. That
is a real operational cost and is the reason this check is separate from the
cheap ones: package registration answers a related question from a local
lookup, and should be preferred wherever it suffices.
"""

import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import multi_facet_fuzzy as mf
from shared_utils import AptSession

# Fetching a reference costs two container starts and a download per package,
# so a scan takes minutes rather than seconds. The cap keeps it bounded and is
# reported in the output, so a truncated run is never mistaken for a complete
# one --- but it must be high enough to cover an ordinary base image, because
# packages are examined in the order the SBOM lists them and a low cap simply
# stops partway through the alphabet. A first run capped at 40 never reached
# psmisc or tree, which is not a sampling strategy, it is an accident.
# A ceiling against a pathological image, not a sampling rule. With the
# breadth-first ordering below, a run that reaches it has already compared at
# least one file of every package, so truncation costs depth rather than
# coverage. An ordinary base image produces six to eight hundred comparisons.
MAX_COMPARISONS = 2000


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# Every executable a package owns is compared, not one of them.
# An earlier version took a single file per package, to avoid paying for a
# second fetch of the same archive. That was wrong, and a held-out corpus
# showed why: bsdextrautils ships col, colcrt, colrm, column, hexdump, rev
# and ul, the substituted binary was column, and the check examined col,
# found it genuine and stopped. An attacker replaces whichever file is
# useful, so checking the alphabetically first one would have missed the
# substitution in six cases out of seven. The earlier corpus did not reveal
# this only because the package it used, file, ships exactly one binary.
# The extra cost is smaller than it looks: the reference cache is keyed by
# path, but all paths in a package come from one download, so after the
# first file of a package the rest are local work. Libraries are included as
# well as executables --- a substituted .so is no less of an attack, and the
# ordering below only decides what is examined first, not what is skipped.
# High enough to cover the largest package in a base image rather than to
# sample it. coreutils owns more than a hundred executables, and a cap of
# twelve meant a substitution at /usr/bin/whoami was unreachable --- the same
# defect as a cap of one, moved further down the alphabet. The bound exists
# only so that a pathological package cannot make a scan unbounded, and it is
# reported when reached.
MAX_FILES_PER_PACKAGE = 200
_PREFERRED = ("/usr/bin/", "/bin/", "/usr/sbin/", "/sbin/")


def _owned_files(root: Path, package: str):
    """
    The files a dpkg package installed, from its own .list file.

    Syft's locations for a deb package point at the metadata it was read
    from --- /var/lib/dpkg/status and the like --- not at the files the
    package contains. Taking those locations literally would mean this check
    found no ELF file for any system package and quietly examined nothing,
    which is indistinguishable in the output from finding nothing wrong.
    """
    for cand in (root / "var/lib/dpkg/info" / f"{package}.list",
                 root / "var/lib/dpkg/info" / f"{package}:arm64.list",
                 root / "var/lib/dpkg/info" / f"{package}:amd64.list"):
        if cand.is_file():
            try:
                return [l.strip() for l in cand.read_text(errors="replace").splitlines()
                        if l.startswith("/")]
            except OSError:
                return []
    return []


def _candidates(exported_fs_root: str, syft_json_path: str):
    """(name, version, path) for every detection resolving to a real file."""
    import json
    root = Path(exported_fs_root)
    try:
        doc = json.loads(Path(syft_json_path).read_text())
    except (OSError, ValueError):
        return []

    per_package, seen = [], set()
    for a in doc.get("artifacts", []) or []:
        name, version = a.get("name"), a.get("version")
        if not name or not version:
            continue

        paths = [l.get("path") for l in (a.get("locations") or []) if l.get("path")]
        # a deb package's real files come from its .list, not from Syft
        paths += _owned_files(root, name)
        paths.sort(key=lambda p: (not p.startswith(_PREFERRED),
                                  Path(p).name != name, p))

        mine = []
        for p in paths:
            key = (name, version, p)
            if key in seen:
                continue
            seen.add(key)
            f = root / p.lstrip("/")
            # Skip symlinks. A library ships as libfoo.so.1.2.3 with
            # libfoo.so.1 pointing at it, and both look like ELF files here
            # because is_file() follows the link. The reference is located
            # inside the extracted archive with `find -type f`, which never
            # matches a symlink, so choosing the link name means the fetch
            # fails and the package is reported as having no apt equivalent
            # when it plainly does.
            if f.is_symlink() or not f.is_file() or not mf.is_elf(str(f)):
                continue
            mine.append(key)
            if len(mine) >= MAX_FILES_PER_PACKAGE:
                break
        if mine:
            per_package.append(mine)

    # Breadth first: one file of every package before a second file of any.
    # Taking each package's files in turn until a global budget runs out means
    # the budget is spent alphabetically. Measured on an ordinary image, libc6
    # alone claimed two hundred files and coreutils another hundred, the run
    # stopped at libuuid1, and every package after it was reported as clean
    # without a single file having been compared. The seeded substitution was
    # in perl-base and was never examined.
    # Interleaving means a truncated run covers every package shallowly rather
    # than a prefix of them deeply. It also makes the first pass the most
    # valuable one, since a package's own executable sorts first within it.
    out = []
    for depth in range(max((len(m) for m in per_package), default=0)):
        for mine in per_package:
            if depth < len(mine):
                out.append(mine[depth])
    return out


def run(exported_fs_root: str, syft_json_path: str,
        base_image: str = "debian:bookworm-slim") -> list:
    with AptSession(base_image) as apt:
        return _run(exported_fs_root, syft_json_path, apt)


def _run(exported_fs_root, syft_json_path, apt):
    root = Path(exported_fs_root)
    findings = []
    examined = 0

    for name, version, rel in _candidates(exported_fs_root, syft_json_path):
        target = root / rel.lstrip("/")

        if examined >= MAX_COMPARISONS:
            findings.append({"status": "TRUNCATED",
                             "note": f"stopped after {MAX_COMPARISONS} file "
                                     f"comparisons; more remain unexamined"})
            break
        examined += 1

        entry = {"name": name, "version": version, "path": rel}

        # Packing destroys byte structure, so any comparison against an
        # unpacked reference scores near zero whether or not anything is
        # wrong. Reporting that as a mismatch would be a false positive on
        # compression; the context check is what speaks to packed files.
        sections = mf.parse_sections(str(target))
        if not sections:
            entry["status"] = "SKIPPED_PACKED"
            findings.append(entry)
            continue

        ref = apt.fetch(name, version, rel)
        if ref is None:
            entry["status"] = "REFERENCE_UNAVAILABLE"
            entry["note"] = ("no fetchable package of this name and version; "
                             "expected for anything built from source")
            findings.append(entry)
            continue

        try:
            # 1. the exact test
            if _sha256(str(target)) == _sha256(ref):
                entry["status"] = "VERIFIED_EXACT"
                entry["note"] = "byte-identical to the archive's build"
                findings.append(entry)
                continue

            # 2. only now, the similarity comparison
            cmp = mf.compare_binaries(str(target), ref)
            if "error" in cmp:
                entry["status"] = "NO_VERDICT"
                entry["note"] = cmp["error"]
                findings.append(entry)
                continue

            verdict = cmp.get("verdict")
            entry["verdict"] = verdict
            entry["evidence"] = cmp.get("evidence")
            entry["scores"] = {
                # the deciding code facet first, then the second reading
                "code_ngfh_mnemonic": cmp.get("text_mnem_ngfh"),
                "code_tlsh_mnemonic": cmp.get("text_mnem_tlsh"),
                "strings_containment": (cmp.get("strings") or {}).get("containment"),
                "constants_containment": (cmp.get("constants") or {}).get("containment"),
                "whole_file_ssdeep": cmp.get("raw"),
            }
            if verdict in ("SAME_SOFTWARE_SAME_BUILD",
                           "SAME_SOFTWARE_DIFFERENT_BUILD"):
                entry["status"] = "VERIFIED_SIMILAR"
            elif verdict == "NOT_THIS_SOFTWARE":
                entry["status"] = "CONTENT_MISMATCH"
                entry["note"] = ("the record is genuine but the bytes at this "
                                 "path are not this package's")
            else:
                entry["status"] = "NO_VERDICT"
            findings.append(entry)
        finally:
            try:
                os.remove(ref)
            except OSError:
                pass

    return findings


def print_report(findings: list) -> None:
    print("=" * 70)
    print("CONTENT VERIFICATION")
    print("=" * 70)
    if not findings:
        print("  nothing examined: no detection resolved to an ELF file")
        return
    order = ["CONTENT_MISMATCH", "NO_VERDICT", "SKIPPED_PACKED",
             "REFERENCE_UNAVAILABLE", "VERIFIED_SIMILAR", "VERIFIED_EXACT",
             "TRUNCATED"]
    by = {}
    for f in findings:
        by.setdefault(f.get("status"), []).append(f)
    for status in order:
        items = by.get(status)
        if not items:
            continue
        print(f"\n  {status}  ({len(items)})")
        for f in items[:20]:
            if "name" not in f:
                print(f"     {f.get('note')}")
                continue
            line = f"     {f['name']:24}{str(f.get('version'))[:18]:20}{f.get('path','')}"
            print(line)
            if status == "CONTENT_MISMATCH":
                s = f.get("scores", {})
                print(f"        whole file {s.get('whole_file_ssdeep')}, "
                      f"code TLSH {s.get('code_tlsh_mnemonic')}, "
                      f"strings {s.get('strings_containment')}")
        if len(items) > 20:
            print(f"     ... and {len(items) - 20} more")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("usage: content_verification.py <exported_fs_root> <syft.json>")
    print_report(run(sys.argv[1], sys.argv[2]))

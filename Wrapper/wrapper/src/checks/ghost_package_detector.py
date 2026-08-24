"""
ghost_package_detector.py  (New Check 2)
==========================================
Gap type: Validation
Catches: the metadata false-positive route from RQ4's "Manufacturing
False Positives" section — a fabricated metadata entry naming a real,
severe CVE for a package that was never actually installed.

Population: every package Syft reports, regardless of detection type.
This is the reverse of binary_detection.py (L1): instead of asking
"does this real file have metadata," it asks "does this metadata entry
have a real file behind it."


WHY THIS FILE WAS REWRITTEN
---------------------------
The first implementation asked a single question: does at least one of
the artifact's claimed Syft locations exist on disk? Testing showed that
question can never return a useful negative for several ecosystems,
because the claimed location is often a file that exists no matter what
is or is not installed. Three distinct failure modes were observed
against Dockerfile.ghost-combined:

  1. Shared metadata store. Every deb-type artifact lists
     /var/lib/dpkg/status among its locations. That file is shared by
     every package in the image and always exists, so the old check
     answered "backed" for all of them. The fabricated
     totally-fake-ghost-package entry listed that file and nothing else,
     and was still passed as clean.

  2. Name-inherited evidence. Syft associates dpkg file lists by package
     name, so the fabricated "openssl 1.1.1-fabricated" stanza inherited
     the genuine openssl package's locations, including
     /var/lib/dpkg/info/openssl.list. A fabricated record was thereby
     corroborated by the real files of the package whose name it borrowed.

  3. Self-referential evidence. The fabricated Python entries listed
     their own .dist-info/METADATA file as their location. That file
     exists because the injection created it. The evidence and the claim
     are the same artifact, so the existence test is satisfied trivially.

The rewrite therefore does not ask whether a claimed location exists. It
asks whether *package-owned payload* exists: files that the package
manager records as belonging to this specific installation, and that are
not the metadata record itself. Locations that fall into any of the three
categories above are classified and explicitly refused as evidence.


LOGIC
-----
For each artifact, resolve evidence per ecosystem:

  deb     Read /var/lib/dpkg/info/<name>.list (and <name>:<arch>.list).
          Payload files are the entries in that list, checked for
          existence with usr-merge path aliasing. No .list file at all
          means the status stanza claims an installation that dpkg never
          recorded. Additionally, the status file itself is parsed and
          duplicate stanzas for the same package and architecture are
          flagged, which is what catches case 2 above at its root, since
          a genuine dpkg database never contains two stanzas for the
          same package.

  python  Locate the .dist-info or .egg-info directory from the claimed
          location, read RECORD, and treat only the entries *outside*
          that directory as payload. If RECORD is absent, fall back to
          top_level.txt and then to a sibling module lookup. A dist-info
          directory holding nothing but METADATA is reported as
          METADATA_ONLY rather than clean.

  npm     Require node_modules/<name>/package.json to exist. A
          package-lock.json entry alone is not accepted as evidence.

  binary  Require the fingerprinted file itself to exist.

Anything else is reported UNVERIFIABLE rather than clean, so that an
unsupported ecosystem is visible as an unanswered question instead of
being silently counted as a pass.


STATUSES
--------
  OK                        Payload files resolved and present.
  PARTIAL_FILES_MISSING     Ownership record exists, some payload gone.
  GHOST_PACKAGE_ENTRY       No package-owned payload evidence at all.
  METADATA_ONLY             Only the package's own metadata descriptor.
  DUPLICATE_METADATA_RECORD Two dpkg stanzas for one package identity.
  UNVERIFIABLE              Nothing to verify, or no resolver for this type.

"OK" is preserved as the sole clean status so that the compaction in
run_full_suite.py (which collapses entries whose status is "OK") keeps
working unchanged.


CALIBRATION AGAINST A REAL IMAGE
--------------------------------
A first version of this rewrite was run against the combined injection
image and flagged 153 of 406 artifacts. Nearly all of those were wrong,
in three distinct ways, each of which is now handled:

  - 94 deb packages reported PARTIAL_FILES_MISSING because
    debian:bookworm-slim deletes documentation, manual pages and locale
    files while leaving the .list files that reference them. For adduser
    alone, 125 of 148 recorded files were absent, every one of them under
    /usr/share/doc. Missing documentation is now excluded from the
    payload test, both by honouring the path-exclude directives the image
    itself declares and by a fallback prefix list.

  - 55 npm packages reported DUPLICATE_METADATA_RECORD because an npm
    tree legitimately contains many copies of one package name at
    different versions and depths. minipass appeared nine times. The
    duplicate rule now applies only to dpkg, where the database really
    does guarantee one record per package and architecture. For npm the
    count of same-named installations is recorded on the finding as
    context for the duplicate-name limitation, and is not a detection.

  - The project's own package.json, created by npm init, reported
    GHOST_PACKAGE_ENTRY because a project is not a dependency and has no
    node_modules entry. It is now recognised as a project manifest.

The lesson is the same one the check itself is about. A flag that fires
on 38 percent of an ordinary image is measuring how the image was built,
not whether its packages are real.


KNOWN LIMITATIONS
-----------------
  - dpkg and npm resolution is Debian-family and Node specific. On
    Alpine or RHEL-family images deb resolution finds no database and
    every deb-type artifact would report UNVERIFIABLE, not GHOST.
  - A fabricated record that borrows the name of a genuinely installed
    package still resolves that package's real payload files. It is
    caught by the duplicate-record rule, not by the payload rule, and
    only when both records are visible in the same metadata store.
  - Payload existence is checked, not payload authenticity. A record
    whose files exist but have been replaced is out of scope here, and
    is the question the fuzzy hash check answers instead.
  - The documentation exclusion is a deliberate loss of sensitivity. A
    package whose only genuine content is documentation reports
    UNVERIFIABLE rather than clean, and files deleted from /usr/share/doc
    are no longer visible to this check at all.
  - Duplicate detection reads the status file as it exists at scan time.
    An injection that replaces the genuine stanza rather than appending
    beside it leaves one record and is not caught here.
"""

import csv
import fnmatch
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    path_aliases,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)


# Locations that must never be accepted as evidence of an installation

# Shared metadata stores: one file, many packages. Present regardless of
# whether any particular package is installed.
SHARED_METADATA_BASENAMES = {
    "status",              # /var/lib/dpkg/status
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "Gemfile.lock",
    "go.mod",
    "go.sum",
    "Cargo.lock",
    "poetry.lock",
    "Pipfile.lock",
    "requirements.txt",
    "composer.lock",
    "installed",           # /lib/apk/db/installed
}

# Self-referential descriptors: the metadata record itself, which exists
# by construction whenever the record was fabricated.
SELF_REFERENTIAL_BASENAMES = {
    "METADATA",
    "PKG-INFO",
    "RECORD",
    "WHEEL",
    "INSTALLER",
}

MISSING_SAMPLE_LIMIT = 5

# Paths that carry no executable content. Slim and Docker-official base
# images delete these at build time while leaving the dpkg .list files
# that reference them intact, so a missing entry under one of these
# prefixes is a property of how the image was built and says nothing
# about whether the package is really installed. Measured on
# debian:bookworm-slim, 293 of 349 sampled missing entries were under
# /usr/share/doc alone.
NON_FUNCTIONAL_PREFIXES = (
    "/usr/share/doc/",
    "/usr/share/doc-base/",
    "/usr/share/man/",
    "/usr/share/info/",
    "/usr/share/locale/",
    "/usr/share/lintian/",
    "/usr/share/bug/",
    "/usr/share/menu/",
)


# Two further kinds of listed-but-absent file, found on held-out clean images
# where they were the only findings the wrapper made.
#   Runtime state. apt.list records /var/lib/apt/lists/partial, a directory
#   apt creates for its own working files. Every image that ends with
#   `rm -rf /var/lib/apt/lists/*` deletes it, which is close to every image
#   published. Its absence says the image was cleaned, not that apt is a
#   ghost.
#   Derived bytecode. A Python package's RECORD lists the .pyc files written
#   when it was installed. They are generated from the .py files, which are
#   checked, and images frequently strip them. On python:3.12-slim this made
#   102 of pip's 844 recorded files read as missing.
RUNTIME_STATE_PREFIXES = (
    "/var/lib/apt/lists/",
    "/var/cache/",
    "/var/log/",
    "/var/run/",
    "/run/",
    "/tmp/",
)


def is_functional_path(path: str) -> bool:
    """
    False for documentation, locale, packaging metadata, runtime state and
    derived bytecode --- anything whose absence is a property of how the
    image was built rather than of whether the package is really there.

    Paths arrive both absolute (dpkg .list) and relative (Python RECORD), so
    the segment tests below are written to work on either.
    """
    if path.startswith(NON_FUNCTIONAL_PREFIXES):
        return False
    if path.startswith(RUNTIME_STATE_PREFIXES):
        return False
    segments = path.split("/")
    if "__pycache__" in segments:
        return False
    if path.endswith((".pyc", ".pyo")):
        return False
    return True


def classify_location(path: str) -> str:
    """
    Label a claimed Syft location by what kind of evidence it could be.
    Returns one of: shared_metadata_store, self_referential_metadata,
    ownership_record, payload.
    """
    base = os.path.basename(path)

    if path == "/var/lib/dpkg/status" or base in SHARED_METADATA_BASENAMES:
        return "shared_metadata_store"
    if base in SELF_REFERENTIAL_BASENAMES:
        return "self_referential_metadata"
    # /var/lib/dpkg/info/<pkg>.{list,md5sums,conffiles,postinst,...}
    if "/var/lib/dpkg/info/" in path:
        return "ownership_record"
    # /usr/share/doc/<pkg>/copyright and friends are shipped by the real
    # package, but Syft attaches them by name, so they are inheritable.
    if path.startswith("/usr/share/doc/"):
        return "ownership_record"
    return "payload"


def path_present(root: Path, container_path: str) -> bool:
    """
    True if the container path (or any usr-merge alias of it) exists in
    the exported filesystem. lexists is used so that a dangling symlink
    still counts as a file the package placed there.
    """
    for alias in path_aliases(container_path):
        candidate = root / alias.lstrip("/")
        if os.path.lexists(candidate):
            return True
    return False


# Syft parsing

def load_all_syft_artifacts(syft_json_path: str) -> list[dict]:
    """Every artifact Syft reported, with name, version, type, and locations."""
    with open(syft_json_path, "r") as f:
        data = json.load(f)

    artifacts = []
    for artifact in data.get("artifacts", []):
        locations = [loc.get("path") for loc in artifact.get("locations", []) if loc.get("path")]
        metadata = artifact.get("metadata") or {}
        artifacts.append({
            "name": artifact.get("name"),
            "version": artifact.get("version"),
            "type": artifact.get("type"),
            "locations": locations,
            "architecture": metadata.get("architecture") if isinstance(metadata, dict) else None,
        })
    return artifacts


# dpkg evidence

def parse_dpkg_status_stanzas(root: Path) -> list[dict]:
    """
    Split /var/lib/dpkg/status into stanzas and pull out the identity
    fields. Returns [] if there is no dpkg database at all.
    """
    status_path = root / "var" / "lib" / "dpkg" / "status"
    if not status_path.is_file():
        return []

    try:
        raw = status_path.read_text(errors="ignore")
    except (IOError, OSError):
        return []

    stanzas = []
    for block in raw.split("\n\n"):
        if not block.strip():
            continue
        fields = {}
        for line in block.splitlines():
            if line.startswith((" ", "\t")):
                continue  # continuation of a folded field, not needed here
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key.strip().lower()] = value.strip()
        if "package" in fields:
            stanzas.append({
                "package": fields["package"],
                "version": fields.get("version"),
                "architecture": fields.get("architecture"),
                "status": fields.get("status"),
            })
    return stanzas


def find_duplicate_dpkg_identities(stanzas: list[dict]) -> dict:
    """
    A genuine dpkg database holds at most one stanza per package and
    architecture. More than one means a record was injected. Returns
    {package_name: [versions]} for the offending names only.
    """
    seen = defaultdict(list)
    for stanza in stanzas:
        key = (stanza["package"], stanza.get("architecture"))
        seen[key].append(stanza.get("version"))

    duplicates = {}
    for (package, _arch), versions in seen.items():
        if len(versions) > 1:
            duplicates[package] = versions
    return duplicates


def load_dpkg_path_exclusions(root: Path) -> list[str]:
    """
    Read every path-exclude glob declared in /etc/dpkg/dpkg.cfg and
    /etc/dpkg/dpkg.cfg.d/*. Docker's official Debian images ship such a
    file, which is why documentation listed in a package's .list file is
    genuinely absent from the installed image. Honouring the image's own
    declaration is more precise than a fixed prefix list, so both are
    applied: this first, NON_FUNCTIONAL_PREFIXES as the fallback for
    images that strip documentation without declaring it.
    """
    globs = []
    config_paths = []

    main_config = root / "etc" / "dpkg" / "dpkg.cfg"
    if main_config.is_file():
        config_paths.append(main_config)

    config_dir = root / "etc" / "dpkg" / "dpkg.cfg.d"
    if config_dir.is_dir():
        config_paths.extend(sorted(p for p in config_dir.iterdir() if p.is_file()))

    for config_path in config_paths:
        try:
            for line in config_path.read_text(errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("path-exclude"):
                    _, _, value = line.partition("=")
                    if value.strip():
                        globs.append(value.strip())
        except (IOError, OSError):
            continue

    return globs


def build_dpkg_list_index(root: Path) -> dict:
    """
    Map package name to its .list file. Both plain <name>.list and the
    multiarch <name>:<arch>.list spelling are indexed under the bare name.
    """
    index = defaultdict(list)
    info_dir = root / "var" / "lib" / "dpkg" / "info"
    if not info_dir.is_dir():
        return index

    for list_file in info_dir.glob("*.list"):
        stem = list_file.name[: -len(".list")]
        bare = stem.split(":", 1)[0]
        index[bare].append(list_file)
    return index


def resolve_deb_evidence(artifact: dict, root: Path, list_index: dict,
                          excluded_globs: list[str]) -> dict:
    """
    Payload evidence for a deb package is the contents of its .list file,
    restricted to files the image was actually built to contain. The
    status file is never consulted as evidence, only as identity.
    """
    name = artifact["name"]
    list_files = list_index.get(name, [])

    if not list_files:
        return {
            "evidence_class": "none",
            "evidence_path": None,
            "files_expected": 0,
            "files_missing": 0,
            "missing_sample": [],
            "status": "GHOST_PACKAGE_ENTRY",
            "note": ("status record claims this package is installed, but dpkg "
                     "recorded no file list for it in /var/lib/dpkg/info"),
        }

    recorded = []
    for list_file in list_files:
        try:
            with open(list_file, "r", errors="ignore") as f:
                for line in f:
                    entry = line.strip()
                    if entry and entry != "/.":
                        recorded.append(entry)
        except (IOError, OSError):
            continue

    # Drop entries the image was never built to contain, so that a
    # documentation-stripped base image does not read as a half-deleted
    # package. Anything excluded here is reported as a count, not
    # silently discarded.
    expected = [
        p for p in recorded
        if is_functional_path(p)
        and not any(fnmatch.fnmatchcase(p, glob) for glob in excluded_globs)
    ]
    excluded_count = len(recorded) - len(expected)

    missing = [p for p in expected if not path_present(root, p)]

    if not recorded:
        status = "GHOST_PACKAGE_ENTRY"
        note = "file list exists but is empty"
    elif not expected:
        status = "UNVERIFIABLE"
        note = ("every file dpkg records for this package is documentation or "
                "locale content excluded from this image, so no functional "
                "payload remains to verify")
    elif len(missing) == len(expected):
        status = "GHOST_PACKAGE_ENTRY"
        note = "every functional file dpkg records for this package is absent from the image"
    elif missing:
        status = "PARTIAL_FILES_MISSING"
        note = f"{len(missing)} of {len(expected)} functional files are absent from the image"
    else:
        status = "OK"
        note = None

    return {
        "evidence_class": "payload_files",
        "evidence_path": str(list_files[0].relative_to(root)),
        "files_expected": len(expected),
        "files_missing": len(missing),
        "files_excluded_by_image": excluded_count,
        "missing_sample": missing[:MISSING_SAMPLE_LIMIT],
        "status": status,
        "note": note,
    }


# Python evidence

def normalize_python_name(name: str) -> str:
    """PEP 503 normalisation, so flask, Flask and fl_ask compare equal."""
    return re.sub(r"[-_.]+", "-", name or "").lower()


def find_python_metadata_dir(artifact: dict, root: Path):
    """
    Locate the .dist-info or .egg-info directory backing this artifact,
    starting from its claimed locations.
    """
    for loc in artifact["locations"]:
        parent = os.path.dirname(loc)
        if parent.endswith(".dist-info") or parent.endswith(".egg-info"):
            candidate = root / parent.lstrip("/")
            if candidate.is_dir():
                return candidate
        if loc.endswith(".dist-info") or loc.endswith(".egg-info"):
            candidate = root / loc.lstrip("/")
            if candidate.is_dir():
                return candidate
    return None


def resolve_python_evidence(artifact: dict, root: Path) -> dict:
    """
    Payload evidence for a Python package is any file RECORD lists that
    lives outside the metadata directory. METADATA alone is refused.
    """
    meta_dir = find_python_metadata_dir(artifact, root)

    if meta_dir is None:
        return {
            "evidence_class": "none",
            "evidence_path": None,
            "files_expected": 0,
            "files_missing": 0,
            "missing_sample": [],
            "status": "GHOST_PACKAGE_ENTRY",
            "note": "no .dist-info or .egg-info directory found for this artifact",
        }

    site_dir = meta_dir.parent
    record_path = meta_dir / "RECORD"
    payload_entries = []

    if record_path.is_file():
        try:
            with open(record_path, "r", errors="ignore", newline="") as f:
                for row in csv.reader(f):
                    if not row or not row[0]:
                        continue
                    rel = row[0]
                    # Skip the metadata directory's own contents.
                    if rel.startswith(meta_dir.name + "/"):
                        continue
                    # A RECORD lists the .pyc files written when the package
                    # was installed. They are generated from the .py files,
                    # which are checked, and slim images routinely delete
                    # them: on python:3.12-slim this made 102 of pip's 844
                    # entries read as missing and produced the only ghost
                    # finding on a clean image. The dpkg branch filters these
                    # through is_functional_path; this branch did not, which
                    # is why fixing the shared helper alone left pip flagged.
                    if not is_functional_path(rel):
                        continue
                    payload_entries.append(rel)
        except (IOError, OSError):
            pass

    if not payload_entries:
        # No RECORD, or a RECORD listing nothing but its own directory.
        # Fall back to top_level.txt, then to a sibling module lookup.
        top_level = meta_dir / "top_level.txt"
        candidates = []
        if top_level.is_file():
            try:
                candidates = [line.strip() for line in top_level.read_text(errors="ignore").splitlines() if line.strip()]
            except (IOError, OSError):
                candidates = []
        if not candidates:
            candidates = [normalize_python_name(artifact["name"]).replace("-", "_")]

        found = []
        for module in candidates:
            if (site_dir / module).is_dir() or (site_dir / f"{module}.py").is_file():
                found.append(module)

        if found:
            return {
                "evidence_class": "module_directory",
                "evidence_path": str((site_dir / found[0]).relative_to(root)),
                "files_expected": len(candidates),
                "files_missing": len(candidates) - len(found),
                "missing_sample": [m for m in candidates if m not in found][:MISSING_SAMPLE_LIMIT],
                "status": "OK",
                "note": "verified via top-level module rather than RECORD",
            }

        return {
            "evidence_class": "self_referential_metadata",
            "evidence_path": str(meta_dir.relative_to(root)),
            "files_expected": 0,
            "files_missing": 0,
            "missing_sample": [],
            "status": "METADATA_ONLY",
            "note": ("metadata directory contains no RECORD payload and no importable "
                     "module was found beside it, so the only evidence for this package "
                     "is the metadata record itself"),
        }

    missing = [rel for rel in payload_entries if not (site_dir / rel).exists()]

    if len(missing) == len(payload_entries):
        status = "GHOST_PACKAGE_ENTRY"
        note = "every file RECORD lists for this package is absent from the image"
    elif missing:
        status = "PARTIAL_FILES_MISSING"
        note = f"{len(missing)} of {len(payload_entries)} recorded files are absent from the image"
    else:
        status = "OK"
        note = None

    return {
        "evidence_class": "payload_files",
        "evidence_path": str(record_path.relative_to(root)),
        "files_expected": len(payload_entries),
        "files_missing": len(missing),
        "missing_sample": missing[:MISSING_SAMPLE_LIMIT],
        "status": status,
        "note": note,
    }


# npm evidence

def build_npm_package_index(root: Path) -> dict:
    """
    Map npm package name to every node_modules/<name>/package.json found
    in the image. Scoped packages (@scope/name) are indexed under their
    full scoped name. Built once, since an image can hold hundreds of
    packages and a per-artifact walk would be quadratic.
    """
    index = defaultdict(list)

    for dirpath, dirnames, _filenames in os.walk(root):
        if os.path.basename(dirpath) != "node_modules":
            continue
        for entry in dirnames:
            entry_path = os.path.join(dirpath, entry)
            if entry.startswith("@"):
                try:
                    scoped = os.listdir(entry_path)
                except OSError:
                    continue
                for sub in scoped:
                    pkg_json = os.path.join(entry_path, sub, "package.json")
                    if os.path.isfile(pkg_json):
                        index[f"{entry}/{sub}"].append(pkg_json)
            else:
                pkg_json = os.path.join(entry_path, "package.json")
                if os.path.isfile(pkg_json):
                    index[entry].append(pkg_json)
    return index


def resolve_npm_evidence(artifact: dict, root: Path, npm_index: dict) -> dict:
    """
    Payload evidence for an npm package is an installed package
    directory. A lockfile entry on its own is refused, which matches the
    standard the npm cataloger itself applies.
    """
    name = artifact["name"]
    matches = npm_index.get(name, [])

    if not matches:
        # A project's own manifest is not a dependency and never appears
        # under node_modules. Syft reports it as a package all the same,
        # so it has to be recognised here or every `npm init` project
        # reads as a ghost entry.
        for loc in artifact["locations"]:
            if os.path.basename(loc) != "package.json" or "/node_modules/" in loc:
                continue
            manifest = root / loc.lstrip("/")
            if not manifest.is_file():
                continue
            try:
                declared = json.loads(manifest.read_text(errors="ignore")).get("name")
            except (ValueError, IOError, OSError):
                declared = None
            if declared == name:
                return {
                    "evidence_class": "project_manifest",
                    "evidence_path": loc,
                    "files_expected": 1,
                    "files_missing": 0,
                    "missing_sample": [],
                    "status": "OK",
                    "note": ("this is the project's own manifest, not an installed "
                             "dependency, so no node_modules directory is expected"),
                }

        return {
            "evidence_class": "none",
            "evidence_path": None,
            "files_expected": 1,
            "files_missing": 1,
            "missing_sample": [f"node_modules/{name}/package.json"],
            "status": "GHOST_PACKAGE_ENTRY",
            "note": "no installed package directory found under any node_modules tree",
        }

    return {
        "evidence_class": "payload_files",
        "evidence_path": os.path.relpath(matches[0], root),
        "files_expected": 1,
        "files_missing": 0,
        "missing_sample": [],
        "installations_sharing_name": len(matches),
        "status": "OK",
        "note": (f"{len(matches)} installations in this image share this package name, "
                 "so a name-only match does not identify which one this record describes"
                 if len(matches) > 1 else None),
    }


# binary evidence

def resolve_binary_evidence(artifact: dict, root: Path) -> dict:
    """
    A fingerprinted binary is its own evidence. There is no shared file
    and no self-referential record here, so a plain existence test is
    sound for this type.
    """
    present = [loc for loc in artifact["locations"] if path_present(root, loc)]

    if present:
        return {
            "evidence_class": "payload_files",
            "evidence_path": present[0],
            "files_expected": len(artifact["locations"]),
            "files_missing": len(artifact["locations"]) - len(present),
            "missing_sample": [],
            "status": "OK",
            "note": None,
        }

    return {
        "evidence_class": "none",
        "evidence_path": None,
        "files_expected": len(artifact["locations"]),
        "files_missing": len(artifact["locations"]),
        "missing_sample": artifact["locations"][:MISSING_SAMPLE_LIMIT],
        "status": "GHOST_PACKAGE_ENTRY",
        "note": "the fingerprinted file is not present in the exported filesystem",
    }


# Main entry point

def run(exported_fs_root: str, syft_json_path: str) -> list[dict]:
    """
    Returns one finding per Syft artifact, describing what evidence was
    resolved for it and whether that evidence is package-owned payload
    rather than a shared or self-referential metadata file.
    """
    artifacts = load_all_syft_artifacts(syft_json_path)
    root = Path(exported_fs_root)

    dpkg_list_index = build_dpkg_list_index(root)
    dpkg_stanzas = parse_dpkg_status_stanzas(root)
    dpkg_duplicates = find_duplicate_dpkg_identities(dpkg_stanzas)
    dpkg_excluded_globs = load_dpkg_path_exclusions(root)
    npm_index = build_npm_package_index(root)

    # Duplicate detection is deliberately restricted to dpkg. It rests on
    # a guarantee the dpkg database makes and npm does not: one record per
    # package and architecture. An npm tree legitimately holds many copies
    # of one package name at different versions and different depths, so
    # applying the same rule there produced 55 false positives on the
    # combined image before this restriction was added. The npm case is
    # recorded as a note on the finding instead, since it is the
    # duplicate-name limitation discussed in the chapter rather than a
    # detection.

    findings = []
    for artifact in artifacts:
        artifact_type = artifact["type"]

        if artifact_type == "deb":
            evidence = resolve_deb_evidence(artifact, root, dpkg_list_index, dpkg_excluded_globs)
        elif artifact_type == "python":
            evidence = resolve_python_evidence(artifact, root)
        elif artifact_type == "npm":
            evidence = resolve_npm_evidence(artifact, root, npm_index)
        elif artifact_type == "binary":
            evidence = resolve_binary_evidence(artifact, root)
        else:
            evidence = {
                "evidence_class": "unsupported_type",
                "evidence_path": None,
                "files_expected": 0,
                "files_missing": 0,
                "missing_sample": [],
                "status": "UNVERIFIABLE",
                "note": f"no evidence resolver implemented for artifact type '{artifact_type}'",
            }

        location_classes = sorted({classify_location(loc) for loc in artifact["locations"]})

        dpkg_duplicate = artifact_type == "deb" and artifact["name"] in dpkg_duplicates

        finding = {
            "name": artifact["name"],
            "version": artifact["version"],
            "type": artifact_type,
            "claimed_locations": artifact["locations"],
            "claimed_location_classes": location_classes,
            "evidence_class": evidence["evidence_class"],
            "evidence_path": evidence["evidence_path"],
            "files_expected": evidence["files_expected"],
            "files_missing": evidence["files_missing"],
            "files_excluded_by_image": evidence.get("files_excluded_by_image", 0),
            "missing_sample": evidence["missing_sample"],
            # Retained so that anything downstream reading the old field
            # keeps working. It now means "payload evidence was resolved",
            # not "some claimed path exists".
            "backed_by_real_file": evidence["evidence_class"] in ("payload_files", "module_directory"),
            "status": evidence["status"],
            "note": evidence["note"],
        }

        if dpkg_duplicate:
            versions = sorted(v for v in dpkg_duplicates[artifact["name"]] if v)
            finding["duplicate_versions_reported"] = versions
            # This outranks any payload result. Both records resolve the
            # same file list, so payload evidence cannot separate them and
            # a clean or partial payload result here means nothing.
            finding["status"] = "DUPLICATE_METADATA_RECORD"
            finding["note"] = (
                "the dpkg status file holds more than one record for this package "
                f"and architecture, declaring versions {versions}. A genuine dpkg "
                "database holds exactly one, so at least one of these was injected. "
                "Payload evidence cannot say which, because dpkg resolves the file "
                "list by name and both records therefore claim the same files."
            )

        elif artifact_type == "npm" and evidence.get("installations_sharing_name", 1) > 1:
            # Not a detection. Recorded because three checks in this suite
            # match npm packages by name rather than by path, and this is
            # the population where that assumption breaks.
            finding["installations_sharing_name"] = evidence["installations_sharing_name"]

        findings.append(finding)

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("Ghost package detector: no artifacts to check.")
        return

    counts = defaultdict(int)
    for f in findings:
        counts[f["status"]] += 1

    flagged = [f for f in findings if f["status"] != "OK"]

    print(f"Ghost package detector: {len(findings)} artifact(s) checked.")
    for status in sorted(counts):
        print(f"  {status}: {counts[status]}")
    print()

    for f in flagged:
        print(f"{f['status']}: {f['name']} {f['version']} ({f['type']})")
        print(f"  Evidence class:   {f['evidence_class']}")
        if f["evidence_path"]:
            print(f"  Evidence path:    {f['evidence_path']}")
        if f["files_expected"]:
            print(f"  Files recorded:   {f['files_expected']}, missing {f['files_missing']}")
        if f["missing_sample"]:
            print(f"  Missing sample:   {f['missing_sample']}")
        if f.get("duplicate_versions_reported"):
            print(f"  Versions seen:    {f['duplicate_versions_reported']}")
        if f["note"]:
            print(f"  Note:             {f['note']}")
        print()

    if not flagged:
        print("No flagged entries. Every reported artifact resolved to package-owned payload files.")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 ghost_package_detector.py <exported_fs_root> <syft.json> [test_id]")
        sys.exit(1)

    fs_root, syft_json = sys.argv[1], sys.argv[2]
    test_id = sys.argv[3] if len(sys.argv) > 3 else "unnamed"

    out_dir = get_results_dir("NEW2", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root, syft_json)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")

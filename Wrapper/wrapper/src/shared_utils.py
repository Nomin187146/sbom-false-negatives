"""
shared_utils.py
================
Common helpers used by every check (L1, L2, L3, L4, and the proposed
extensions). Keeping these in one place means each check file only
contains the logic specific to that check.
"""

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

ELF_MAGIC = b"\x7fELF"



# Reference binary fetching (used by the fuzzy hash baseline comparison)

def normalize_upstream_version(version: str) -> str:
    """
    Strip a Debian-style packaging revision suffix from a version string,
    e.g. "3.0.17-1~deb12u2" -> "3.0.17". Runtime version-check commands
    (e.g. `openssl version`) report only the upstream version, they have
    no concept of the distro's own packaging revision, so comparing the
    full metadata string against runtime output produces a false
    mismatch on essentially every normally-packaged Debian binary.
    Cuts at the first '-', '+', or '~', whichever comes first, since all
    three are used as revision/epoch separators across common Debian
    versioning conventions.

    Shared by version_crosscheck.py (L4) and find_matching_apt_version
    below (New-5), since both need to bridge the same gap: a bare
    upstream version versus Debian's full packaged version string.
    """
    # Strip the epoch first. Debian writes "1:2.38.1-5+deb12u3", where the
    # leading "1:" is a packaging device with no counterpart in anything the
    # binary prints. Leaving it attached made bsdutils, diffutils and file
    # read as mismatches on clean images the moment the runtime check became
    # able to find their executables --- the epoch was always wrong here, it
    # was simply never reached before.
    if ":" in version:
        version = version.split(":", 1)[1]
    for sep in ("-", "+", "~"):
        idx = version.find(sep)
        if idx != -1:
            version = version[:idx]
    return version


def find_matching_apt_version(package_name: str, upstream_version: str,
                                base_image: str = "debian:bookworm-slim",
                                timeout: int = 60) -> str:
    """
    Debian's actual apt package version is rarely the bare upstream
    version alone (e.g. "3.0.17"), it almost always carries a packaging
    revision suffix (e.g. "3.0.17-1~deb12u2"). A binary fingerprint
    classifier only ever reports the bare upstream version, since that's
    what's embedded in the compiled code itself. Fetching by exact match
    against the bare version therefore fails even when a real,
    installable apt package genuinely exists, the same class of mismatch
    already found and fixed once in version_crosscheck.py.

    This queries `apt-cache madison` for every version apt actually has
    available, and returns the first one whose upstream portion (before
    the first -, +, or ~) matches the target exactly. Returns None if no
    matching version is found, meaning no equivalent apt package
    actually exists for this exact upstream version, a genuine
    "no apt equivalent" case, as opposed to a version-string mismatch.
    """
    container_name = f"wrapper-madison-{uuid.uuid4().hex[:12]}"
    query_script = f"apt-get update -qq && apt-cache madison {package_name}"

    try:
        result = subprocess.run(
            ["docker", "run", "--rm", "--name", container_name, base_image, "bash", "-c", query_script],
            capture_output=True, timeout=timeout,
        )
        if result.returncode != 0:
            return None

        output = result.stdout.decode("utf-8", errors="replace")
        # apt-cache madison output looks like:
        #   openssl | 3.0.17-1~deb12u2 | http://deb.debian.org/debian bookworm-security/main amd64 Packages
        available = []
        for line in output.splitlines():
            parts = [p.strip() for p in line.split("|")]
            if len(parts) >= 2 and parts[1]:
                available.append(parts[1])

        # Two kinds of caller, two kinds of version string. A fingerprint
        # detection reports the bare upstream version compiled into the
        # binary ("5.44"), while a metadata detection reports the full
        # Debian version ("1:5.44-3"). Matching only on the upstream portion
        # silently fails for every metadata detection whose package has a
        # revision suffix --- which is nearly all of them --- and reports it
        # as "no apt equivalent exists" rather than as a mismatch of
        # conventions. The exact form is therefore tried first.
        if upstream_version in available:
            return upstream_version

        for candidate_version in available:
            if normalize_upstream_version(candidate_version) == upstream_version:
                return candidate_version

        return None  # no apt version matches this upstream version at all

    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None
    finally:
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True)


def fetch_reference_package_file(package_name: str, version: str, file_path_in_package: str,
                                   base_image: str = "debian:bookworm-slim",
                                   timeout: int = 90) -> str:
    """
    Downloads a SPECIFIC version of a package via apt, inside a fresh,
    disposable container based on base_image, extracts it, and copies
    the requested file out to a local temp path. Returns that local
    path, or None if fetching failed for any reason (package not found,
    exact version unavailable, network issue, wrong architecture, etc.),
    rather than raising, since a failed fetch is an expected, common
    outcome this check needs to handle gracefully, not treat as fatal.

    This deliberately uses no pre-built reference database, unlike
    blint's blintdb approach. Every package/version this can fetch from
    the real repository is comparable, not just ones someone already
    built into a static database. The tradeoff, made explicit here
    rather than hidden: this shifts trust to the package repository
    being fetched from at scan time, and requires network access, both
    genuine limitations discussed in the accompanying proposal.
    """
    container_name = f"wrapper-fetch-{uuid.uuid4().hex[:12]}"
    local_out = tempfile.mktemp(prefix="wrapper_reference_")

    resolved_version = find_matching_apt_version(package_name, version, base_image=base_image)
    if resolved_version is None:
        return None  # genuinely no apt equivalent for this upstream version

    # Find EVERY file matching this filename, not just the first one.
    # A package can legitimately contain multiple files sharing the
    # binary's name for unrelated reasons, e.g. Debian's lintian override
    # convention places a plain-text file at
    # usr/share/lintian/overrides/<package-name>, which collides exactly
    # with a binary of the same name. find's traversal order is not
    # alphabetical and not guaranteed, so blindly taking the first match
    # is unreliable; each candidate is verified as a genuine ELF binary
    # below instead of trusted by name alone.
    filename = Path(file_path_in_package).name
    list_script = (
        f"apt-get update -qq && "
        f"apt-get download -y '{package_name}={resolved_version}' > /tmp/fetch.log 2>&1 && "
        f"mkdir -p /tmp/extracted && "
        f"dpkg-deb -x /*.deb /tmp/extracted && "
        f"find /tmp/extracted -type f -name '{filename}'"
    )

    try:
        list_result = subprocess.run(
            ["docker", "run", "--name", container_name, base_image, "bash", "-c", list_script],
            capture_output=True, timeout=timeout,
        )
        if list_result.returncode != 0:
            return None

        candidate_paths = list_result.stdout.decode("utf-8", errors="replace").strip().splitlines()
        if not candidate_paths:
            return None  # no file with this name exists anywhere in the package

        # Check each candidate in turn, keep the first one that is
        # actually an ELF binary (not, e.g., a lintian override text file
        # that happens to share the same name).
        for candidate in candidate_paths:
            probe_path = tempfile.mktemp(prefix="wrapper_candidate_")
            copy_result = subprocess.run(
                ["docker", "cp", f"{container_name}:{candidate}", probe_path],
                capture_output=True, timeout=15,
            )
            if copy_result.returncode != 0:
                continue

            with open(probe_path, "rb") as f:
                is_elf = f.read(4) == ELF_MAGIC

            if is_elf:
                os.replace(probe_path, local_out)
                return local_out
            else:
                os.remove(probe_path)  # named the same, but not the binary — keep looking

        return None  # every name-match was checked, none was a genuine ELF binary

    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None
    finally:
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True)


# Batched reference fetching

class AptSession:
    """
    One container for a whole image, instead of two per package.

    fetch_reference_package_file above starts a fresh container and runs
    `apt-get update` for every lookup, twice per package: once to resolve the
    version and once to download. On an eighty-package image that is a hundred
    and sixty container starts and a hundred and sixty downloads of the full
    Debian package index, each discarded immediately. Measured on the
    validation corpus it came to five to nine seconds per package, and an hour
    and forty minutes across ten images --- nearly all of it spent fetching
    the same index over and over.

    This keeps one container alive, updates the index once, and runs each
    lookup with `docker exec`. The selection logic is deliberately identical
    to the per-package version, down to checking every name match for the ELF
    magic rather than trusting the first: the point of the change is speed,
    and a result that differed would mean the two are not comparable.

    Falls back to the old path if the container cannot be started, so a
    machine where this does not work still produces answers, only slowly.

        with AptSession() as apt:
            path = apt.fetch("file", "1:5.44-3", "/usr/bin/file")
    """

    # A reference is a property of (package, version, path, distribution) and
    # of nothing else, so it can be kept between images and between runs.
    # Measured on the validation corpus, 610 of 781 fetches were for a
    # reference already fetched --- 78% of the work, because ten images share
    # one base. In continuous integration, where the same base is scanned
    # daily, the proportion is higher still.
    # This is a cache, not a catalogue. Coverage is unchanged: anything the
    # archive carries can still be checked, and nothing has to be ingested in
    # advance. A prebuilt fingerprint database would answer only for packages
    # somebody chose to include, which is the brittleness the method exists to
    # avoid.
    CACHE_DIR = Path(__file__).resolve().parent.parent / "results" / ".reference_cache"

    def __init__(self, base_image: str = "debian:bookworm-slim", timeout: int = 300,
                 use_cache: bool = True):
        self.base_image = base_image
        self.timeout = timeout
        self.container = None
        self.use_cache = use_cache
        self._versions = {}          # name -> available version strings
        self._extracted = {}         # (name, version) -> unpacked dir, or False
        self.stats = {"cache_hit": 0, "fetched": 0, "failed": 0}

    def _cache_path(self, package_name, version, file_path_in_package):
        key = f"{self.base_image}|{package_name}|{version}|{file_path_in_package}"
        return self.CACHE_DIR / (hashlib.sha256(key.encode()).hexdigest() + ".bin")

    def __enter__(self):
        name = f"wrapper-apt-{uuid.uuid4().hex[:12]}"
        started = subprocess.run(
            ["docker", "run", "-d", "--name", name, self.base_image,
             "sleep", "infinity"],
            capture_output=True, timeout=120)
        if started.returncode != 0:
            return self                                  # falls back per call
        self.container = name
        up = self._exec("apt-get update -qq", timeout=180)
        if up is None:
            self.close()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        if self.container:
            subprocess.run(["docker", "rm", "-f", self.container],
                           capture_output=True)
            self.container = None

    def _exec(self, script, timeout=None):
        """stdout of a shell command in the session container, or None."""
        if not self.container:
            return None
        try:
            r = subprocess.run(
                ["docker", "exec", self.container, "bash", "-c", script],
                capture_output=True, timeout=timeout or self.timeout)
        except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", errors="replace")

    def resolve(self, package_name: str, version: str):
        """The apt version to fetch, matching find_matching_apt_version."""
        if package_name not in self._versions:
            out = self._exec(f"apt-cache madison {package_name}") or ""
            avail = []
            for line in out.splitlines():
                parts = [p.strip() for p in line.split("|")]
                if len(parts) >= 2 and parts[1]:
                    avail.append(parts[1])
            self._versions[package_name] = avail
        avail = self._versions[package_name]
        if version in avail:
            return version
        for candidate in avail:
            if normalize_upstream_version(candidate) == version:
                return candidate
        return None

    def fetch(self, package_name: str, version: str, file_path_in_package: str):
        """
        A local path to the reference file, or None. The caller deletes the
        path it is given; the cached copy is kept.
        """
        cached = self._cache_path(package_name, version, file_path_in_package)
        if self.use_cache and cached.is_file():
            out_path = tempfile.mktemp(prefix="wrapper_reference_")
            shutil.copyfile(cached, out_path)
            self.stats["cache_hit"] += 1
            return out_path

        if not self.container:
            got = fetch_reference_package_file(
                package_name, version, file_path_in_package, self.base_image)
            if got and self.use_cache:
                self._store(cached, got)
            return got

        resolved = self.resolve(package_name, version)
        if resolved is None:
            return None

        # One download serves every file in the package. Content verification
        # now compares every executable a package owns rather than one, so
        # downloading and unpacking per file would multiply the cost by the
        # number of binaries --- coreutils alone would fetch the same archive
        # a hundred times. The extracted tree is kept for the life of the
        # session and reused.
        filename = Path(file_path_in_package).name
        pkg_key = (package_name, resolved)
        work = self._extracted.get(pkg_key)
        if work is None:
            work = f"/tmp/{uuid.uuid4().hex[:12]}"
            ok = self._exec(
                f"mkdir -p {work}/ex && cd {work} && "
                f"apt-get download -y '{package_name}={resolved}' >/dev/null 2>&1 && "
                f"dpkg-deb -x {work}/*.deb {work}/ex && echo ok")
            if not ok:
                self._extracted[pkg_key] = False      # remember the failure
                return None
            self._extracted[pkg_key] = work
        elif work is False:
            return None

        # Locate the reference by its full path inside the package, not by its
        # basename. perl-base ships auto/Hash/Util/Util.so and
        # auto/List/Util/Util.so; a basename search returns whichever find
        # reaches first, so one of them was compared against the other and
        # reported as a mismatch on an image where nothing had been touched.
        # The basename search is kept as a fallback for the cases it was
        # written for, where the recorded path and the archive's disagree.
        # dpkg records /bin/cat while the archive contains ./usr/bin/cat, so
        # both sides of the usr-merge are tried before falling back.
        rel = file_path_in_package.lstrip("/")
        aliases = [rel]
        if rel.startswith("usr/"):
            aliases.append(rel[4:])
        else:
            aliases.append("usr/" + rel)
        probe = " ".join(f"'{work}/ex/{a}'" for a in aliases)
        # The trailing `true` is load-bearing. A for-loop exits with the status
        # of its last command, so when the first alias exists and the second
        # does not --- the ordinary case, since only one spelling of a path is
        # real --- the loop exited non-zero, _exec read that as failure, and
        # the search fell back to matching by file name. The full-path lookup
        # this was written for therefore never ran once, and perl-base's
        # auto/Hash/Util/Util.so went on being compared against
        # auto/List/Util/Util.so on every image of an entire validation round.
        out = self._exec(
            f"for p in {probe}; do [ -f \"$p\" ] && echo \"$p\"; done; true")
        if not out or not out.strip():
            out = self._exec(f"find {work}/ex -type f -name '{filename}'")
        try:
            if not out or not out.strip():
                return None
            for candidate in out.strip().splitlines():
                probe = tempfile.mktemp(prefix="wrapper_candidate_")
                cp = subprocess.run(
                    ["docker", "cp", f"{self.container}:{candidate}", probe],
                    capture_output=True, timeout=30)
                if cp.returncode != 0:
                    continue
                with open(probe, "rb") as fh:
                    is_elf = fh.read(4) == ELF_MAGIC
                if is_elf:
                    out_path = tempfile.mktemp(prefix="wrapper_reference_")
                    os.replace(probe, out_path)
                    if self.use_cache:
                        self._store(cached, out_path)
                    self.stats["fetched"] += 1
                    return out_path
                os.remove(probe)
            self.stats["failed"] += 1
            return None
        finally:
            pass          # the extracted tree is reused; removed at close()

    @staticmethod
    def _store(cached: Path, source: str):
        """Write to the cache via a temporary name, so a crash mid-copy
        cannot leave a truncated file that later runs would trust."""
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            tmp = cached.with_suffix(".part")
            shutil.copyfile(source, tmp)
            os.replace(tmp, cached)
        except OSError:
            pass                                    # a cache miss is not fatal


# ELF header structural parsing (used by Level 2)

def read_elf_shoff(filepath: str):
    """
    Parse the ELF header and return the value of e_shoff, the file offset
    to the section header table. A value of 0 means no section header
    table is present, a reliable structural indicator that a compression
    or packing tool (e.g. UPX) was applied, since packers collapse this
    structure as part of compression.

    Handles both 32-bit and 64-bit ELF, and both endiannesses, by reading
    the relevant identification bytes (EI_CLASS, EI_DATA) from e_ident
    before deciding how to unpack the rest of the header.

    Returns None if the file isn't a valid ELF, or is too short/corrupt
    to parse (rather than raising, so callers can treat "unparseable" as
    its own case distinct from "e_shoff == 0").
    """
    try:
        with open(filepath, "rb") as f:
            header = f.read(64)  # 64 bytes covers the largest (64-bit) header

        if len(header) < 20 or header[:4] != ELF_MAGIC:
            return None

        ei_class = header[4]  # 1 = ELFCLASS32, 2 = ELFCLASS64
        ei_data = header[5]   # 1 = little endian, 2 = big endian
        endian = "<" if ei_data == 1 else ">"

        if ei_class == 2:  # 64-bit: e_shoff is an 8-byte value at offset 40
            if len(header) < 48:
                return None
            return struct.unpack_from(endian + "Q", header, 40)[0]
        elif ei_class == 1:  # 32-bit: e_shoff is a 4-byte value at offset 32
            if len(header) < 36:
                return None
            return struct.unpack_from(endian + "I", header, 32)[0]
        else:
            return None  # unrecognized EI_CLASS

    except (IOError, OSError, struct.error):
        return None


# Console output capture — mirrors the scan-output.log convention already
# used by the RQ1–RQ4 scan pipeline.

class _Tee:
    """Writes to two streams at once (e.g. the real console + a log file)."""
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for s in self.streams:
            s.write(data)
            s.flush()

    def flush(self):
        for s in self.streams:
            s.flush()


@contextmanager
def capture_console_output(log_path: str):
    """
    Use as a context manager around any block of code that prints to the
    console. Everything printed still appears on screen as normal, and is
    also written to log_path, the same way your original scan-output.log
    files were produced.

    Example:
        with capture_console_output("results/L1_SSL-CO-UPX-DLS/console.log"):
            print_report(findings)
    """
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    with open(log_path, "w") as f:
        original_stdout = sys.stdout
        sys.stdout = _Tee(original_stdout, f)
        try:
            yield
        finally:
            sys.stdout = original_stdout


# Results directory helper — keeps every check's output in one consistent
# place: ./results/<CHECK_NAME>_<TEST_ID>/

def get_results_dir(check_name: str, test_id: str, base_dir: str = "results") -> str:
    """
    Returns (and creates) a results directory following the same naming
    convention as the original RQ1–RQ4 scan scripts, e.g.
    results/L1_SSL-CO-UPX-DLS/
    """
    path = os.path.join(base_dir, f"{check_name}_{test_id}")
    os.makedirs(path, exist_ok=True)
    return path


def save_findings_json(findings: list, output_path: str) -> None:
    """Writes findings to disk as JSON, for the orchestrator to merge later."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(findings, f, indent=2)


# Image export

def export_image_filesystem(image_name: str, dest_dir: str = None) -> str:
    """
    Runs `docker export` against a *container* created from image_name and
    extracts its filesystem into dest_dir. Returns the path to the
    extracted root.

    Note: docker export needs a container, not an image directly, so this
    creates one (without starting it), exports it, then removes it.
    """
    if dest_dir is None:
        dest_dir = tempfile.mkdtemp(prefix="wrapper_export_")

    container_name = f"wrapper-export-{os.getpid()}"

    # Create (but don't start) a container from the image
    subprocess.run(
        ["docker", "create", "--name", container_name, image_name],
        check=True, capture_output=True,
    )

    try:
        # Stream the export directly into tar for extraction
        export_proc = subprocess.run(
            ["docker", "export", container_name],
            check=True, capture_output=True,
        )
        tar_proc = subprocess.run(
            ["tar", "-xf", "-", "-C", dest_dir],
            input=export_proc.stdout, check=True,
        )
    finally:
        subprocess.run(["docker", "rm", container_name], capture_output=True)

    return dest_dir


# ELF discovery

def is_elf_file(filepath: str) -> bool:
    """Check the first 4 bytes for the ELF magic number."""
    try:
        with open(filepath, "rb") as f:
            return f.read(4) == ELF_MAGIC
    except (IOError, OSError):
        return False


def find_all_elf_binaries(root_dir: str) -> list[str]:
    """
    Walk root_dir and return a list of paths (relative to root_dir, with
    a leading '/', matching how Syft reports locations) for every ELF file
    found. Symlinks are skipped to avoid double-counting or loops.
    """
    elf_paths = []
    for dirpath, _dirnames, filenames in os.walk(root_dir, followlinks=False):
        for fname in filenames:
            full_path = os.path.join(dirpath, fname)
            if os.path.islink(full_path):
                continue
            if is_elf_file(full_path):
                rel_path = "/" + os.path.relpath(full_path, root_dir)
                elf_paths.append(rel_path)
    return elf_paths


# Scanner output loading

def path_aliases(path: str) -> set[str]:
    """
    Debian's usr-merge makes /bin, /sbin, and /lib symlinks to their
    /usr/... equivalents. A file that physically lives at /usr/bin/cat
    may be recorded by dpkg under the traditional /bin/cat path instead
    (or vice versa). Comparing raw path strings alone misses this, so
    this returns every plausible alias of a given path, to be checked
    together as a group rather than as a single exact string.
    """
    aliases = {path}
    merged_prefixes = [
        ("/usr/bin/", "/bin/"),
        ("/usr/sbin/", "/sbin/"),
        ("/usr/lib/", "/lib/"),
        ("/usr/lib64/", "/lib64/"),
    ]
    for usr_prefix, legacy_prefix in merged_prefixes:
        if path.startswith(usr_prefix):
            aliases.add(legacy_prefix + path[len(usr_prefix):])
        elif path.startswith(legacy_prefix):
            aliases.add(usr_prefix + path[len(legacy_prefix):])
    return aliases


def load_syft_accounted_paths(syft_json_path: str) -> set[str]:
    """
    Parse a Syft JSON report and return the set of file paths Syft has
    already attributed to *some* artifact (package), regardless of type
    (deb, npm, binary, etc.). These paths are considered "accounted for"
    and should be excluded from unclassified reporting.

    Note: Syft's `locations` field is often narrower than the full set of
    files a package actually owns (it typically lists only the
    detection-relevant location, e.g. where a metadata file was found).
    For a complete picture, combine this with load_dpkg_owned_paths().
    """
    with open(syft_json_path, "r") as f:
        data = json.load(f)

    accounted = set()
    for artifact in data.get("artifacts", []):
        for loc in artifact.get("locations", []):
            path = loc.get("path")
            if path:
                accounted.add(path)
    return accounted


def load_dpkg_owned_paths(exported_fs_root: str) -> set[str]:
    """
    Parse every /var/lib/dpkg/info/*.list file in the exported filesystem
    and return the complete set of file paths owned by *any* installed
    dpkg package.

    LIMITATION: this only works for Debian/Ubuntu-family images. Alpine
    (apk, tracked in /lib/apk/db/installed) and RHEL/Fedora-family images
    (rpm, a binary database rather than plain-text .list files) use
    entirely different package-tracking formats this function does not
    parse. For non-Debian base images, this returns an empty set, the
    same as it would for a distroless image with no package manager at
    all, since there is genuinely nothing here to read in either case.
    """
    owned = set()
    dpkg_info_dir = Path(exported_fs_root) / "var" / "lib" / "dpkg" / "info"

    if not dpkg_info_dir.is_dir():
        return owned  # no dpkg database at all (e.g. distroless) — nothing to add

    for list_file in dpkg_info_dir.glob("*.list"):
        try:
            with open(list_file, "r", errors="ignore") as f:
                for line in f:
                    path = line.strip()
                    if path:
                        owned.add(path)
        except (IOError, OSError):
            continue

    return owned


# Byte-level helpers (shared by L1 and L2)

def load_syft_binary_detections(syft_json_path: str) -> list[dict]:
    """
    Parse a Syft JSON report and return every artifact detected via
    binary fingerprinting (type == "binary"), with name, version, and
    file path. This is the population Level 3 checks — packages Syft DID
    classify, unlike Level 1/2's unclassified population.
    """
    with open(syft_json_path, "r") as f:
        data = json.load(f)

    detections = []
    for artifact in data.get("artifacts", []):
        if artifact.get("type") != "binary":
            continue
        for loc in artifact.get("locations", []):
            path = loc.get("path")
            if path:
                detections.append({
                    "name": artifact.get("name"),
                    "version": artifact.get("version"),
                    "path": path,
                })
    return detections


def load_syft_metadata_detections(syft_json_path: str) -> list[dict]:
    """
    Parse a Syft JSON report and return every artifact detected via
    package metadata (type in deb/npm/python/etc — anything NOT "binary").
    This is the population Level 4 checks — packages whose claimed
    version comes from a metadata record, which can be spoofed.
    """
    with open(syft_json_path, "r") as f:
        data = json.load(f)

    detections = []
    for artifact in data.get("artifacts", []):
        if artifact.get("type") == "binary":
            continue
        detections.append({
            "name": artifact.get("name"),
            "version": artifact.get("version"),
            "type": artifact.get("type"),
        })
    return detections


def run_container_command(image_name: str, command: list[str], timeout: int = 15) -> dict:
    """
    Runs `docker run --rm <image> <command...>` and returns a dict with
    both the combined stdout+stderr output AND the process's exit code:
        {"output": str, "returncode": int}

    Returns None if the container fails to run or times out entirely
    (e.g. the image doesn't exist, Docker itself is unreachable), rather
    than raising, so callers can distinguish "the container ran but the
    command failed" (returncode != 0) from "we could not run anything at
    all" (None).

    This distinction matters specifically for version-checking logic:
    a failed command (wrong flag, missing binary) can still print a
    usage message or error text to stdout/stderr, and that text can
    accidentally contain something that LOOKS like a version number.
    Without checking returncode, a caller might mistake that leftover
    text for a genuine version string. Checking returncode first lets
    callers discard output from commands that never actually succeeded.

    Output is captured as raw bytes and decoded manually with
    errors="replace" rather than subprocess's text=True mode, since
    some commands or misfiring containers can return non-UTF-8 output,
    and a single bad byte should not crash the whole check.
    """
    try:
        result = subprocess.run(
            ["docker", "run", "--rm", image_name] + command,
            capture_output=True, timeout=timeout,
        )
        stdout = (result.stdout or b"").decode("utf-8", errors="replace")
        stderr = (result.stderr or b"").decode("utf-8", errors="replace")
        return {"output": stdout + stderr, "returncode": result.returncode}
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None


def find_npm_package_dirs(exported_fs_root: str) -> list[str]:
    """
    Find every node_modules/<package>/package.json in the exported
    filesystem, ignoring nested node_modules inside dependencies (only
    the outermost node_modules tree is walked, to avoid duplicate entries
    for the same package pulled in transitively at multiple depths).
    """
    results = []
    for dirpath, dirnames, filenames in os.walk(exported_fs_root):
        if os.path.basename(dirpath) != "node_modules":
            continue
        for pkg_name in os.listdir(dirpath):
            pkg_dir = os.path.join(dirpath, pkg_name)
            pkg_json = os.path.join(pkg_dir, "package.json")
            if os.path.isfile(pkg_json):
                results.append(pkg_dir)
    return results


def read_json_safe(filepath: str):
    """Load a JSON file, returning None instead of raising if it's missing or malformed."""
    try:
        with open(filepath, "r") as f:
            return json.load(f)
    except (IOError, OSError, json.JSONDecodeError):
        return None


def extract_version_from_resolved_url(resolved_url: str):
    """
    npm lockfile 'resolved' fields look like:
      https://registry.npmjs.org/express/-/express-4.17.3.tgz
    This extracts the version embedded in the filename portion
    (4.17.3), which is what Case 2's version-spoofing case showed
    can silently disagree with the 'version' field if only the
    latter is edited.
    """
    if not resolved_url:
        return None
    match = re.search(r"-([0-9]+\.[0-9]+\.[0-9]+[^/]*)\.tgz", resolved_url)
    return match.group(1) if match else None


def build_image_from_dockerfile(dockerfile_path: str, image_tag: str,
                                  build_context: str = None, no_cache: bool = False,
                                  timeout: int = 600) -> bool:
    """
    Builds a Docker image from a Dockerfile at dockerfile_path, tagged as
    image_tag. If build_context is not given, the Dockerfile's own
    directory is used, the normal default for a self-contained
    Dockerfile with no external COPY/ADD sources. Returns True on
    success, False otherwise, rather than raising, so a single failed
    build in a batch run doesn't stop the rest of the suite.
    """
    if build_context is None:
        build_context = str(Path(dockerfile_path).resolve().parent)

    cmd = ["docker", "build", "-t", image_tag, "-f", dockerfile_path]
    if no_cache:
        cmd.append("--no-cache")
    cmd.append(build_context)

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return result.returncode == 0
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return False


def run_syft(image_name: str, output_path: str = None, timeout: int = 120) -> str:
    """
    Runs `syft <image_name> -o json` and saves the output to output_path
    (a temp file if not given). Returns the output path on success, or
    None if syft is not installed, the image can't be scanned, or the
    scan times out.
    """
    if output_path is None:
        output_path = tempfile.mktemp(prefix="wrapper_syft_", suffix=".json")

    try:
        result = subprocess.run(
            ["syft", image_name, "-o", "json"],
            capture_output=True, timeout=timeout,
        )
        if result.returncode != 0:
            return None
        with open(output_path, "wb") as f:
            f.write(result.stdout)
        return output_path
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None


def sha256_of_file(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()



def contains_upx_signature(filepath: str, scan_bytes: int = 4096) -> bool:
    """
    Cheap heuristic: search the first `scan_bytes` of the file for UPX's
    copyright string. Real packers embed this near the start of the
    decompression stub.
    """
    marker = b"UPX!"
    try:
        with open(filepath, "rb") as f:
            head = f.read(scan_bytes)
        return marker in head
    except (IOError, OSError):
        return False


def has_build_id_marker(filepath: str) -> bool:
    """
    Cheap heuristic: search for the ELF note section name that carries the
    Build ID (`.note.gnu.build-id`). This is a substring scan, not full
    ELF section-header parsing, deliberately kept lightweight to match
    Level 1's role (report + flag) rather than Level 2's structural check.
    """
    marker = b".note.gnu.build-id"
    try:
        with open(filepath, "rb") as f:
            content = f.read()
        return marker in content
    except (IOError, OSError):
        return False
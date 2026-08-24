"""
version_crosscheck.py  (Level 4)
==================================
Gap type: Validation
Catches: RQ4 Case 2 (metadata version spoofing) — both Syft and Trivy
trust a metadata-reported version unconditionally, with no check against
what actually executes.

Population: packages detected via METADATA (deb, npm, python, etc — not
"binary" type). This is a different population from L1/L2/L3, all of
which examine binaries; this examines package *claims*.

Logic:
    For each metadata-detected package with a known version-check command
    (see VERSION_CHECK_COMMANDS below), run that command inside the live
    container and parse the resulting output for a version string.
    Compare it against the metadata-claimed version:
        - match      -> versions consistent, no flag
        - mismatch   -> VERSION_MISMATCH, both versions reported
        - no command mapped for this package, or execution failed
                     -> UNVERIFIABLE

THE CENTRAL REQUIREMENT is that the runtime source be INDEPENDENT of the
metadata being verified. A command that reads the same file the cataloger
read produces a guaranteed match and verifies nothing. This is not
hypothetical: the original npm strategy did exactly that, and reported a
deliberately spoofed package.json as clean. See build_check_for_package.

SCOPE LIMITATION, stated explicitly rather than left implicit: this
requires knowing, per package, how to ask it for its own version, there
is no generic way to do this across arbitrary software. The prototype
only covers the packages tested in this thesis (VERSION_CHECK_COMMANDS
below). Extending coverage to an arbitrary image requires adding an entry
per new package, this does not generalize automatically.

This check requires a live, runnable image (docker run), unlike L1/L2/L3
which only need a static filesystem export. It is the one check in this
proposal that cannot be evaluated from a `docker export` alone.
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    load_syft_metadata_detections,
    run_container_command,
    normalize_upstream_version,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)

# Generic version string pattern, reused across all ecosystem strategies.
# Two or more components, not exactly three. Requiring three excluded every
# package whose upstream version has two, and `pstree (PSmisc) 23.6` is one:
# the command ran, printed its version, and the check reported that no version
# string was present. Trailing components are optional so 1.2.3.4 still
# matches in full rather than being truncated.
GENERIC_VERSION_PATTERN = r"([0-9]+\.[0-9]+(?:\.[0-9]+)*)"


def versions_agree(runtime: str, claimed: str) -> bool:
    """
    Whether two version strings describe the same version, allowing for the
    two of them to carry different numbers of components.

    String equality is too strict, and produced both false positives found on
    the held-out clean images. The pattern above captures exactly three
    numeric components, so a package whose upstream version has two can never
    match it, and neither can one that has four:

        mawk    claimed 1.3.4.20250131   runtime 1.3.4
        mount   claimed 2.41             runtime 2.41.0

    Neither is a disagreement. In both, one component list is a prefix of the
    other, which is what this tests.

    The cost is a genuine loss of sensitivity: a package claiming 2.41 whose
    binary reports 2.41.9 now reads as a match. That is the right direction to
    err for a check whose output is read as an accusation, but it means this
    check cannot detect a spoof that only appends components.
    """
    if runtime == claimed:
        return True
    a = [p for p in re.split(r"[._]", runtime) if p]
    b = [p for p in re.split(r"[._]", claimed) if p]
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return shorter == longer[:len(shorter)]

# No universal version flag exists across System/C CLI tools (openssl uses
# "version", redis uses "--version", other tools use "-v" or "-V"). These
# are tried in order; the first one that produces a version-shaped match
# is used. This is best-effort, not guaranteed, unlike the npm strategy.
COMMON_VERSION_FLAGS = ["--version", "version", "-v", "-V"]

# Node's core modules, which shadow any node_modules package of the same
# name. Taken from require('module').builtinModules on Node 20, minus the
# node:-prefixed aliases, which cannot collide with a package name.
NODE_BUILTIN_MODULES = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console",
    "constants", "crypto", "dgram", "diagnostics_channel", "dns", "domain",
    "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring",
    "readline", "repl", "stream", "string_decoder", "sys", "timers", "tls",
    "trace_events", "tty", "url", "util", "v8", "vm", "wasi", "worker_threads",
    "zlib",
}

# Exit codes the probe scripts below use to distinguish WHY no version was
# obtained. Without these, every failure collapses into one UNVERIFIABLE
# bucket that mixes "this package cannot be asked" with "the attempt broke",
# which are different problems with different remedies.
PROBE_EXIT_REASONS = {
    3: "IMPORT_OR_REQUIRE_FAILED",
    4: "NO_EXECUTABLE_IN_IMAGE",
    5: "NO_VERSION_PROPERTY",
    6: "ALL_VERSION_FLAGS_FAILED",
}


def build_check_for_package(name: str, ecosystem_type: str):
    """
    Returns a generic version-check strategy for ANY package, based on
    its ecosystem type (from Syft's own "type" field) rather than a
    hardcoded per-package dictionary entry.

    Strategies are ranked by INDEPENDENCE from the metadata under test,
    not by whether the underlying field is mandatory. A mandatory field
    is useless here if it is the same field the cataloger read.

      - deb/binary: strongest. The version is compiled into the
                executable, so it cannot be changed by editing a
                metadata file. Coverage is the weakness, since no
                standard version flag exists across System/C tools and
                several candidates have to be tried in sequence.
      - python: independent. __version__ lives in the module's code
                rather than in the .dist-info metadata Syft reads. It is
                a convention (PEP 396) and not enforced, so packages
                that omit it report UNVERIFIABLE rather than a false
                result.
      - npm:    independent only where a package exposes its version as
                an exported property. package.json is NOT usable, since
                that is the file Syft's cataloger reads, and comparing
                it against itself always matches. See the npm branch
                below for the empirical case that established this.

    Returns None if no generic strategy applies to this ecosystem type,
    the caller should report UNVERIFIABLE in that case.
    """
    if ecosystem_type == "npm":
        # Node resolves core modules before anything in node_modules, so
        # require('process') returns Node's own built-in module and
        # reports Node's version, not the package's. The npm registry
        # carries shim packages for many core module names (process,
        # path, util, events, stream, buffer, url, assert, crypto, os),
        # and every one of them would produce this false positive. This
        # was observed directly: the npm package process 0.11.10 was
        # reported at runtime version 20.11.0, which is the Node release.
        if name in NODE_BUILTIN_MODULES:
            return {
                "skip_reason": "NAME_SHADOWED_BY_RUNTIME_BUILTIN",
                "confidence": "best_effort",
            }

        # The obvious command here is
        #   require('<name>/package.json').version
        # and it was what this check originally used. Empirical testing
        # showed it is worthless. Syft's npm cataloger reads the version
        # out of package.json, so that command compares package.json
        # against itself and reports MATCH by construction. It cannot
        # detect an edited manifest, which is exactly RQ4 Case 2's
        # manipulation. The lodash scenario in the comprehensive image,
        # with package.json edited to 4.17.99 against a lockfile still
        # recording 4.17.21, was reported as a clean match by this check
        # while metadata self-consistency caught it.
        # The replacement asks the module for a version carried in its
        # own code, which is the npm analogue of Python's __version__ and
        # is not the file the cataloger read. Several conventional
        # property names are tried. Packages exposing none of them are
        # reported UNVERIFIABLE rather than falsely confirmed, so a
        # question this check cannot answer is visible as such.
        probe = (
            "let m;"
            f"try {{ m = require('{name}'); }} catch (e) {{ process.exit(3); }}"
            "const v = m && (m.VERSION || m.version || "
            "(m.default && (m.default.VERSION || m.default.version)));"
            "if (typeof v === 'string') { console.log(v); } else { process.exit(5); }"
        )
        return {
            "commands": [["node", "-e", probe]],
            "pattern": GENERIC_VERSION_PATTERN,
            # Independent of the manifest, but only a convention, and a
            # minority of packages follow it. Same standing as Python's
            # __version__, so the same label.
            "confidence": "best_effort",
        }

    if ecosystem_type == "python":
        # The distribution name and the importable module name are not
        # the same thing (PyYAML imports as yaml, python-dateutil as
        # dateutil). Both the literal name and its underscore form are
        # tried, since a hyphenated name is not even valid syntax in an
        # import statement and would otherwise always fail.
        module_candidates = {name, name.replace("-", "_").replace(".", "_")}
        probe = (
            "import importlib, sys\n"
            f"names = {sorted(module_candidates)!r}\n"
            "mod = None\n"
            "for n in names:\n"
            "    try:\n"
            "        mod = importlib.import_module(n)\n"
            "        break\n"
            "    except Exception:\n"
            "        continue\n"
            "if mod is None:\n"
            "    sys.exit(3)\n"
            "v = getattr(mod, '__version__', None)\n"
            "if isinstance(v, str):\n"
            "    print(v)\n"
            "else:\n"
            "    sys.exit(5)\n"
        )
        return {
            "commands": [["python3", "-c", probe]],
            "pattern": GENERIC_VERSION_PATTERN,
            "confidence": "best_effort",  # relies on an unenforced convention
        }

    if ecosystem_type in ("deb", "binary"):
        # Try all four candidate flags inside ONE container, via a shell
        # loop, rather than spawning a separate container per flag. Each
        # docker run carries real startup overhead (roughly 1-3 seconds),
        # so four separate invocations per package made this check
        # noticeably slow on images with many deb packages needing the
        # fallback path. The shell script echoes the first flag's output
        # that exits successfully and exits 0 itself; if none succeed, it
        # exits 1, so the existing returncode check in run() still
        # correctly falls through to UNVERIFIABLE with no change needed
        # there. This assumes /bin/sh is present in the target image,
        # true for every Debian-based case in this thesis.
        # A great many deb packages ship no executable at all. Every lib*
        # package is a shared object with nothing to run, so no version
        # flag could ever succeed. Testing for the executable first
        # separates "this package cannot be asked" from "asking it did
        # not work", which are different findings.
        # A package's executable is often not named after the package. psmisc
        # ships pstree and killall, coreutils ships a hundred programs, and
        # asking for `psmisc --version` fails at `command -v` before any flag
        # is tried --- which is how a deliberately spoofed psmisc version went
        # unnoticed on the validation corpus. dpkg already knows which files
        # the package installed, so the executables are looked up rather than
        # guessed, with the package name kept as a fallback for images where
        # dpkg is unavailable or the package came from elsewhere.
        flag_list = " ".join(f'"{flag}"' for flag in COMMON_VERSION_FLAGS)
        shell_script = (
            f'bins=$(dpkg -L "{name}" 2>/dev/null '
            f'| grep -E "^/(usr/)?s?bin/" | head -5); '
            f'[ -z "$bins" ] && bins=$(command -v "{name}" 2>/dev/null); '
            f'[ -z "$bins" ] && exit 4; '
            f"for b in $bins; do "
            f'[ -x "$b" ] || continue; '
            f"for flag in {flag_list}; do "
            f'out=$("$b" "$flag" 2>&1); '
            f'if [ $? -eq 0 ]; then echo "WRAPPER_BIN=$b"; echo "$out"; exit 0; fi; '
            f"done; done; exit 6"
        )
        return {
            "commands": [["sh", "-c", shell_script]],
            "pattern": GENERIC_VERSION_PATTERN,
            "confidence": "best_effort",  # no standard flag across tools
        }

    return None  # no generic strategy for this ecosystem type


# The original hardcoded dictionary is kept as an OVERRIDE table: any
# package listed here uses its verified, exact command instead of the
# generic guess, since a confirmed command is strictly more reliable
# than a best-effort one. This preserves full accuracy for the packages
# this thesis actually tested, while extending coverage to any other
# package via the generic strategy above.
VERSION_CHECK_OVERRIDES = {
    "openssl": {"command": ["openssl", "version"], "pattern": r"OpenSSL\s+([0-9]+\.[0-9]+\.[0-9]+)"},
    "redis": {"command": ["redis-server", "--version"], "pattern": r"v=([0-9]+\.[0-9]+\.[0-9]+)"},
}


def run(image_name: str, syft_json_path: str) -> list[dict]:
    """
    Returns one finding per metadata-detected package. Uses a verified
    override command if one exists for this exact package (highest
    reliability), otherwise falls back to a generic, ecosystem-based
    strategy that generalizes to packages not specifically tested in
    this thesis, at a stated, lower confidence level.
    """
    metadata_detections = load_syft_metadata_detections(syft_json_path)

    findings = []
    for detection in metadata_detections:
        name = detection["name"]
        ecosystem_type = detection.get("type")

        claimed_version = detection["version"]
        runtime_version = None
        status = "UNVERIFIABLE"
        reason = None

        if name in VERSION_CHECK_OVERRIDES:
            check = VERSION_CHECK_OVERRIDES[name]
            candidate_commands = [check["command"]]
            pattern = check["pattern"]
            confidence = "verified"
        else:
            generic = build_check_for_package(name, ecosystem_type)
            if generic is None:
                # Previously this did `continue`, dropping the package
                # from the report entirely. A package the check has no
                # strategy for is an open question, not an absence, so
                # it is now recorded as one.
                findings.append({
                    "name": name,
                    "metadata_version": claimed_version,
                    "runtime_version": None,
                    "status": "UNVERIFIABLE",
                    "reason": "NO_STRATEGY_FOR_ECOSYSTEM",
                    "confidence": "none",
                })
                continue
            if "skip_reason" in generic:
                # A strategy exists but is known to give a wrong answer
                # for this package, so it is deliberately not attempted.
                findings.append({
                    "name": name,
                    "metadata_version": claimed_version,
                    "runtime_version": None,
                    "status": "UNVERIFIABLE",
                    "reason": generic["skip_reason"],
                    "confidence": generic["confidence"],
                })
                continue
            candidate_commands = generic["commands"]
            pattern = generic["pattern"]
            confidence = generic["confidence"]

        for command in candidate_commands:
            result = run_container_command(image_name, command)
            if result is None:
                reason = "CONTAINER_EXECUTION_FAILED"
                continue  # container/docker itself failed to run at all

            if result["returncode"] != 0:
                # The command ran but exited with an error (e.g. an
                # invalid flag). Its output may still contain leftover
                # text that happens to look like a version number, a
                # usage message, an error banner, so it is discarded
                # rather than risking a false match against it. The exit
                # code itself is informative, since the probe scripts
                # above use distinct codes per failure mode.
                reason = PROBE_EXIT_REASONS.get(result["returncode"], "COMMAND_FAILED")
                continue

            # When the executable is not named after the package, the answer
            # is only usable if the program identifies itself. `pam-auth-update
            # --version` prints perl's version, because it is a perl script,
            # and libpam-runtime was reported as 5.40.1 on a clean image.
            # Requiring the output to mention either the executable or the
            # package rejects that while accepting `pstree (PSmisc) 23.6`.
            output = result["output"]
            probed = ""
            for line in output.splitlines():
                if line.startswith("WRAPPER_BIN="):
                    probed = line.split("=", 1)[1].strip()
                    output = output.replace(line, "", 1)
                    break
            probed_name = os.path.basename(probed) if probed else ""
            if probed_name and probed_name.lower() != name.lower():
                haystack = output.lower()
                if probed_name.lower() not in haystack and name.lower() not in haystack:
                    reason = "EXECUTABLE_DID_NOT_IDENTIFY_ITSELF"
                    continue

            match = re.search(pattern, output)
            if match is None:
                reason = "NO_VERSION_STRING_IN_OUTPUT"
                continue

            runtime_version = match.group(1)
            normalized_claimed = normalize_upstream_version(claimed_version)
            status = ("MATCH" if versions_agree(runtime_version, normalized_claimed)
                      else "VERSION_MISMATCH")
            reason = None
            break  # stop at the first command that both succeeded and matched

        findings.append({
            "name": name,
            "metadata_version": claimed_version,
            "runtime_version": runtime_version,
            "status": status,
            "reason": reason,
            "confidence": confidence,
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("Version cross-check: no metadata-detected packages with a known check command.")
        return

    mismatches = sum(1 for f in findings if f["status"] == "VERSION_MISMATCH")
    print(f"Version cross-check: {len(findings)} package(s) checked, {mismatches} mismatch(es).\n")
    for f in findings:
        print(f"{f['name']}")
        print(f"  Metadata version: {f['metadata_version']}")
        print(f"  Runtime version:  {f['runtime_version']}")
        print(f"  Status:           {f['status']}")
        print()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 version_crosscheck.py <image_name> <syft.json> [test_id]")
        sys.exit(1)

    image_name, syft_json = sys.argv[1], sys.argv[2]
    test_id = sys.argv[3] if len(sys.argv) > 3 else "unnamed"

    out_dir = get_results_dir("L4", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(image_name, syft_json)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")
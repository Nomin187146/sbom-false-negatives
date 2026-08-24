"""
runtime_introspection.py  (New Check 3)
=========================================
Gap type: Coverage
Catches: RQ1/RQ2's finding that Python and Node have no fallback at all
once metadata is gone, unlike System/C, which at least gets a chance
via binary fingerprinting. This check gives them an equivalent: discover
packages directly on disk, import them in a sandboxed environment, and
ask the module itself for its version.

Population: Python/Node package directories found on disk that have NO
corresponding Syft detection at all (the metadata-absent scenario, not
the "detected but unverified" scenarios L3/L4 already cover).

SAFETY REQUIREMENT, not optional: this check executes code discovered
inside the image. It MUST run in an isolated, disposable environment —
no network access, read-only filesystem, no elevated capabilities — see
ISOLATION_FLAGS below. This is fundamentally different from every other
check in this proposal, which only read files or run known, trusted
commands; this one runs arbitrary, untrusted code.

LIMITATION: fully defeated by bundling (webpack, minification), since
there is no importable module boundary left once dependency code has
been merged into a single output file. Only applies to unbundled code,
exactly the scenario RQ1's Case 1 (selective dependency deletion) and
RQ2's plain multi-stage exclusion produce.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import (
    load_syft_accounted_paths,
    capture_console_output,
    get_results_dir,
    save_findings_json,
)

# Hard isolation requirement — never relax these for this check.
ISOLATION_FLAGS = [
    "--network", "none",
    "--read-only",
    "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges",
    "--memory", "256m",
    "--pids-limit", "64",
]


def find_python_package_dirs(exported_fs_root: str) -> list[str]:
    """
    Find candidate Python package directories under any site-packages
    OR dist-packages tree: any subdirectory containing an __init__.py,
    taken as a plausible importable module, regardless of whether
    Syft's metadata (.dist-info) exists for it.

    Debian-family systems rename site-packages to dist-packages for
    OS-managed pip installs (e.g. pip3 install --break-system-packages),
    reserving site-packages for the unpatched, upstream convention used
    in virtualenvs and non-Debian systems. Checking site-packages alone
    silently misses every OS-managed Python package on a Debian-based
    image, confirmed directly against a real comprehensive test image,
    where this returned zero candidates despite genuine, unmodified
    packages being present under dist-packages the whole time.
    """
    PACKAGE_DIR_NAMES = {"site-packages", "dist-packages"}
    results = []
    for dirpath, dirnames, filenames in os.walk(exported_fs_root):
        if os.path.basename(dirpath) not in PACKAGE_DIR_NAMES:
            continue
        for name in dirnames:
            candidate = os.path.join(dirpath, name)
            if os.path.isfile(os.path.join(candidate, "__init__.py")):
                results.append(name)
    return results


def find_node_package_dirs(exported_fs_root: str) -> list[str]:
    """
    Find candidate Node package names under any node_modules tree that
    have real source files present, regardless of whether package.json
    metadata still exists for them.
    """
    results = []
    for dirpath, dirnames, filenames in os.walk(exported_fs_root):
        if os.path.basename(dirpath) != "node_modules":
            continue
        for name in dirnames:
            candidate = os.path.join(dirpath, name)
            if any(f.endswith(".js") for f in os.listdir(candidate) if os.path.isfile(os.path.join(candidate, f))):
                results.append(name)
    return results


def sandboxed_import_check_python(image_name: str, module_name: str, timeout: int = 15):
    """
    Attempts `import <module_name>; print(<module_name>.__version__)`
    inside an isolated, disposable container. Returns the version string
    if found, or None if the import failed or no version attribute
    exists (both are normal, expected outcomes, not errors).
    """
    cmd = ["docker", "run", "--rm"] + ISOLATION_FLAGS + [
        image_name, "python3", "-c",
        f"import {module_name}; print({module_name}.__version__)",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=timeout)
        if result.returncode != 0:
            return None
        output = result.stdout.decode("utf-8", errors="replace").strip()
        return output if output else None
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None


def sandboxed_import_check_node(image_name: str, module_name: str, timeout: int = 15):
    """Node equivalent: require(<module>/package.json).version inside an isolated container."""
    cmd = ["docker", "run", "--rm"] + ISOLATION_FLAGS + [
        image_name, "node", "-e",
        f"console.log(require('{module_name}/package.json').version)",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=timeout)
        if result.returncode != 0:
            return None
        output = result.stdout.decode("utf-8", errors="replace").strip()
        return output if output else None
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError):
        return None


def run(exported_fs_root: str, image_name: str, syft_json_path: str) -> list[dict]:
    """
    Returns one finding per Python/Node package found on disk with NO
    corresponding Syft detection at all — the true metadata-absent
    coverage gap this check exists to address.
    """
    accounted_paths = load_syft_accounted_paths(syft_json_path)
    findings = []

    for module_name in find_python_package_dirs(exported_fs_root):
        # Skip if Syft already found this module under any metadata path
        already_detected = any(module_name in p for p in accounted_paths)
        if already_detected:
            continue
        version = sandboxed_import_check_python(image_name, module_name)
        findings.append({
            "ecosystem": "python", "name": module_name,
            "recovered_version": version,
            "status": "RECOVERED_VIA_INTROSPECTION" if version else "IMPORT_FAILED_OR_NO_VERSION",
        })

    for module_name in find_node_package_dirs(exported_fs_root):
        already_detected = any(module_name in p for p in accounted_paths)
        if already_detected:
            continue
        version = sandboxed_import_check_node(image_name, module_name)
        findings.append({
            "ecosystem": "node", "name": module_name,
            "recovered_version": version,
            "status": "RECOVERED_VIA_INTROSPECTION" if version else "IMPORT_FAILED_OR_NO_VERSION",
        })

    return findings


def print_report(findings: list[dict]) -> None:
    if not findings:
        print("Runtime introspection: no undetected Python/Node packages found.")
        return

    recovered = sum(1 for f in findings if f["status"] == "RECOVERED_VIA_INTROSPECTION")
    print(f"Runtime introspection: {len(findings)} undetected package(s) found, {recovered} recovered.\n")
    for f in findings:
        print(f"[{f['ecosystem']}] {f['name']}: {f['status']}"
              + (f" (version={f['recovered_version']})" if f['recovered_version'] else ""))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python3 runtime_introspection.py <exported_fs_root> <image_name> <syft.json> [test_id]")
        sys.exit(1)

    fs_root, image_name, syft_json = sys.argv[1], sys.argv[2], sys.argv[3]
    test_id = sys.argv[4] if len(sys.argv) > 4 else "unnamed"

    out_dir = get_results_dir("NEW3", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        results = run(fs_root, image_name, syft_json)
        print_report(results)

    save_findings_json(results, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")
"""
entrypoint_opacity.py  (New Check 4)
======================================
Gap type: Explanation
Catches: RQ4 Case 3 (entrypoint script indirection) — Level 4's runtime
version check can silently fail against an image whose entrypoint
ignores whatever argument it's given. Without this check, that failure
looks identical to any other UNVERIFIABLE result. This check inspects
the image's own configuration first, so the report can say WHY
execution-based recovery may not work, rather than just going quiet.

Logic:
    Inspect the image's ENTRYPOINT (and CMD, since either can determine
    what actually runs) via `docker inspect`. If ENTRYPOINT is a shell
    script (a single path ending in a common script extension, or
    invoked via a shell interpreter like /bin/sh) rather than a direct
    reference to a binary, flag ENTRYPOINT_OPAQUE. This does not itself
    detect anything malicious; it is a diagnostic flag meant to sit
    alongside Level 4's results, explaining a likely cause if version
    recovery for this image comes back UNVERIFIABLE.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared_utils import capture_console_output, get_results_dir, save_findings_json

SHELL_INTERPRETERS = {"/bin/sh", "/bin/bash", "sh", "bash", "/bin/dash"}
SCRIPT_EXTENSIONS = (".sh", ".bash")


def inspect_image_config(image_name: str) -> dict:
    """
    Returns the image's Entrypoint and Cmd, as reported by `docker
    inspect`. Returns None if the image can't be inspected (not found,
    Docker unreachable), rather than raising.
    """
    try:
        result = subprocess.run(
            ["docker", "inspect", "--format",
             '{{json .Config.Entrypoint}}|||{{json .Config.Cmd}}', image_name],
            capture_output=True, timeout=10,
        )
        if result.returncode != 0:
            return None
        output = result.stdout.decode("utf-8", errors="replace").strip()
        entrypoint_raw, _, cmd_raw = output.partition("|||")
        entrypoint = json.loads(entrypoint_raw) if entrypoint_raw and entrypoint_raw != "null" else None
        cmd = json.loads(cmd_raw) if cmd_raw and cmd_raw != "null" else None
        return {"entrypoint": entrypoint, "cmd": cmd}
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError,
            json.JSONDecodeError):
        return None


def is_opaque_entrypoint(entrypoint) -> bool:
    """
    Returns True if the entrypoint looks like a shell script rather than
    a direct binary reference, based on two signals: it's invoked
    through a shell interpreter, or its path ends in a common script
    extension. This is a heuristic, not a certainty, a script-looking
    entrypoint that simply execs the real binary at the end would not
    actually cause the opacity Case 3 demonstrated, but there is no
    reliable way to know that without reading the script's contents.
    """
    if not entrypoint:
        return False
    first = entrypoint[0]
    if first in SHELL_INTERPRETERS:
        return True
    if any(first.endswith(ext) for ext in SCRIPT_EXTENSIONS):
        return True
    return False


def run(image_name: str) -> dict:
    """
    Returns a single finding dict for the image, since this check
    examines the image's configuration as a whole, not per-package.
    """
    config = inspect_image_config(image_name)
    if config is None:
        return {"image": image_name, "status": "UNVERIFIABLE", "reason": "could not inspect image"}

    opaque = is_opaque_entrypoint(config["entrypoint"])

    return {
        "image": image_name,
        "entrypoint": config["entrypoint"],
        "cmd": config["cmd"],
        "status": "ENTRYPOINT_OPAQUE" if opaque else "ENTRYPOINT_DIRECT",
        "note": ("Level 4 runtime checks may fail or be unreliable for this image, "
                 "since the entrypoint appears to be a shell script rather than a "
                 "direct binary reference.") if opaque else None,
    }


def print_report(finding: dict) -> None:
    print(f"Entrypoint opacity: {finding['image']}")
    print(f"  Entrypoint: {finding.get('entrypoint')}")
    print(f"  Cmd:        {finding.get('cmd')}")
    print(f"  Status:     {finding['status']}")
    if finding.get("note"):
        print(f"  Note:       {finding['note']}")
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 entrypoint_opacity.py <image_name> [test_id]")
        sys.exit(1)

    image_name = sys.argv[1]
    test_id = sys.argv[2] if len(sys.argv) > 2 else "unnamed"

    out_dir = get_results_dir("NEW4", test_id)
    log_path = os.path.join(out_dir, "console.log")

    with capture_console_output(log_path):
        result = run(image_name)
        print_report(result)

    save_findings_json(result, os.path.join(out_dir, "findings.json"))
    print(f"\nSaved console log and findings.json to: {out_dir}")

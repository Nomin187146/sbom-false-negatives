#!/usr/bin/env python3
"""
run_evaluation.py
=================
Build each test image, scan it with Syft, Trivy and Grype, run the wrapper
over it, and record everything to results/evaluation/<image>.json.

This script only *collects*. It makes no judgement about whether a scanner was
right — that is score.py's job, and keeping the two apart means the scoring can
be rerun and argued with without repeating hours of container builds.

Requires Docker, syft, trivy and grype on PATH.

    python3 eval/run_evaluation.py                    everything
    python3 eval/run_evaluation.py --images redis-repro,ghost-combined
    python3 eval/run_evaluation.py --clean-only       stock images only
    python3 eval/run_evaluation.py --skip-build       reuse built images
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "evaluation"
TAG_PREFIX = "wrapper-eval"


# ---------------------------------------------------------------------------
# running things
# ---------------------------------------------------------------------------

def run(cmd, timeout=1800, **kw):
    """Run a command, returning (returncode, stdout, stderr, seconds)."""
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)
        return (p.returncode, p.stdout.decode("utf-8", "replace"),
                p.stderr.decode("utf-8", "replace"), time.perf_counter() - t0)
    except subprocess.TimeoutExpired:
        return (-1, "", f"timed out after {timeout}s", time.perf_counter() - t0)
    except OSError as e:
        return (-1, "", str(e), time.perf_counter() - t0)


def require(*tools):
    missing = [t for t in tools if not shutil.which(t)]
    if missing:
        sys.exit(f"not on PATH: {', '.join(missing)}\n"
                 f"Install them, or run with --skip-scanners to collect wrapper "
                 f"output only.")


def tool_versions():
    v = {}
    for t, args in [("docker", ["docker", "--version"]),
                    ("syft", ["syft", "version"]),
                    ("trivy", ["trivy", "--version"]),
                    ("grype", ["grype", "version"])]:
        if shutil.which(t):
            rc, out, err, _ = run(args, timeout=60)
            v[t] = (out or err).strip().splitlines()[0] if (out or err) else "?"
    return v


# ---------------------------------------------------------------------------
# scanners, each normalised to a list of {name, version, ecosystem, locations}
# ---------------------------------------------------------------------------

ECO = {"deb": "deb", "debian": "deb", "apk": "apk", "npm": "npm",
       "node-pkg": "npm", "javascript": "npm", "python": "python",
       "python-pkg": "python", "pypi": "python", "go-module": "go",
       "binary": "binary", "rpm": "rpm"}


def norm_eco(s):
    return ECO.get((s or "").lower(), (s or "unknown").lower())


def scan_syft(image):
    rc, out, err, secs = run(["syft", image, "-o", "syft-json", "-q"])
    if rc != 0:
        return {"error": err.strip()[:400], "seconds": secs, "components": []}
    doc = json.loads(out)
    comps = []
    for a in doc.get("artifacts", []):
        comps.append({
            "name": a.get("name"),
            "version": a.get("version"),
            "ecosystem": norm_eco(a.get("type")),
            "locations": [l.get("path") for l in a.get("locations", []) if l.get("path")],
        })
    return {"seconds": secs, "components": comps,
            "count": len(comps), "raw_kb": round(len(out) / 1024, 1)}


def scan_trivy(image):
    rc, out, err, secs = run(
        ["trivy", "image", "--format", "json", "--scanners", "vuln",
         "--list-all-pkgs", "--quiet", image])
    if rc != 0:
        return {"error": err.strip()[:400], "seconds": secs, "components": []}
    doc = json.loads(out)
    comps, vulns = [], []
    for res in doc.get("Results", []):
        eco = norm_eco(res.get("Type"))
        for p in res.get("Packages", []) or []:
            comps.append({
                "name": p.get("Name"),
                "version": p.get("Version"),
                "ecosystem": eco,
                "locations": [res.get("Target")],
            })
        for v in res.get("Vulnerabilities", []) or []:
            vulns.append({"id": v.get("VulnerabilityID"),
                          "package": v.get("PkgName"),
                          "severity": v.get("Severity")})
    return {"seconds": secs, "components": comps, "count": len(comps),
            "vulnerabilities": vulns, "vuln_count": len(vulns)}


def scan_grype(image):
    """
    Grype is a vulnerability matcher rather than an SBOM generator: it consumes
    the same cataloguing as Syft. It is included so a component a scanner never
    reports can be shown to become a CVE nobody is told about.
    """
    rc, out, err, secs = run(["grype", image, "-o", "json", "-q"])
    if rc != 0:
        return {"error": err.strip()[:400], "seconds": secs}
    doc = json.loads(out)
    vulns = [{"id": m.get("vulnerability", {}).get("id"),
              "package": m.get("artifact", {}).get("name"),
              "version": m.get("artifact", {}).get("version"),
              "severity": m.get("vulnerability", {}).get("severity")}
             for m in doc.get("matches", [])]
    return {"seconds": secs, "vulnerabilities": vulns, "vuln_count": len(vulns)}


# ---------------------------------------------------------------------------
# the wrapper
# ---------------------------------------------------------------------------

def export_rootfs(image, dest: Path):
    """docker export needs a container, not an image."""
    rc, cid, err, _ = run(["docker", "create", image])
    if rc != 0:
        return None, err
    cid = cid.strip()
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with subprocess.Popen(["docker", "export", cid],
                              stdout=subprocess.PIPE) as p:
            rc2 = subprocess.run(["tar", "-x", "-C", str(dest)],
                                 stdin=p.stdout, capture_output=True).returncode
        return (dest, None) if rc2 == 0 else (None, "tar failed")
    finally:
        run(["docker", "rm", "-f", cid], timeout=120)


def run_wrapper(image, rootfs: Path, syft_json: Path, test_id: str):
    """
    The orchestrator takes an optional test_id and writes its report to
    results/COMBINED_<test_id>/report.json. Without one it uses "unnamed" for
    every image, so each run silently overwrote the last — which is how an
    evaluation ends up scoring one image seven times. The id is passed
    explicitly and the report read from the path it implies, rather than
    guessed at by scanning for recently modified files.
    """
    t0 = time.perf_counter()
    rc, out, err, _ = run(
        [sys.executable, str(ROOT / "src" / "orchestrator.py"),
         str(rootfs), image, str(syft_json), test_id], timeout=3600)
    secs = time.perf_counter() - t0
    report = ROOT / "results" / f"COMBINED_{test_id}" / "report.json"
    if report.is_file():
        try:
            return {"seconds": secs, "findings": json.loads(report.read_text()),
                    "source": str(report.relative_to(ROOT)), "returncode": rc,
                    "stdout": out[-4000:]}
        except json.JSONDecodeError as e:
            err = f"{report} is not valid JSON: {e}\n" + err
    return {"seconds": secs, "findings": None, "returncode": rc,
            "stdout": out[-8000:], "stderr": err[-4000:]}


# ---------------------------------------------------------------------------
# per-image driver
# ---------------------------------------------------------------------------

def build(dockerfile, tag):
    df = ROOT / dockerfile
    if not df.is_file():
        return False, f"missing {dockerfile}"
    rc, out, err, secs = run(
        ["docker", "build", "-f", str(df), "-t", tag, str(ROOT)], timeout=5400)
    return rc == 0, (err[-2000:] if rc else f"built in {secs:.0f}s")


def evaluate(image_tag, spec, args, workdir: Path):
    rec = {"image": image_tag, "spec_id": spec.get("id"),
           "clean": bool(spec.get("clean")), "when": time.strftime("%F %T")}

    if not args.skip_scanners:
        print("   syft ...", flush=True)
        rec["syft"] = scan_syft(image_tag)
        print("   trivy ...", flush=True)
        rec["trivy"] = scan_trivy(image_tag)
        print("   grype ...", flush=True)
        rec["grype"] = scan_grype(image_tag)
    else:
        rec["syft"] = scan_syft(image_tag)      # the wrapper needs it anyway

    sj = workdir / "syft.json"
    sj.write_text(json.dumps({"artifacts": [
        {"name": c["name"], "version": c["version"], "type": c["ecosystem"],
         "locations": [{"path": p} for p in c["locations"]]}
        for c in rec["syft"].get("components", [])]}))

    print("   exporting filesystem ...", flush=True)
    rootfs, err = export_rootfs(image_tag, workdir / "rootfs")
    if rootfs is None:
        rec["wrapper"] = {"error": f"export failed: {err}"}
        return rec
    print("   wrapper ...", flush=True)
    rec["wrapper"] = run_wrapper(image_tag, rootfs, sj, spec["id"])
    shutil.rmtree(rootfs, ignore_errors=True)
    return rec


def main():
    import yaml
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", default="eval/ground_truth.yaml")
    ap.add_argument("--images", default="", help="comma-separated spec ids")
    ap.add_argument("--clean-only", action="store_true")
    ap.add_argument("--seeded-only", action="store_true")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-scanners", action="store_true")
    args = ap.parse_args()

    require("docker")
    if not args.skip_scanners:
        require("syft", "trivy", "grype")

    truth = yaml.safe_load((ROOT / args.truth).read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "_environment.json").write_text(json.dumps(
        {"tools": tool_versions(), "when": time.strftime("%F %T")}, indent=1))

    wanted = {x.strip() for x in args.images.split(",") if x.strip()}
    workdir = OUT / "_work"
    workdir.mkdir(exist_ok=True)

    if not args.clean_only:
        for spec in truth["images"]:
            if wanted and spec["id"] not in wanted:
                continue
            tag = f"{TAG_PREFIX}/{spec['id']}:latest"
            print(f"\n=== {spec['id']}")
            if not args.skip_build:
                print("   building ...", flush=True)
                ok, msg = build(spec["dockerfile"], tag)
                if not ok:
                    print(f"   BUILD FAILED: {msg}")
                    (OUT / f"{spec['id']}.json").write_text(
                        json.dumps({"image": tag, "spec_id": spec["id"],
                                    "build_error": msg}, indent=1))
                    continue
            rec = evaluate(tag, spec, args, workdir)
            (OUT / f"{spec['id']}.json").write_text(json.dumps(rec, indent=1))
            print(f"   written results/evaluation/{spec['id']}.json")

    if not args.seeded_only:
        for image in truth.get("clean_baseline", []):
            sid = "clean_" + re.sub(r"[^A-Za-z0-9]+", "_", image)
            if wanted and sid not in wanted:
                continue
            print(f"\n=== {image}  (stock)")
            rc, _, err, _ = run(["docker", "pull", image], timeout=1800)
            if rc != 0:
                print(f"   PULL FAILED: {err.strip()[:200]}")
                continue
            rec = evaluate(image, {"id": sid, "clean": True}, args, workdir)
            (OUT / f"{sid}.json").write_text(json.dumps(rec, indent=1))
            print(f"   written results/evaluation/{sid}.json")

    shutil.rmtree(workdir, ignore_errors=True)
    print("\nnow run:  python3 eval/score.py")


if __name__ == "__main__":
    main()

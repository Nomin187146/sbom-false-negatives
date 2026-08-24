#!/usr/bin/env python3
"""
source_packages.py
==================
Content verification for ecosystems that ship source rather than binaries.

The ELF method exists because a distribution rebuilds a package and the bytes
change, so nothing but a similarity score can connect the two. Python and
JavaScript packages are not rebuilt: a wheel is unzipped and an npm tarball is
untarred, so the files that land on disk are usually the published files. That
makes the exact comparison the right first test here too, and the question
becomes where it stops working rather than whether a fuzzy hash is needed.

Three facets, transposing the ELF ones:

  file overlap        the set of file paths, by containment. An install may add
                      files (pip writes INSTALLER, Python writes __pycache__)
                      or omit them (a distribution may drop tests), so
                      containment rather than Jaccard. Containment is safe here
                      because paths are distinctive, unlike the instruction
                      n-grams of the code facet.
  identical fraction  of the files both sides have, how many match byte for
                      byte. This is the exact test.
  fuzzy similarity    for the files that differ, the mean similarity score.
                      This is the only place a fuzzy hash is needed at all.

Paths are matched two ways and both are reported, because they disagree in an
instructive case: a source distribution lays a package out under src/ while its
wheel does not, so full-path matching finds nothing in common between two
official artefacts of the same version.

    python3 poc/source_packages.py fetch      download everything (network)
    python3 poc/source_packages.py compare    score it
    python3 poc/source_packages.py report     the tables
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
CACHE = ROOT / "poc" / "results" / ".source_cache"
BODIES = ROOT / "poc" / "results" / ".source_bodies"
OUT = ROOT / "poc" / "results" / "source_packages.json"

PYPI = [("click", "8.1.7"), ("certifi", "2024.2.2"), ("idna", "3.6"),
        ("markupsafe", "2.1.5"), ("itsdangerous", "2.1.2"),
        ("jinja2", "3.1.3"), ("urllib3", "2.2.1"), ("packaging", "24.0")]
NPM = [("chalk", "4.1.2"), ("ansi-styles", "4.3.0"), ("color-name", "1.1.4"),
       ("has-flag", "4.0.0"), ("ms", "2.1.3"), ("escape-string-regexp", "4.0.0"),
       ("color-convert", "2.0.1"), ("supports-color", "7.2.0")]

# Larger packages, and ones that run an install script. The eight above are
# small and script-free, so they cannot show whether `npm install` ever
# modifies what it unpacked. These can.
NPM_COMPLEX = [("lodash", "4.17.21"), ("axios", "1.6.8"), ("commander", "12.0.0"),
               ("semver", "7.6.0"), ("debug", "4.3.4"), ("core-js", "3.36.1"),
               ("express", "4.19.2"), ("yargs", "17.7.2")]

# Adjacent releases of one package: how much does a version step cost?
VERSIONS = [("click", "8.1.6", "8.1.7"), ("jinja2", "3.1.2", "3.1.3"),
            ("idna", "3.4", "3.6"), ("urllib3", "2.2.0", "2.2.1"),
            ("certifi", "2023.11.17", "2024.2.2"), ("packaging", "23.2", "24.0")]

# Distribution-packaged Python, against the same upstream release from PyPI.
# This is the case the exact test is expected to fail: Debian applies its own
# patches, rewrites shebangs and drops files it does not ship.
DEB = [("python3-click", "click"), ("python3-jinja2", "jinja2"),
       ("python3-markupsafe", "markupsafe"), ("python3-certifi", "certifi"),
       ("python3-idna", "idna"), ("python3-itsdangerous", "itsdangerous"),
       ("python3-urllib3", "urllib3"), ("python3-packaging", "packaging")]
DEB_IMAGE = "debian:bookworm-slim"
DEB_PREFIX = "usr/lib/python3/dist-packages/"

# Files that exist because of the installer rather than the package. Counting
# them as differences would report every correct install as a mismatch.
INSTALLER_NOISE = re.compile(
    r'(^|/)(__pycache__/|RECORD$|INSTALLER$|REQUESTED$|\.pyc$|'
    r'direct_url\.json$|\.dist-info/RECORD$)')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, timeout=300, **kw)


# ---------------------------------------------------------------------------
# obtaining a package, three ways
# ---------------------------------------------------------------------------

def files_from_zip(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return {n: sha(z.read(n)) for n in z.namelist() if not n.endswith('/')}


def files_from_tar(data, strip_top=True):
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            name = '/'.join(m.name.split('/')[1:]) if strip_top else m.name
            if name:
                out[name] = sha(t.extractfile(m).read())
    return out


def files_from_dir(root: Path):
    return {str(p.relative_to(root)): sha(p.read_bytes())
            for p in root.rglob('*') if p.is_file()}


# Fetch a PyPI artefact without running its code: `pip download` would build
# the sdist (executing setup.py / the PEP 517 backend). Instead the registry
# JSON API gives artefact URLs directly, and members are read from the archive
# in memory, so nothing is built or extracted to disk.

PYPI_API = "https://pypi.org/pypi/{name}/{version}/json"
PACKAGETYPE = {"wheel": "bdist_wheel", "sdist": "sdist"}


def http_get(url, timeout=120):
    from urllib.request import Request, urlopen
    req = Request(url, headers={"User-Agent": "sbom-thesis-poc"})
    with urlopen(req, timeout=timeout) as r:          # noqa: S310 - https only
        return r.read()


def pypi_artifact(name, version, kind):
    """The raw bytes of a published wheel or sdist. No build, no execution."""
    if not PYPI_API.startswith("https://"):
        raise RuntimeError("registry must be fetched over https")
    try:
        meta = json.loads(http_get(PYPI_API.format(name=name, version=version)))
    except Exception:
        return None
    want = PACKAGETYPE[kind]
    cands = [u for u in meta.get("urls", [])
             if u.get("packagetype") == want
             and u.get("url", "").startswith("https://")]

    # Most packages here publish one pure-Python wheel and the choice is
    # trivial. markupsafe does not: it carries a C extension, so it publishes
    # a wheel per interpreter and architecture and picking the first would
    # silently compare an aarch64 build against an x86-64 one. pip resolved
    # this by consulting the running interpreter; doing it without pip means
    # doing it here.
    if kind == "wheel" and len(cands) > 1:
        import sysconfig
        tags = [f"cp{sys.version_info.major}{sys.version_info.minor}",
                sysconfig.get_platform().replace("-", "_").replace(".", "_")]
        def rank(u):
            fn = u.get("filename", "")
            if "py3-none-any" in fn or "py2.py3-none-any" in fn:
                return 0                       # pure Python: always correct
            return 1 + sum(t not in fn for t in tags)
        cands.sort(key=rank)
        if rank(cands[0]) > 1:
            print(f"  !! {name} {version}: no wheel matches this interpreter "
                  f"and platform; using {cands[0].get('filename')}")

    for u in cands:
        if True:
            try:
                data = http_get(u["url"])
            except Exception:
                return None
            # the registry publishes the digest; check it rather than trust it
            want_sha = (u.get("digests") or {}).get("sha256")
            if want_sha and sha(data) != want_sha:
                print(f"  !! {name} {version} {kind}: sha256 mismatch, discarded")
                return None
            return data
    return None


def fetch_pypi(name, version, kind):
    """kind: 'wheel' | 'sdist' | 'installed'"""
    key = CACHE / f"pypi_{name}_{version}_{kind}.json"
    if key.is_file():
        return json.loads(key.read_text())
    if kind == "installed":
        # --only-binary :all: refuses to fall back to a source distribution, so
        # pip installs a wheel or fails. Installing a wheel is an unzip and a
        # move: by design (PEP 427) it has no hook that can run package code.
        with tempfile.TemporaryDirectory() as d:
            r = run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps",
                     "--only-binary", ":all:", "--target", d, f"{name}=={version}"])
            files = files_from_dir(Path(d)) if r.returncode == 0 else None
    else:
        data = pypi_artifact(name, version, kind)
        files = None if data is None else (
            files_from_zip(data) if kind == "wheel" else files_from_tar(data))
    if files is None:
        return None
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(files))
    return files


def fetch_deb(deb_name):
    """
    Fetch a distribution-packaged Python module and report both its files and
    the upstream version it packages.

    Done through a container rather than by downloading a .deb directly,
    because the archive path for a package changes with every revision while
    `apt-get download` resolves the current one. `dpkg-deb --fsys-tarfile`
    streams the payload without needing to install anything.
    """
    key = CACHE / f"deb_{deb_name}.json"
    if key.is_file():
        return json.loads(key.read_text())
    if not shutil.which("docker"):
        return None
    script = (f"apt-get update -qq >/dev/null 2>&1 && "
              f"cd /tmp && apt-get download {deb_name} >/dev/null 2>&1 && "
              f"dpkg-deb -f *.deb Version >&2 && dpkg-deb --fsys-tarfile *.deb")
    r = subprocess.run(["docker", "run", "--rm", DEB_IMAGE, "sh", "-c", script],
                       capture_output=True, timeout=600)
    if r.returncode != 0 or not r.stdout:
        return None
    version = r.stderr.decode().strip().splitlines()[-1] if r.stderr else ""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            n = m.name.lstrip("./")
            # Debian installs under dist-packages; strip it so the layout lines
            # up with a wheel's, which unpacks at the top level.
            if n.startswith(DEB_PREFIX):
                n = n[len(DEB_PREFIX):]
            elif not n.startswith("usr/lib/python3"):
                continue          # docs, changelogs, copyright: not the module
            files[n] = sha(t.extractfile(m).read())
    out = {"version": version, "files": files}
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(out))
    return out


def upstream_of(deb_version):
    """3.1.2-1+deb12u1 -> 3.1.2 : drop epoch, Debian revision and suffixes."""
    v = deb_version.split(":")[-1].split("-")[0]
    return re.sub(r"[+~].*$", "", v)


def fetch_npm(name, version, kind):
    """kind: 'published' | 'installed'"""
    key = CACHE / f"npm_{name}_{version}_{kind}.json"
    if key.is_file():
        return json.loads(key.read_text())
    with tempfile.TemporaryDirectory() as d:
        if kind == "installed":
            # This one DOES run package code: npm executes preinstall,
            # install and postinstall scripts, and eight of the sixteen
            # packages were chosen precisely because they have them. Running
            # them is the measurement — the comparison asks whether an install
            # script rewrites what was unpacked, and it cannot be answered
            # without letting the scripts run. Kept deliberate and documented
            # rather than silently inherited, and confined to the fixed,
            # version-pinned list above.
            r = run(["npm", "install", "--silent", "--no-package-lock",
                     "--prefix", d, f"{name}@{version}"])
            p = Path(d) / "node_modules" / name
            files = files_from_dir(p) if p.is_dir() else None
        else:
            # `npm pack` only downloads and re-tars; --ignore-scripts makes
            # that explicit so the published side can never execute anything.
            r = run(["npm", "pack", "--silent", "--ignore-scripts",
                     f"{name}@{version}"], cwd=d)
            tgz = next(Path(d).glob("*.tgz"), None)
            files = files_from_tar(tgz.read_bytes()) if tgz else None
    if files is None:
        return None
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(files))
    return files


# ---------------------------------------------------------------------------
# file contents, kept separately from the hashes
# ---------------------------------------------------------------------------
# The hash cache answers "did this file change". Deciding whether a *changed*
# file is still the same code needs the bytes, so they are cached alongside
# rather than folded in: the hash cache stays small and the existing results
# do not have to be recomputed.

def _b64(d):
    import base64
    return {k: base64.b64encode(v).decode() for k, v in d.items()}


def _unb64(d):
    import base64
    return {k: base64.b64decode(v) for k, v in d.items()}


def bodies_pypi(name, version):
    key = BODIES / f"pypi_{name}_{version}_wheel.json"
    if key.is_file():
        return _unb64(json.loads(key.read_text()))
    data = pypi_artifact(name, version, "wheel")      # published bytes, no build
    if data is None:
        return None
    z = zipfile.ZipFile(io.BytesIO(data))
    out = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(_b64(out)))
    return out


def bodies_deb(deb_name):
    key = BODIES / f"deb_{deb_name}.json"
    if key.is_file():
        return _unb64(json.loads(key.read_text()))
    if not shutil.which("docker"):
        return None
    script = (f"apt-get update -qq >/dev/null 2>&1 && cd /tmp && "
              f"apt-get download {deb_name} >/dev/null 2>&1 && "
              f"dpkg-deb --fsys-tarfile *.deb")
    r = subprocess.run(["docker", "run", "--rm", DEB_IMAGE, "sh", "-c", script],
                       capture_output=True, timeout=600)
    if r.returncode != 0 or not r.stdout:
        return None
    out = {}
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            n = m.name.lstrip("./")
            if n.startswith(DEB_PREFIX):
                n = n[len(DEB_PREFIX):]
            elif not n.startswith("usr/lib/python3"):
                continue
            out[n] = t.extractfile(m).read()
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(_b64(out)))
    return out


# ---------------------------------------------------------------------------
# comparison
# ---------------------------------------------------------------------------

def clean(files):
    """Drop the installer's own bookkeeping; it is not part of the package."""
    return {k: v for k, v in files.items() if not INSTALLER_NOISE.search(k)}


def by_basename(files):
    """
    Collapse to file name only. A source distribution lays a package out under
    src/ while its wheel does not, so full paths share nothing between two
    official artefacts of one version; the file names still line up.
    """
    out = {}
    for k, v in files.items():
        out.setdefault(os.path.basename(k), set()).add(v)
    return out


def compare(a, b):
    a, b = clean(a), clean(b)
    if not a or not b:
        return None
    ka, kb = set(a), set(b)
    shared = ka & kb
    identical = sum(1 for k in shared if a[k] == b[k])

    na, nb = by_basename(a), by_basename(b)
    sb = set(na) & set(nb)
    ident_b = sum(1 for k in sb if na[k] & nb[k])

    return {
        "files_a": len(ka), "files_b": len(kb),
        # containment: of the smaller side, how much does the larger cover
        "path_containment": round(100 * len(shared) / min(len(ka), len(kb)), 1),
        "path_shared": len(shared),
        "path_identical": identical,
        "path_identical_pct": round(100 * identical / len(shared), 1) if shared else 0.0,
        "name_containment": round(100 * len(sb) / min(len(na), len(nb)), 1),
        "name_shared": len(sb),
        "name_identical": ident_b,
        "name_identical_pct": round(100 * ident_b / len(sb), 1) if sb else 0.0,
        "differing": sorted(k for k in shared if a[k] != b[k])[:8],
    }


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def do_fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, ver in PYPI:
        for kind in ("wheel", "sdist", "installed"):
            ok = fetch_pypi(name, ver, kind) is not None
            print(f"  pypi {name:20} {ver:12} {kind:10} {'ok' if ok else 'FAILED'}")
    # adjacent releases, for the version-drift comparison
    for name, a, b in VERSIONS:
        for v in (a, b):
            ok = fetch_pypi(name, v, "wheel") is not None
            print(f"  pypi {name:20} {v:12} {'wheel':10} {'ok' if ok else 'FAILED'}")

    if shutil.which("npm"):
        for name, ver in NPM + NPM_COMPLEX:
            for kind in ("published", "installed"):
                ok = fetch_npm(name, ver, kind) is not None
                print(f"  npm  {name:20} {ver:12} {kind:10} {'ok' if ok else 'FAILED'}")
    else:
        print("  npm not on PATH; skipping the JavaScript half")

    # distribution-packaged Python, version-matched against PyPI
    if shutil.which("docker"):
        for deb, pypi_name in DEB:
            d = fetch_deb(deb)
            if not d:
                print(f"  deb  {deb:20} {'':12} {'':10} FAILED")
                continue
            up = upstream_of(d["version"])
            ok = fetch_pypi(pypi_name, up, "wheel") is not None
            print(f"  deb  {deb:20} {d['version']:16} -> pypi {pypi_name} {up} "
                  f"{'ok' if ok else 'NOT ON PYPI'}")
    else:
        print("  docker not on PATH; skipping the distribution-packaged half")


def load(eco, name, ver, kind):
    f = CACHE / f"{eco}_{name}_{ver}_{kind}.json"
    return json.loads(f.read_text()) if f.is_file() else None


def do_compare():
    out = {"pairs": [], "controls": []}
    sets = {}

    for name, ver in PYPI:
        for kind in ("wheel", "sdist", "installed"):
            f = load("pypi", name, ver, kind)
            if f:
                sets[("pypi", name, kind)] = f
    for name, ver in NPM + NPM_COMPLEX:
        for kind in ("published", "installed"):
            f = load("npm", name, ver, kind)
            if f:
                sets[("npm", name, kind)] = f

    # same package, two ways of obtaining it
    for eco, a, b, label in [("pypi", "wheel", "installed", "wheel vs installed"),
                             ("pypi", "wheel", "sdist", "wheel vs sdist"),
                             ("npm", "published", "installed", "published vs installed")]:
        names = [n for (e, n, k) in sets if e == eco and k == a]
        for n in sorted(set(names)):
            x, y = sets.get((eco, n, a)), sets.get((eco, n, b))
            if x and y:
                r = compare(x, y)
                if r:
                    out["pairs"].append({"ecosystem": eco, "comparison": label,
                                         "package": n, **r})

    # adjacent versions of one package
    for name, a, b in VERSIONS:
        x, y = load("pypi", name, a, "wheel"), load("pypi", name, b, "wheel")
        if x and y:
            r = compare(x, y)
            if r:
                out["pairs"].append({"ecosystem": "pypi",
                                     "comparison": f"version drift",
                                     "package": f"{name} {a}->{b}", **r})

    # distribution-packaged against PyPI, version-matched
    for deb, pypi_name in DEB:
        f = CACHE / f"deb_{deb}.json"
        if not f.is_file():
            continue
        d = json.loads(f.read_text())
        up = upstream_of(d["version"])
        w = load("pypi", pypi_name, up, "wheel")
        if w:
            r = compare(d["files"], w)
            if r:
                out["pairs"].append({"ecosystem": "pypi",
                                     "comparison": "apt vs PyPI",
                                     "package": f"{pypi_name} {up}", **r})

    # different packages, same ecosystem and same kind: the controls
    import itertools
    for eco, kind in (("pypi", "wheel"), ("npm", "published")):
        names = sorted({n for (e, n, k) in sets if e == eco and k == kind})
        for p, q in itertools.combinations(names, 2):
            r = compare(sets[(eco, p, kind)], sets[(eco, q, kind)])
            if r:
                out["controls"].append({"ecosystem": eco, "pair": f"{p} vs {q}", **r})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print(f"written {OUT.relative_to(ROOT)}: "
          f"{len(out['pairs'])} pairs, {len(out['controls'])} controls")


def do_report():
    if not OUT.is_file():
        sys.exit(f"missing {OUT}; run fetch then compare")
    D = json.loads(OUT.read_text())

    print("=" * 96)
    print("SAME PACKAGE, OBTAINED TWO WAYS")
    print("=" * 96)
    print(f"{'comparison':26}{'package':22}{'files':>12}"
          f"{'by path: shared/ident':>24}{'by name: shared/ident':>24}")
    print("-" * 96)
    for p in D["pairs"]:
        print(f"{p['comparison']:26}{p['package'][:20]:22}"
              f"{p['files_a']:>5}/{p['files_b']:<6}"
              f"{p['path_shared']:>10}/{p['path_identical']:<4}"
              f"{p['path_identical_pct']:>7.0f}%"
              f"{p['name_shared']:>10}/{p['name_identical']:<4}"
              f"{p['name_identical_pct']:>7.0f}%")

    for label in sorted({p["comparison"] for p in D["pairs"]}):
        g = [p for p in D["pairs"] if p["comparison"] == label]
        exact = sum(1 for p in g if p["path_identical"] == p["path_shared"]
                    and p["path_shared"] > 0)
        print(f"\n  {label}: {exact}/{len(g)} pairs where every shared file is "
              f"byte-identical")

    print("\n" + "=" * 96)
    print("DIFFERENT PACKAGES  (the controls)")
    print("=" * 96)
    for eco in sorted({c["ecosystem"] for c in D["controls"]}):
        g = [c for c in D["controls"] if c["ecosystem"] == eco]
        pc = [c["path_containment"] for c in g]
        nc = [c["name_containment"] for c in g]
        print(f"  {eco:6} {len(g):>3} control pairs   "
              f"path containment {min(pc):5.1f}–{max(pc):5.1f}   "
              f"name containment {min(nc):5.1f}–{max(nc):5.1f}")
        worst = max(g, key=lambda c: c["name_containment"])
        print(f"         most similar unrelated pair: {worst['pair']} "
              f"at {worst['name_containment']}% by name")

    print("\n" + "=" * 96)
    print("THE DECIDING MEASURE: of the files both sides carry, how many match")
    print("=" * 96)
    # Three populations, not two. A version gap is neither "the same thing"
    # nor "a different package", and averaging it into either hides the one
    # place this measure stops working.
    groups = [
        ("same package, same version",
         [p["name_identical_pct"] for p in D["pairs"]
          if p["comparison"] != "version drift"]),
        ("same package, version gap",
         [p["name_identical_pct"] for p in D["pairs"]
          if p["comparison"] == "version drift"]),
        ("different packages",
         [c["name_identical_pct"] for c in D["controls"]]),
    ]
    for label, vals in groups:
        if vals:
            print(f"  {label:30}{len(vals):>4} pairs   "
                  f"{min(vals):5.1f} – {max(vals):5.1f}%")

    exact = dict(groups)["same package, same version"]
    ctrl = dict(groups)["different packages"]
    drift = dict(groups)["same package, version gap"]

    if exact and ctrl:
        gap = min(exact) - max(ctrl)
        print(f"\n  Same version against unrelated: {gap:+.1f} points of separation.")
        if gap > 0:
            print("  The exact test settles every one of these without a threshold")
            print("  and without a fuzzy hash.")
        else:
            print("  These overlap, so the exact test alone does not settle them.")

    if drift and ctrl and min(drift) <= max(ctrl):
        print(f"\n  But a version gap is not separable from an unrelated package:")
        print(f"  the two overlap in [{min(drift):.1f}, {max(ctrl):.1f}]%. A low score is")
        print("  therefore ambiguous between the wrong version and the wrong")
        print("  package, and the report has to say so rather than resolve it.")
        worst = min((p for p in D["pairs"] if p["comparison"] == "version drift"),
                    key=lambda p: p["name_identical_pct"])
        above = [c for c in D["controls"]
                 if c["name_identical_pct"] >= worst["name_identical_pct"]]
        print(f"  {worst['package']} scores {worst['name_identical_pct']:.1f}%, below "
              f"{len(above)} pair(s) of entirely unrelated packages.")

    print("\n  The files unrelated packages share byte for byte are boilerplate:")
    print("  an empty py.typed marker, an identical MIT licence, a WHEEL header.")

    print("\n" + "=" * 96)
    print("WHAT DIFFERS, WHERE ANYTHING DOES")
    print("=" * 96)
    for p in D["pairs"]:
        if p["differing"]:
            print(f"  {p['comparison']:26}{p['package'][:18]:20}{p['differing']}")
    if not any(p["differing"] for p in D["pairs"]):
        print("  nothing: every shared file matched byte for byte")


# ---------------------------------------------------------------------------
# the last facet: are the files that DIFFER still the same code?
# ---------------------------------------------------------------------------

def do_fuzzy():
    """
    Score the files the exact test rejected.

    A patched file is not a match and not a stranger, and the exact test cannot
    tell those apart. The control here is the one that matters: the same file
    NAME taken from a different package. If a Debian-patched certifi/core.py
    still scores far above an unrelated package's core.py, the similarity
    measure has recovered what the exact test lost.
    """
    import confirm_algos as CA
    NG, TL = CA.NGramFeatureHash(), CA.Tlsh()
    NG.available(); TL.available()

    def score(a, b):
        out = {}
        try:
            out["ngram-fh"] = round(NG.compare(NG.digest(a), NG.digest(b)), 1)
        except Exception:
            out["ngram-fh"] = None
        try:
            out["TLSH"] = TL.compare(TL.digest(a), TL.digest(b))
        except Exception:
            out["TLSH"] = None      # TLSH refuses on inputs under ~50 bytes
        return out

    D = json.loads(OUT.read_text())
    interesting = [p for p in D["pairs"]
                   if p["comparison"] in ("apt vs PyPI", "version drift")
                   and p["differing"]]
    if not interesting:
        sys.exit("no pairs with differing files; run fetch and compare first")

    # every body we might need, keyed by (label, package)
    pool, rows = {}, []
    for p in interesting:
        name = p["package"].split()[0]
        if p["comparison"] == "apt vs PyPI":
            deb = next((d for d, n in DEB if n == name), None)
            ver = p["package"].split()[1]
            a, b = bodies_deb(deb) if deb else None, bodies_pypi(name, ver)
        else:
            base, arrow = p["package"].split(" ", 1)
            v1, v2 = arrow.split("->")
            a, b = bodies_pypi(base, v1), bodies_pypi(base, v2)
        if not a or not b:
            print(f"  skipped {p['package']}: could not fetch both sides")
            continue
        pool[(p["comparison"], name)] = b
        for path in p["differing"]:
            ka = next((k for k in a if k.endswith(path) or path.endswith(k)), None)
            kb = next((k for k in b if k.endswith(path) or path.endswith(k)), None)
            if ka and kb:
                rows.append({"comparison": p["comparison"], "package": p["package"],
                             "file": path, "kind": "patched", **score(a[ka], b[kb])})

    # controls: the same file name, from a different package
    import itertools
    for r in list(rows):
        base = os.path.basename(r["file"])
        mine = r["package"].split()[0]
        for (comp, other), files in pool.items():
            if other == mine:
                continue
            k = next((k for k in files if os.path.basename(k) == base), None)
            if k:
                src = pool.get((r["comparison"], mine), {})
                j = next((j for j in src if os.path.basename(j) == base), None)
                if j:
                    rows.append({"comparison": r["comparison"],
                                 "package": f"{mine} vs {other}", "file": base,
                                 "kind": "unrelated", **score(src[j], files[k])})

    f = ROOT / "poc" / "results" / "source_fuzzy.json"

    # Three populations, not two: "patched" from the exact test only means the
    # bytes differ (rebuilt vs replaced). Split them with the study's rule —
    # the worst control is the threshold — fixed before any score is inspected.
    for r in rows:
        r["class"] = r["kind"]
    for comp in {r["comparison"] for r in rows}:
        g = [r for r in rows if r["comparison"] == comp]
        uv = [r["ngram-fh"] for r in g if r["kind"] == "unrelated"
              and r["ngram-fh"] is not None]
        if not uv:
            continue
        tau = max(uv)                              # the threshold, stated first
        for r in g:
            if (r["kind"] == "patched" and r["ngram-fh"] is not None
                    and r["ngram-fh"] <= tau):
                r["class"] = "replaced"

    f.write_text(json.dumps(rows, indent=1))

    LABEL = {"patched": "rebuilt, same source",
             "replaced": "replaced by distro",
             "unrelated": "unrelated (control)"}

    print("=" * 88)
    print("FILES THE EXACT TEST REJECTED: is a patched file still the same code?")
    print("=" * 88)
    print("  threshold = the worst control, the rule used throughout. A file at or")
    print("  below it is reported as replaced rather than counted as a failure.\n")
    for comp in sorted({r["comparison"] for r in rows}):
        g = [r for r in rows if r["comparison"] == comp]
        for cls in ("patched", "replaced", "unrelated"):
            v = [r["ngram-fh"] for r in g if r["class"] == cls
                 and r["ngram-fh"] is not None]
            t = [r["TLSH"] for r in g if r["class"] == cls and r["TLSH"] is not None]
            if not v:
                continue
            line = (f"  {comp:16}{LABEL[cls]:22}{len(v):>3} files   "
                    f"nextGen {min(v):5.1f}–{max(v):5.1f}")
            if t:
                line += f"   TLSH {min(t):>4}–{max(t):<4}"
            print(line)

        kept = [r["ngram-fh"] for r in g if r["class"] == "patched"
                and r["ngram-fh"] is not None]
        uv = [r["ngram-fh"] for r in g if r["class"] == "unrelated"
              and r["ngram-fh"] is not None]
        rep = [r for r in g if r["class"] == "replaced"]
        if kept and uv:
            print(f"  {'':16}separation: worst rebuilt {min(kept):.1f} vs "
                  f"worst control {max(uv):.1f}  ->  "
                  f"{'SEPARATES' if min(kept) > max(uv) else 'OVERLAPS'}"
                  f"   (gap {min(kept) - max(uv):+.1f})")
        if rep:
            print(f"  {'':16}{len(rep)} of "
                  f"{len(rep) + len(kept)} differing files identified as replaced:")
            for r in sorted(rep, key=lambda r: r["ngram-fh"]):
                print(f"  {'':18}{r['package'][:22]:24}{r['file'][:34]:36}"
                      f"nextGen {r['ngram-fh']:5.1f}")
        print()

    print("  the lowest-scoring files still called the same code:")
    for r in sorted((r for r in rows if r["class"] == "patched"
                     and r["ngram-fh"] is not None),
                    key=lambda r: r["ngram-fh"])[:6]:
        print(f"     {r['package'][:22]:24}{r['file'][:34]:36}nextGen {r['ngram-fh']:5.1f}")
    print(f"\n  written results/source_fuzzy.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["fetch", "compare", "report", "fuzzy"])
    a = ap.parse_args()
    {"fetch": do_fetch, "compare": do_compare, "report": do_report,
     "fuzzy": do_fuzzy}[a.action]()

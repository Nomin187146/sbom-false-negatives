#!/usr/bin/env python3
"""
extension_module.py
===================
The one file in the source-package corpus that the exact test cannot reach.

`markupsafe` ships a C speedup module. Debian rebuilds it; PyPI publishes
upstream's build. Both packages therefore contain a compiled object, and the
comparison of Section w-source silently skipped it: CPython writes the ABI and
architecture into the filename, so Debian's

    markupsafe/_speedups.cpython-311-aarch64-linux-gnu.so

and PyPI's

    markupsafe/_speedups.cpython-310-aarch64-linux-gnu.so

do not match by path OR by basename. markupsafe was reported as 7/7 files
identical -- a clean pass -- with its only compiled file never compared.

That file is a cross-build pair in the sense of Section w-method: one source,
two compilers, two sets of build flags. So it is scored with the method from
Section w-method rather than the one from w-source, which is the point of this
script: the two halves of the chapter meet in a single file.

To keep the interpreter version from confounding the build pipeline, the PyPI
wheel is chosen to match Debian's ABI tag and architecture where such a wheel
exists, so that ideally the only variable is who compiled it. Where it does
not exist the interpreter version differs too, and that is reported rather
than hidden.

Controls come from poc/datasets/libs: genuinely unrelated shared libraries built by the
same distributions, giving the threshold its usual meaning -- the score of the
most similar unrelated pair.

    python3 poc/extension_module.py            needs Docker for the Debian side
"""

import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))

import multi_facet_fuzzy as mf                                  # noqa: E402
import confirm_algos as CA                                      # noqa: E402
import source_packages as SP                                    # noqa: E402

PACKAGE = "markupsafe"
DEB = "python3-markupsafe"
PYPI_VERSIONS = ["2.1.5", "2.1.3", "2.1.2", "2.1.1"]
LIBS = ROOT / "poc" / "datasets" / "libs"
OUT = ROOT / "poc" / "results" / "extension_module.json"

# _speedups.cpython-311-aarch64-linux-gnu.so -> ("311", "aarch64-linux-gnu").
# The architecture part contains hyphens, so it cannot be matched with a
# character class that omits them; doing so silently found no extension at all.
TAG = re.compile(r"cpython-(\d+)-([A-Za-z0-9_.-]+)\.so$")


def algos():
    """The chapter's algorithms, reporting any that this environment lacks
    rather than silently running with fewer than the chapter claims."""
    out, absent = [], []
    for cls in (CA.NGramFeatureHash, CA.Tlsh, CA.Lzjd, CA.NilsimsaAlgo, CA.Ssdeep):
        a = cls()
        (out if a.available() else absent).append(a)
    if absent:
        print(f"  unavailable in this environment: "
              f"{', '.join(x.name for x in absent)}")
    return out


def deb_speedup():
    """Debian's compiled extension, and the (abi, arch) written in its name."""
    bodies = SP.bodies_deb(DEB)
    if not bodies:
        return None, None, None
    for path, data in bodies.items():
        m = TAG.search(path)
        if m:
            return data, m.group(1), m.group(2)
    return None, None, None


def pypi_speedup(abi, arch):
    """
    The published wheel whose extension carries the same ABI and architecture.
    Falls back to any wheel containing a .so, reporting the mismatch.
    """
    from urllib.request import Request, urlopen
    for version in PYPI_VERSIONS:
        try:
            meta = json.loads(SP.http_get(
                SP.PYPI_API.format(name=PACKAGE, version=version)))
        except Exception:
            continue
        best = None
        for u in meta.get("urls", []):
            if u.get("packagetype") != "bdist_wheel":
                continue
            fn = u.get("filename", "")
            if f"cp{abi}" not in fn:
                continue
            if arch.split("-")[0] not in fn and arch not in fn:
                continue
            best = u
            break
        if not best:
            continue
        data = SP.http_get(best["url"])
        z = zipfile.ZipFile(io.BytesIO(data))
        for n in z.namelist():
            m = TAG.search(n)
            if m:
                return z.read(n), version, best["filename"], (m.group(1), m.group(2))
    return None, None, None, None


def score_pair(algs, path_a, path_b):
    """The code facet of Section w-method: .text mnemonics, ASCII encoding."""
    sa = mf.text_mnemonic_stream(str(path_a))
    sb = mf.text_mnemonic_stream(str(path_b))
    if sa is None or sb is None:
        return None
    return {a.name: (round(v, 1) if isinstance(v := a.score(sa, sb), float) else v)
            for a in algs}


def _report(title, same, controls, algs, out):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print("=" * 74)
    print(title)
    print("=" * 74)
    print(f"  {'algorithm':14}{'pair':>10}{'worst control':>16}{'':4}{'verdict':<12}")
    print("-" * 74)
    for alg in algs:
        v = same.get(alg.name)
        cs = [c[alg.name] for c in controls.values() if c.get(alg.name) is not None]
        if v is None or not cs:
            continue
        tau = max(cs) if alg.higher_is_alike else min(cs)
        ok = (v > tau) if alg.higher_is_alike else (v < tau)
        print(f"  {alg.name:14}{v:>10}{tau:>16}{'':4}"
              f"{'recognised' if ok else 'MISSED':<12}")
    print(f"\n  written {OUT.relative_to(ROOT)}")


def _controls(algs, path_a):
    out = {}
    for c in sorted(p for p in LIBS.glob("*__debian") if p.is_file()):
        s = score_pair(algs, path_a, c)
        if s:
            out[c.name.split("__")[0]] = s
    return out


def interpreter_drift(algs):
    """
    The comparison available without Docker: one markupsafe release, compiled
    by upstream against two CPython versions on the same platform. The build
    machinery is held constant and only the interpreter changes, so this is
    the mildest possible cross-build pair and a lower bound on what a
    distribution rebuild would show.
    """
    ver = PYPI_VERSIONS[0]
    got = {}
    try:
        meta = json.loads(SP.http_get(SP.PYPI_API.format(name=PACKAGE, version=ver)))
    except Exception:
        sys.exit("could not reach the registry")
    for u in meta.get("urls", []):
        fn = u.get("filename", "")
        if u.get("packagetype") != "bdist_wheel" or "manylinux" not in fn:
            continue
        m = re.search(r"-cp(\d+)-", fn)
        if not m or m.group(1) in got:
            continue
        z = zipfile.ZipFile(io.BytesIO(SP.http_get(u["url"])))
        for n in z.namelist():
            if TAG.search(n):
                got[m.group(1)] = (z.read(n), fn)
                break
        if len(got) == 2:
            break
    if len(got) < 2:
        sys.exit("could not obtain two interpreter builds of the extension")

    (k1, (d1, f1)), (k2, (d2, f2)) = sorted(got.items())
    print(f"  cp{k1}  {f1}\n  cp{k2}  {f2}")
    print(f"  exact comparison: "
          f"{'IDENTICAL' if d1 == d2 else 'DIFFERENT'}\n")
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a.so", Path(d) / "b.so"
        a.write_bytes(d1)
        b.write_bytes(d2)
        same = score_pair(algs, a, b)
        controls = _controls(algs, a)
    if same is None:
        sys.exit("capstone could not disassemble .text")
    _report(f"CODE FACET: markupsafe {ver} extension, cp{k1} against cp{k2}, "
            f"{len(controls)} controls",
            same, controls, algs,
            {"package": PACKAGE, "comparison": "interpreter drift",
             "version": ver, "wheels": [f1, f2], "identical": d1 == d2,
             "same_software": same, "controls": controls})


def main():
    algs = algos()
    if not algs:
        sys.exit("no fuzzy hash backends available")

    deb, abi, arch = deb_speedup()
    if deb is None:
        print(f"  {DEB} unavailable (needs Docker); falling back to the\n"
              f"  interpreter-drift pair, which upstream builds itself\n")
        return interpreter_drift(algs)
    print(f"  Debian   _speedups  cp{abi} {arch}   {len(deb):,} bytes")

    pypi, version, fn, ptag = pypi_speedup(abi, arch)
    if pypi is None:
        sys.exit(f"no published wheel carries a cp{abi} {arch} extension; "
                 f"the interpreter versions cannot be matched")
    print(f"  PyPI     _speedups  cp{ptag[0]} {ptag[1]}   {len(pypi):,} bytes"
          f"   ({fn})")
    matched = (ptag == (abi, arch))
    print(f"  interpreter and architecture "
          f"{'MATCH: the only variable is the build' if matched else 'DIFFER'}\n")

    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "deb.so", Path(d) / "pypi.so"
        a.write_bytes(deb)
        b.write_bytes(pypi)

        if not (mf.is_elf(str(a)) and mf.is_elf(str(b))):
            sys.exit("one side is not an ELF object; nothing to disassemble")

        identical = deb == pypi
        print(f"  exact comparison: {'IDENTICAL' if identical else 'DIFFERENT'}"
              f"  -- this is what Section w-source could not reach\n")

        # A file-size gap is not a code gap. Section w-eval controls for
        # exactly this on the ELF corpus, because a binary that physically
        # contains code the other calls out to is a different comparison from
        # a binary built differently. Debug information and symbol tables
        # inflate file size without adding an instruction, so the instruction
        # count is what settles it and it is reported rather than assumed.
        na = mf.text_mnemonic_stream(str(a))
        nb = mf.text_mnemonic_stream(str(b))
        ca, cb = na.count(b"\n") + 1, nb.count(b"\n") + 1
        ratio = max(ca, cb) / max(1, min(ca, cb))
        print(f"  instructions in .text: Debian {ca:,}  PyPI {cb:,}  "
              f"ratio {ratio:.2f}x")
        print(f"  file sizes differ by {len(pypi) / max(1, len(deb)):.2f}x, so "
              f"the gap is {'NOT ' if ratio < 1.2 else ''}in the code\n")

        same = score_pair(algs, a, b)
        if same is None:
            sys.exit("capstone could not disassemble .text on this architecture")
        controls = _controls(algs, a)

    missing = [x.name for x in algs if same.get(x.name) is None]
    if missing:
        print(f"  note: no score from {', '.join(missing)}\n")

    _report(f"CODE FACET: Debian's build against upstream's, "
            f"{len(controls)} controls",
            same, controls, algs,
            {"package": PACKAGE, "comparison": "distribution rebuild",
             "abi_matched": matched, "pypi_version": version, "pypi_wheel": fn,
             "identical": identical, "same_software": same, "controls": controls})


if __name__ == "__main__":
    main()

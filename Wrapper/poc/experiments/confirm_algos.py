"""
confirm_algos.py
================
Confirmation run for the algorithm-selection section, scoped deliberately to
the compiled-vs-apt corpus only (Table tab:w-compiled). The purpose is not to
produce the chapter's final numbers but to establish three things before the
in-depth experiment is worth running:

  1. every chosen algorithm installs, runs, and returns a usable score;
  2. each one separates same-software pairs from unrelated controls, or
     demonstrably fails to, which is itself the finding for ssdeep;
  3. two cheap configuration variants (byte-encoded mnemonics, and TLSH's
     length-insensitive comparison) are measured rather than assumed.

Corpus: 10 packages compiled from upstream source vs the distribution's apt
build. Controls: every distinct-package pair among the apt builds, giving 45
unrelated pairs rather than the three used previously, so the separation claim
rests on a distribution and not on anecdote.

Usage:  python3 poc/confirm_algos.py [--csv results/confirm_algos.csv]
"""

import argparse
import hashlib
import itertools
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src" / "checks"))
import multi_facet_fuzzy as mf  # noqa: E402

# Set by main() from --corpus. Each corpus directory holds files named
# <package>__<variant> plus a versions.csv.
CORPUS = HERE.parents[1] / "poc" / "datasets" / "compiled_vs_apt"
VARIANTS = ("compiled", "apt")


# ---------------------------------------------------------------------------
# Input encodings for the code facet
# ---------------------------------------------------------------------------

def encode_ascii(mnemonics):
    """The chapter's current representation: mnemonics joined by newlines."""
    return "\n".join(mnemonics).encode()


def encode_bytes(mnemonics, table):
    """
    One byte per mnemonic. A mnemonic stream written as ASCII is long, highly
    repetitive and drawn from a small alphabet, which is the input condition a
    histogram-based digest handles least well. Mapping each mnemonic to a
    single byte removes the redundancy while preserving the sequence exactly.
    """
    return bytes(table.get(m, 0) for m in mnemonics)


def build_mnemonic_table(all_streams):
    vocab = sorted({m for s in all_streams for m in s})
    # 0 is reserved for "unseen", so the table starts at 1 and wraps at 256.
    return {m: (i % 255) + 1 for i, m in enumerate(vocab)}


# ---------------------------------------------------------------------------
# Algorithms
# ---------------------------------------------------------------------------

class Algo:
    """
    Algorithms are expressed as digest() plus compare() rather than a single
    score(), so each file is digested once per encoding instead of once per
    pair. With 10 same-software pairs and 45 controls that is 20 digests
    instead of 110, which matters because the n-gram fingerprints run to
    hundreds of thousands of instructions per binary.
    """
    name = "?"
    higher_is_alike = True
    note = ""

    def available(self):
        return False

    def digest(self, data: bytes):
        return data

    def compare(self, da, db):
        raise NotImplementedError

    def score(self, a: bytes, b: bytes):
        return self.compare(self.digest(a), self.digest(b))


class Ssdeep(Algo):
    name = "ssdeep"
    higher_is_alike = True

    def available(self):
        try:
            import ppdeep
            self.m = ppdeep
            self.note = "ppdeep (pure Python)"
            return True
        except ImportError:
            try:
                import ssdeep
                self.m = ssdeep
                self.note = "libfuzzy binding"
                return True
            except ImportError:
                return False

    def digest(self, data):
        return self.m.hash(data)

    def compare(self, da, db):
        return self.m.compare(da, db)


class Tlsh(Algo):
    name = "TLSH"
    higher_is_alike = False

    def available(self):
        try:
            import tlsh
            self.t = tlsh
            return True
        except ImportError:
            return False

    def digest(self, data):
        h = self.t.hash(data)
        return None if h in ("", "TNULL") else h

    def compare(self, da, db):
        return None if (da is None or db is None) else self.t.diff(da, db)


class TlshXlen(Tlsh):
    """
    TLSH with the length-difference term removed. The default comparison adds
    a penalty proportional to the difference in input size. A source build and
    a distribution build of the same package routinely differ in size by a
    factor of several, so part of the default distance measures packaging
    rather than code.
    """
    name = "TLSH/xlen"
    higher_is_alike = False

    def compare(self, da, db):
        return None if (da is None or db is None) else self.t.diffxlen(da, db)


class Lzjd(Algo):
    name = "LZJD"
    higher_is_alike = True

    def available(self):
        try:
            from pyLZJD import digest, sim
            self._digest, self._sim = digest, sim
            self.note = "pyLZJD reference (slow; do not report timings)"
            return True
        except Exception:
            return False

    def digest(self, data):
        return self._digest(data)

    def compare(self, da, db):
        return round(100 * self._sim(da, db), 1)


class NilsimsaAlgo(Algo):
    name = "Nilsimsa"
    higher_is_alike = True

    def available(self):
        try:
            from nilsimsa import Nilsimsa
            self._N = Nilsimsa
            return True
        except ImportError:
            return False

    def digest(self, data):
        return self._N(data)

    def compare(self, da, db):
        # compare() returns -128..128; rescale to 0..100 for readability.
        return round((da.compare(db.digest) + 128) * 100 / 256, 1)


class NGramFeatureHash(Algo):
    """
    n-gram feature hashing. THIS WORK, not a published algorithm.

    Provenance, stated in full because this method performs best and its
    results would otherwise be attributed to someone else's work:

      * The design follows the family of BitShred (Jang et al., CCS 2011) and
        nextGen-hash (Digital Investigation, 2019): take n-grams from the code
        section and feature-hash them into a fixed-size bit array used as the
        fingerprint.
      * It is NOT a reimplementation of either. The design was taken from
        secondary descriptions and has not been verified against the primary
        papers, and it departs from them in at least three ways: a vectorised
        polynomial hash with a splitmix64 finaliser replaces the per-gram
        digest, digests are compared by Jaccard over the bit arrays, and the
        n-grams are taken over the mnemonic stream rather than raw code bytes.
      * It should therefore be reported as a baseline implemented here,
        citing BitShred and nextGen-hash as the source of the approach, and
        NOT as an evaluation of nextGen-hash.

    Parameters follow the published family: 5-grams, 16 KiB fingerprint.
    """
    name = "ngram-fh"
    higher_is_alike = True
    NBITS = 16 * 1024 * 8      # 16 KiB fingerprint, as in the paper
    N = 5

    def available(self):
        try:
            import numpy as np
            self.np = np
            # Fixed odd 64-bit coefficients, one per n-gram position
            # vectorised polynomial hash with a xor-shift finaliser
            rng = np.random.default_rng(0x5DA)
            self.coef = (rng.integers(1, 2**63, size=self.N, dtype=np.uint64)
                         | np.uint64(1))
            self.note = "this work; see class docstring for provenance"
            return True
        except ImportError:
            return False

    def digest(self, data: bytes):
        np = self.np
        arr = np.frombuffer(data, dtype=np.uint8).astype(np.uint64)
        if arr.size < self.N:
            return np.zeros(self.NBITS, dtype=bool)
        m = arr.size - self.N + 1
        h = np.zeros(m, dtype=np.uint64)
        for k in range(self.N):
            h += arr[k:k + m] * self.coef[k]
        # splitmix64-style finaliser so low bits are well mixed
        h ^= h >> np.uint64(30); h *= np.uint64(0xBF58476D1CE4E5B9)
        h ^= h >> np.uint64(27); h *= np.uint64(0x94D049BB133111EB)
        h ^= h >> np.uint64(31)
        bits = np.zeros(self.NBITS, dtype=bool)
        bits[(h % np.uint64(self.NBITS)).astype(np.int64)] = True
        return bits

    def compare(self, da, db):
        np = self.np
        inter = int(np.count_nonzero(da & db))
        union = int(np.count_nonzero(da | db))
        return round(100 * inter / union, 1) if union else 0.0


class CliPair(Algo):
    """Wrapper for a CLI tool that scores two files."""
    cmd = None
    args = ()

    def available(self):
        from shutil import which
        if self.cmd is None or which(self.cmd) is None:
            return False
        self.note = "CLI"
        return True

    def digest(self, data):
        return data

    def compare(self, a, b):
        fa = fb = None
        try:
            with tempfile.NamedTemporaryFile(delete=False) as f:
                f.write(a); fa = f.name
            with tempfile.NamedTemporaryFile(delete=False) as f:
                f.write(b); fb = f.name
            out = subprocess.run([self.cmd, *self.args, fa, fb],
                                 capture_output=True, text=True, timeout=120).stdout
            for line in out.splitlines():
                parts = line.strip().split("|")
                if len(parts) >= 3:
                    try:
                        return int(parts[-1])
                    except ValueError:
                        pass
            return None
        finally:
            for p in (fa, fb):
                if p and os.path.exists(p):
                    os.unlink(p)


class Sdhash(CliPair):
    name = "sdhash"; higher_is_alike = True; cmd = "sdhash"; args = ("-t", "0")


class MrshV2(CliPair):
    name = "MRSH-v2"; higher_is_alike = True; cmd = "mrsh_v2"; args = ("-c",)


ALGORITHMS = [Ssdeep(), Tlsh(), TlshXlen(), Lzjd(), NilsimsaAlgo(),
              NGramFeatureHash(), Sdhash(), MrshV2()]


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------

def upstream_version(v):
    """
    Reduce a Debian version string to the upstream version it packages, so a
    source build can be compared against the distribution build on equal
    terms. Strips the epoch, the Debian revision, binNMU suffixes and the
    repackaging markers (.dfsg, +deb12uN, ~ubuntuN).
    """
    import re
    v = v.strip()
    v = re.sub(r"^\d+:", "", v)                        # epoch
    v = re.sub(r"[+~-](dfsg|deb|ubuntu|really)\S*$", "", v)
    v = re.sub(r"\.dfsg\S*$", "", v)
    v = re.sub(r"-\d+(\+b\d+)?$", "", v)               # revision / binNMU
    return v


# Upstream project grouping: labels sharing a group are the same project
# (e.g. zstd / libzstd) and are never paired as a control, since a project
# compared with itself is not an unrelated-software control.
PROJECT_GROUPS = [
    {"zstd", "libzstd"},
    {"sqlite3", "libsqlite3"},
    {"xz", "liblzma"},
    {"bzip2", "libbz2"},
    {"lz4", "liblz4"},
    {"zlib", "libz"},
    {"openssl", "libcrypto", "libssl"},
    {"curl", "libcurl"},
    {"gpg", "gnupg", "libgcrypt"},
    {"libpng", "libpng16"},
    {"pcre2", "libpcre2"},
]


def same_project(a, b):
    if a == b:
        return True
    for g in PROJECT_GROUPS:
        if a in g and b in g:
            return True
    return False


def needed_libs(path):
    """
    The DT_NEEDED shared libraries an ELF declares, read straight from the
    file so no external tool is required. Crude but sufficient: the .dynstr
    strings matching a soname pattern are collected. Used to flag pairs whose
    two sides link differently, which is a stronger source of divergence than
    either version or compiler.
    """
    import re
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    return sorted({m.decode() for m in
                   re.findall(rb"lib[A-Za-z0-9_+.-]+\.so(?:\.[0-9.]+)?", data)})


def load_linkage():
    """{(package, variant): [sonames]} for every file in the corpus."""
    out = {}
    for p in CORPUS.iterdir():
        if "__" not in p.name or p.name == "versions.csv" or not p.is_file():
            continue
        pkg, variant = p.name.split("__", 1)
        out[(pkg, variant)] = needed_libs(p)
    return out


def detect_variants():
    """
    Infer the two variant labels from the filenames, so the same harness runs
    on compiled/apt, debian/fedora or debian/ubuntu corpora without editing.
    """
    seen = {}
    for p in CORPUS.iterdir():
        if "__" in p.name and p.name != "versions.csv":
            seen[p.name.split("__", 1)[1]] = seen.get(p.name.split("__", 1)[1], 0) + 1
    if len(seen) < 2:
        return VARIANTS
    # the two most common suffixes
    return tuple(k for k, _ in sorted(seen.items(), key=lambda kv: -kv[1])[:2])


def load_versions():
    """
    {package: {variant: (raw, upstream)}} from the corpus versions.csv.
    Accepts either of the two column layouts used in poc/: the
    'binary,build,version' of compiled_vs_apt and the 'binary,distro,version'
    of bins/ and libs/.
    """
    import csv
    f = CORPUS / "versions.csv"
    if not f.is_file():
        return {}
    out = {}
    for r in csv.DictReader(f.open()):
        pkg = r.get("binary") or r.get("package")
        variant = r.get("build") or r.get("distro")
        if not pkg or not variant:
            continue
        out.setdefault(pkg, {})[variant] = (r["version"],
                                            upstream_version(r["version"]))
    return out


def load_corpus(variants):
    """Return {package: {variant: [mnemonics]}} for every complete pair."""
    if not CORPUS.is_dir():
        sys.exit(f"corpus not found: {CORPUS}")
    names = sorted({p.name.split("__")[0] for p in CORPUS.iterdir()
                    if "__" in p.name and p.name != "versions.csv"})
    out, failed = {}, []
    for n in names:
        pair = {}
        for v in variants:
            p = CORPUS / f"{n}__{v}"
            if not p.is_file():
                break
            s = mf.text_mnemonic_stream(str(p))
            if not s:
                failed.append(f"{n}__{v}")
                break
            pair[v] = s.decode().split("\n")
        if len(pair) == 2:
            out[n] = pair
    if failed:
        print(f"note: could not disassemble {len(failed)} file(s): "
              f"{', '.join(failed)}\n")
    return out


def summarise(same, ctrl, higher_is_alike):
    """
    Separation between the two populations. 'recognised' counts same-software
    pairs strictly more alike than EVERY control, i.e. the number classifiable
    at a threshold that admits no false positive.
    """
    if not same or not ctrl:
        return None, None, None
    if higher_is_alike:
        edge = max(ctrl)
        recog = sum(1 for s in same if s > edge)
    else:
        edge = min(ctrl)
        recog = sum(1 for s in same if s < edge)
    return recog, edge, recog == len(same)


def fmt(xs):
    if not xs:
        # keep the column widths of the populated case so the table stays aligned
        return f"{'-':>7} {'-':>8} {'-':>8}"
    return f"{min(xs):>7.1f} {statistics.median(xs):>8.1f} {max(xs):>8.1f}"


def main():
    global CORPUS
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="compiled_vs_apt",
                    help="corpus directory under poc/ (default compiled_vs_apt); "
                         "e.g. debian_vs_fedora, bins, libs")
    ap.add_argument("--csv", default=None, help="write per-pair scores here")
    ap.add_argument("--matched-only", action="store_true",
                    help="restrict the same-software population to pairs that "
                         "share an upstream version")
    args = ap.parse_args()

    CORPUS = Path(args.corpus)
    if not CORPUS.is_absolute() and not CORPUS.is_dir():
        CORPUS = HERE.parents[1] / "poc" / "datasets" / args.corpus

    if not CORPUS.is_dir():
        sys.exit(f"corpus directory does not exist: {CORPUS}\n"
                 f"Create it first, e.g. bash poc/extract_fedora.sh extract 40")

    variants = detect_variants()
    corpus = load_corpus(variants)
    pkgs = sorted(corpus)

    # An empty or near-empty corpus previously produced pages of empty tables,
    # which reads like a result rather than a missing input. Refuse instead.
    if len(pkgs) < 2:
        present = sorted(p.name for p in CORPUS.iterdir()
                         if p.is_file() and p.name != "versions.csv")
        msg = [f"corpus {CORPUS} has {len(pkgs)} usable pair(s); at least 2 are "
               f"needed to compare anything."]
        if not present:
            msg.append("The directory is empty. The extraction step did not "
                       "produce any binaries.")
            msg.append("Run the extractor first and check it reports pairs:")
            msg.append("  bash poc/extract_fedora.sh survey")
            msg.append("  bash poc/extract_fedora.sh extract <release>")
        else:
            msg.append(f"Files present: {', '.join(present[:12])}"
                       + (" ..." if len(present) > 12 else ""))
            msg.append("A pair needs BOTH sides, named <package>__<variant>, "
                       "and both must disassemble.")
        sys.exit("\n".join(msg))

    print(f"corpus: {CORPUS.name}  ({variants[0]} vs {variants[1]})")
    print(f"{len(pkgs)} pairs -> {', '.join(pkgs)}")

    # Version control. A pair whose two sides package different upstream
    # versions confounds build divergence with version divergence, so the
    # results are reported split on this rather than pooled.
    versions = load_versions()
    matched = set()
    va, vb = variants
    print(f"\n{'package':<12}{va:<20}{vb:<24}{'upstream'}")
    print("-" * 74)
    for n in pkgs:
        v = versions.get(n, {})
        a_raw, a_up = v.get(va, ("?", "?"))
        b_raw, b_up = v.get(vb, ("?", "?"))
        same = a_up == b_up and a_up != "?"
        if same:
            matched.add(n)
        verdict = (f"MATCHED {a_up}" if same
                   else f"differs  {a_up} vs {b_up}")
        print(f"{n:<12}{a_raw:<20}{b_raw:<24}{verdict}")
    print(f"\n{len(matched)}/{len(pkgs)} pairs share an upstream version: "
          f"{', '.join(sorted(matched)) or 'none'}")

    if args.matched_only:
        if not matched:
            sys.exit("--matched-only given but no pair shares an upstream version")
        dropped = [n for n in pkgs if n not in matched]
        pkgs = [n for n in pkgs if n in matched]
        corpus = {n: corpus[n] for n in pkgs}
        print(f"--matched-only: keeping {len(pkgs)}, dropping "
              f"{', '.join(dropped) or 'none'}")

    # Linkage, recorded because Section 'Controlling for version and linkage'
    # showed it dominates version as a source of divergence. A pair whose two
    # sides declare different shared-library dependencies may differ in what
    # code they contain at all, not merely in how it was built.
    link = load_linkage()
    if link:
        print(f"\n{'package':<12}{'linkage'}")
        print("-" * 74)
        for n in pkgs:
            la = set(link.get((n, va), []))
            lb = set(link.get((n, vb), []))
            if not la and not lb:
                continue
            only_a = sorted(la - lb)
            only_b = sorted(lb - la)
            if not only_a and not only_b:
                print(f"{n:<12}same NEEDED set ({len(la)} libs)")
            else:
                bits = []
                if only_a:
                    bits.append(f"{va} only: {', '.join(only_a)}")
                if only_b:
                    bits.append(f"{vb} only: {', '.join(only_b)}")
                print(f"{n:<12}MISMATCH  " + "; ".join(bits))

    table = build_mnemonic_table([v for p in corpus.values() for v in p.values()])
    print(f"mnemonic vocabulary: {len(table)} distinct instructions\n")

    encodings = {
        "ascii": lambda m: encode_ascii(m),
        "byte": lambda m: encode_bytes(m, table),
    }

    # va/vb are the two variant labels detected from the filenames. Controls
    # are drawn from one side only, so an unrelated pair differs in software
    # without also differing in build.
    va, vb = variants
    same_pairs = [(n, corpus[n][va], corpus[n][vb]) for n in pkgs]
    ctrl_combos = [(x, y) for x, y in itertools.combinations(pkgs, 2)
                   if not same_project(x, y)]
    excluded = [(x, y) for x, y in itertools.combinations(pkgs, 2)
                if same_project(x, y)]
    ctrl_pairs = [(f"{x} vs {y}", corpus[x][vb], corpus[y][vb])
                  for x, y in ctrl_combos]
    print(f"same-software pairs: {len(same_pairs)}   "
          f"unrelated controls: {len(ctrl_pairs)}")
    if excluded:
        print(f"excluded {len(excluded)} same-project pair(s) from the "
              f"controls: " + ", ".join(f"{x}/{y}" for x, y in excluded))
        print("  (a tool and the library of the same project are not "
              "unrelated software)")
    print()

    active = [a for a in ALGORITHMS if a.available()]
    skipped = [a.name for a in ALGORITHMS if not a.available()]
    print("running :", ", ".join(f"{a.name}{' (' + a.note + ')' if a.note else ''}"
                                 for a in active))
    if skipped:
        print("skipped :", ", ".join(skipped), "(not installed)")
    print()

    # keys identifying every distinct file in the corpus
    files = {}
    for n in pkgs:
        files[(n, va)] = corpus[n][va]
        files[(n, vb)] = corpus[n][vb]

    rows = []
    detail = {}          # (encoding, algo, package) -> score
    for enc_name, enc in encodings.items():
        print("=" * 78)
        print(f"ENCODING: {enc_name}")
        print("=" * 78)

        encoded = {k: enc(v) for k, v in files.items()}

        header = (f"{'algorithm':<11}{'dir':<6}"
                  f"{'same: min':>10}{'med':>9}{'max':>9}   "
                  f"{'ctrl: min':>10}{'med':>9}{'max':>9}   {'recog':>7}")
        print(header)
        print("-" * len(header))

        for algo in active:
            # one digest per file, reused across every pair
            dig = {k: algo.digest(v) for k, v in encoded.items()}

            same, ctrl = [], []
            for n in pkgs:
                s = algo.compare(dig[(n, va)], dig[(n, vb)])
                if s is not None:
                    same.append(s)
                    detail[(enc_name, algo.name, n)] = s
                    rows.append((enc_name, algo.name, "same", n, s))
            for x, y in ctrl_combos:
                s = algo.compare(dig[(x, vb)], dig[(y, vb)])
                if s is not None:
                    ctrl.append(s)
                    rows.append((enc_name, algo.name, "control", f"{x} vs {y}", s))

            recog, edge, clean = summarise(same, ctrl, algo.higher_is_alike)
            d = "hi=alike" if algo.higher_is_alike else "lo=alike"
            r = f"{recog}/{len(same)}" if recog is not None else "-"
            # split the same-software population on version match
            mv = [detail[(enc_name, algo.name, n)] for n in pkgs
                  if n in matched and (enc_name, algo.name, n) in detail]
            dv = [detail[(enc_name, algo.name, n)] for n in pkgs
                  if n not in matched and (enc_name, algo.name, n) in detail]
            lo = not algo.higher_is_alike
            mrec = sum(1 for x in mv if (x < edge if lo else x > edge)) if edge is not None else 0
            drec = sum(1 for x in dv if (x < edge if lo else x > edge)) if edge is not None else 0
            print(f"{algo.name:<11}{d:<6}{fmt(same)}   {fmt(ctrl)}   {r:>7}"
                  f"   [ver matched {mrec}/{len(mv)}, differs {drec}/{len(dv)}]")
        print()

    # Per-package detail, which is what the chapter's table needs.
    for enc_name in encodings:
        print("=" * 78)
        print(f"PER-PACKAGE DETAIL ({enc_name} encoding)")
        print("=" * 78)
        names = [a.name for a in active]
        print(f"{'package':<10}{'ver':<5}" + "".join(f"{n:>11}" for n in names))
        print("-" * (15 + 11 * len(names)))
        for n in pkgs:
            cells = []
            for algo in active:
                s = detail.get((enc_name, algo.name, n))
                cells.append("        n/a" if s is None else f"{s:>11.1f}")
            tag = "=" if n in matched else "!="
            print(f"{n:<10}{tag:<5}" + "".join(cells))
        print("  ver '=' means both sides package the same upstream version")
        print()

    if args.csv:
        out = Path(args.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w") as f:
            f.write("encoding,algorithm,population,pair,score\n")
            for r in rows:
                f.write(",".join(str(x) for x in r) + "\n")
        print(f"\nper-pair scores written to {out}")


if __name__ == "__main__":
    main()

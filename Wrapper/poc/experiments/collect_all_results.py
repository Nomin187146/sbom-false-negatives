"""
collect_all_results.py
======================
Compute every result in the study in one pass and write it to JSON, so the
spreadsheet, the report and the chapter tables all come from one source.

Produces:
  corpora        one record per same-software pair: versions, upstream match,
                 instruction counts, declared library dependencies
  code_pairs     one record per (corpus, package, encoding, algorithm) code score
  code_controls  the control-pair scores each threshold is derived from
  facets         code, strings and constants per pair, and which decided
  ablation       whole file vs raw .text vs mnemonics
  obfuscation    both facets as string literals are progressively rewritten

Nilsimsa is excluded by default: its pure-Python implementation takes tens of
minutes on the larger binaries. Pass --with-nilsimsa to include it.

Usage:  python3 poc/collect_all_results.py [--out results/all_results.json]
"""

import argparse
import hashlib
import itertools
import pickle
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src" / "checks"))
sys.path.insert(0, str(HERE))

import multi_facet_fuzzy as mf                       # noqa: E402
import confirm_algos as CA                           # noqa: E402
from string_obfuscation import obfuscate_rodata      # noqa: E402

CORPORA = [
    ("bins",             "debian",   "ubuntu", "Debian vs Ubuntu, command-line binaries"),
    ("libs",             "debian",   "ubuntu", "Debian vs Ubuntu, shared libraries"),
    ("debian_vs_fedora", "debian",   "fedora", "Debian trixie vs Fedora 41, version-matched"),
    ("compiled_vs_apt",  "compiled", "apt",    "Upstream source build vs distribution apt build"),
]


CACHE_DIR = HERE.parents[1] / "poc" / "results" / ".digest_cache"


def cached_digest(algo, data, cache):
    """
    Digests are cached on disk keyed by algorithm and content. ssdeep via
    ppdeep is pure Python and takes tens of seconds on the larger libraries,
    so without this a run that is interrupted has to start over.
    """
    # ngram-fh digests are large numpy arrays and it is fast anyway, so only
    # the slow algorithms with compact digests are cached.
    if algo.name not in ("ssdeep", "TLSH", "TLSH/xlen", "LZJD", "Nilsimsa"):
        return algo.digest(data)
    key = (algo.name, hashlib.sha1(data).hexdigest())
    if key in cache:
        return cache[key]
    val = algo.digest(data)
    cache[key] = val
    save_cache(cache)          # incrementally, so an interrupted run still progresses
    return val


def load_cache():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / "digests.pkl"
    if f.is_file():
        try:
            return pickle.loads(f.read_bytes())
        except Exception:
            return {}
    return {}


def save_cache(cache):
    # Write to a temporary file and rename, so a run killed mid-write leaves
    # the previous cache intact rather than a truncated one. The cache is
    # saved after every new digest, so an interrupted run is the normal case
    # rather than the exception.
    f = CACHE_DIR / "digests.pkl"
    tmp = CACHE_DIR / "digests.pkl.tmp"
    tmp.write_bytes(pickle.dumps(cache))
    tmp.replace(f)


def write_csv_tables(data, out_dir):
    """
    Write one CSV per table alongside the JSON. The JSON is the working format,
    because collection is resumable and needs to merge partial runs, but it is
    hard to read; these are the same rows in a form a spreadsheet or a diff can
    open. Regenerated on every run, so the two cannot drift apart.
    """
    import csv as _csv
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in sorted(data.items()):
        if not rows:
            continue
        cols = []
        for r in rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
        # Sort on whichever of these the table actually has, in this order,
        # so each file reads in the order the chapter discusses it. Numbers
        # sort as numbers: otherwise the obfuscation sweep reads 0, 0.5, 1,
        # 0.25, 0.75.
        keys = [k for k in ("corpus", "encoding", "representation", "algorithm",
                            "facet", "fraction_rewritten", "package")
                if k in cols]

        def sort_key(r):
            out = []
            for k in keys:
                v = r.get(k)
                out.append((0, float(v), "") if isinstance(v, (int, float))
                           and not isinstance(v, bool)
                           else (1, 0.0, str(v if v is not None else "")))
            return out

        f = out_dir / f"{name}.csv"
        with f.open("w", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in sorted(rows, key=sort_key):
                w.writerow({c: r.get(c, "") for c in cols})
        print(f"  {f.relative_to(out_dir.parent.parent)}  {len(rows)} rows, "
              f"{len(cols)} columns")


def cached_stream(path, cache):
    """
    Disassembly is repeated on every run of every phase, and on the larger
    libraries it dominates the runtime. Cache it against the file's size and
    modification time.
    """
    st = Path(path).stat()
    key = ("stream", str(path), st.st_size, int(st.st_mtime))
    if key in cache:
        return cache[key]
    val = mf.text_mnemonic_stream(str(path))
    cache[key] = val
    save_cache(cache)
    return val


def auc(same, ctrl, lower_is_alike):
    if not same or not ctrl:
        return None
    total = hits = 0
    for x in same:
        for y in ctrl:
            total += 1
            if x == y:
                hits += 0.5
            elif (x < y) if lower_is_alike else (x > y):
                hits += 1
    return round(hits / total, 4)


def load_versions(d):
    import csv
    f = d / "versions.csv"
    out = {}
    if not f.is_file():
        return out
    for r in csv.DictReader(f.open()):
        pkg = r.get("binary") or r.get("package")
        var = r.get("build") or r.get("distro")
        if pkg and var:
            out.setdefault(pkg, {})[var] = r["version"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="poc/results/all_results.json")
    ap.add_argument("--with-nilsimsa", action="store_true")
    ap.add_argument("--packages", default="",
                    help="comma-separated package subset, for splitting a slow "
                         "pass across several runs. Controls are still drawn "
                         "from the whole corpus, so thresholds are unaffected.")
    ap.add_argument("--algos", default="",
                    help="comma-separated algorithm names to run. ssdeep via "
                         "ppdeep is pure Python and dominates the runtime, so "
                         "it is usually run in its own pass.")
    ap.add_argument("--phase", default="all",
                    choices=["all","code","ablation","obfuscation"],
                    help="run one phase only. Background jobs do not survive "
                         "between shell calls here, so the work is split into "
                         "pieces that each finish quickly.")
    ap.add_argument("--fractions", default="0,0.25,0.5,0.75,1.0",
                    help="obfuscation sweep points; fewer is faster")
    ap.add_argument("--corpus", default="",
                    help="run one corpus only and merge into the existing JSON. "
                         "Collection is slow on the larger libraries, so it is "
                         "resumable rather than all-or-nothing.")
    args = ap.parse_args()

    out_path = HERE.parents[1] / args.out
    existing = {}
    if args.corpus and out_path.is_file():
        existing = json.loads(out_path.read_text())

    algos = [CA.Ssdeep(), CA.Tlsh(), CA.TlshXlen(), CA.Lzjd(), CA.NGramFeatureHash()]
    if args.with_nilsimsa:
        algos.insert(4, CA.NilsimsaAlgo())
    want = {x.strip().lower() for x in args.algos.split(',') if x.strip()}
    algos = [a for a in algos
             if a.available() and (not want or a.name.lower() in want)]
    print("algorithms:", ", ".join(a.name for a in algos))

    cache = load_cache()
    data = {"corpora": [], "code_pairs": [], "code_controls": [],
            "facets": [], "ablation": [], "obfuscation": [], "thresholds": []}

    todo = [c for c in CORPORA if (not args.corpus or c[0] == args.corpus)]
    for corpus, va, vb, desc in todo:
        d = HERE.parents[1] / "poc" / "datasets" / corpus
        if not d.is_dir():
            print(f"  {corpus}: missing, skipped")
            continue
        pkgs = sorted({p.name.split("__")[0] for p in d.iterdir()
                       if "__" in p.name and p.name != "versions.csv"
                       and (d / f"{p.name.split('__')[0]}__{va}").is_file()
                       and (d / f"{p.name.split('__')[0]}__{vb}").is_file()})
        vers = load_versions(d)
        print(f"\n{corpus}: {len(pkgs)} pairs")

        # ---- per-pair metadata -------------------------------------------
        mn, strs, cons = {}, {}, {}
        for n in pkgs:
            for v in (va, vb):
                p = d / f"{n}__{v}"
                s = cached_stream(p, cache)
                mn[(n, v)] = s.decode().split("\n") if s else None
                strs[(n, v)] = mf.extract_string_set(str(p))
                try:
                    cons[(n, v)] = mf.find_crypto_constants(str(p))
                except Exception:
                    cons[(n, v)] = None

        for n in pkgs:
            ra = vers.get(n, {}).get(va, "")
            rb = vers.get(n, {}).get(vb, "")
            ua, ub = CA.upstream_version(ra or "?"), CA.upstream_version(rb or "!")
            la = set(CA.needed_libs(d / f"{n}__{va}"))
            lb = set(CA.needed_libs(d / f"{n}__{vb}"))
            only_a, only_b = sorted(la - lb), sorted(lb - la)
            data["corpora"].append({
                "corpus": corpus, "description": desc, "package": n,
                "variant_a": va, "variant_b": vb,
                "version_a": ra, "version_b": rb,
                "upstream_a": ua, "upstream_b": ub,
                "version_match": (ua == ub and ua not in ("?", "")),
                "insn_a": len(mn[(n, va)]) if mn[(n, va)] else None,
                "insn_b": len(mn[(n, vb)]) if mn[(n, vb)] else None,
                "strings_a": len(strs[(n, va)]), "strings_b": len(strs[(n, vb)]),
                "linkage_match": not (only_a or only_b),
                "linkage_only_a": ", ".join(only_a), "linkage_only_b": ", ".join(only_b),
            })

        combos = [(x, y) for x, y in itertools.combinations(pkgs, 2)
                  if not CA.same_project(x, y)]
        dropped = [f"{x}/{y}" for x, y in itertools.combinations(pkgs, 2)
                   if CA.same_project(x, y)]

        table = CA.build_mnemonic_table([v for v in mn.values() if v])
        encodings = {"ascii": lambda m: CA.encode_ascii(m),
                     "byte": lambda m: CA.encode_bytes(m, table)}

        # ---- code facet, both encodings ----------------------------------
        for enc_name, enc in (encodings.items()
                              if args.phase in ("all", "code") else []):
            encoded = {k: enc(v) for k, v in mn.items() if v}
            for a in algos:
                dg = {k: cached_digest(a, v, cache) for k, v in encoded.items()}
                save_cache(cache)
                lo = not a.higher_is_alike
                ctrl = []
                for x, y in combos:
                    s = a.compare(dg[(x, vb)], dg[(y, vb)])
                    if s is not None:
                        ctrl.append(s)
                        data["code_controls"].append({
                            "corpus": corpus, "encoding": enc_name,
                            "algorithm": a.name, "pair": f"{x} vs {y}", "score": s})
                edge = (min(ctrl) if lo else max(ctrl)) if ctrl else None
                subset = ([x.strip() for x in args.packages.split(",") if x.strip()]
                          or pkgs)
                same = []
                for n in [q for q in pkgs if q in subset]:
                    s = a.compare(dg[(n, va)], dg[(n, vb)]) if (n, va) in dg else None
                    if s is not None:
                        same.append(s)
                    data["code_pairs"].append({
                        "corpus": corpus, "package": n, "encoding": enc_name,
                        "algorithm": a.name, "score": s,
                        "direction": "lower" if lo else "higher"})
                data["thresholds"].append({
                    "corpus": corpus, "encoding": enc_name, "algorithm": a.name,
                    "direction": "lower" if lo else "higher",
                    "threshold": edge, "n_controls": len(ctrl),
                    "n_same": len(same),
                    "auc": auc(same, ctrl, lo),
                    "same_min": min(same) if same else None,
                    "same_max": max(same) if same else None,
                    "ctrl_min": min(ctrl) if ctrl else None,
                    "ctrl_max": max(ctrl) if ctrl else None,
                    "same_project_excluded": ", ".join(dropped)})
            print(f"  {enc_name}: done")

        # ---- facets: code (ngram-fh, ascii), strings, constants ----------
        # the facet comparison always uses ngram-fh, whether or not it was
        # selected for the algorithm sweep
        ng = next((a for a in algos if a.name == "ngram-fh"), None)
        if ng is None:
            ng = CA.NGramFeatureHash(); ng.available()
        enc_a = {k: CA.encode_ascii(v) for k, v in mn.items() if v}
        dgn = {k: ng.digest(v) for k, v in enc_a.items()}
        t_code = max(ng.compare(dgn[(x, vb)], dgn[(y, vb)]) for x, y in combos)
        t_str = max(mf.set_overlap(strs[(x, vb)], strs[(y, vb)])["containment"]
                    for x, y in combos)
        for n in (pkgs if args.phase in ("all", "code") else []):
            cv = ng.compare(dgn[(n, va)], dgn[(n, vb)]) if (n, va) in dgn else None
            sv = mf.set_overlap(strs[(n, va)], strs[(n, vb)])["containment"]
            kv = (mf.set_overlap(cons[(n, va)], cons[(n, vb)])["containment"]
                  if cons[(n, va)] and cons[(n, vb)] else None)
            dec = []
            if cv is not None and cv > t_code:
                dec.append("code")
            if sv > t_str:
                dec.append("strings")
            data["facets"].append({
                "corpus": corpus, "package": n,
                "code_score": cv, "code_threshold": t_code,
                "strings_score": sv, "strings_threshold": t_str,
                "constants_score": kv,
                "decided_by": ", ".join(dec) or "NONE"})

        # ---- representation ablation --------------------------------------
        for rep in (("whole", "raw_text", "mnemonic")
                    if args.phase in ("all", "ablation") else ()):
            reps = {}
            ok = True
            for n in pkgs:
                for v in (va, vb):
                    p = d / f"{n}__{v}"
                    raw = p.read_bytes()
                    if rep == "whole":
                        reps[(n, v)] = raw
                    elif rep == "raw_text":
                        sec = mf.parse_sections(str(p))
                        if ".text" not in sec:
                            ok = False
                            break
                        o, sz = sec[".text"]
                        reps[(n, v)] = raw[o:o + sz]
                    else:
                        reps[(n, v)] = CA.encode_ascii(mn[(n, v)]) if mn[(n, v)] else None
            if not ok:
                continue
            for a in algos:
                dg = {k: cached_digest(a, v, cache) for k, v in reps.items() if v}
                lo = not a.higher_is_alike
                ctrl = [a.compare(dg[(x, vb)], dg[(y, vb)]) for x, y in combos]
                ctrl = [c for c in ctrl if c is not None]
                same = [a.compare(dg[(n, va)], dg[(n, vb)]) for n in pkgs
                        if (n, va) in dg]
                same = [s for s in same if s is not None]
                if not same or not ctrl:
                    continue
                edge = min(ctrl) if lo else max(ctrl)
                data["ablation"].append({
                    "corpus": corpus, "representation": rep, "algorithm": a.name,
                    "auc": auc(same, ctrl, lo),
                    "recognised": sum(1 for s in same
                                      if (s < edge if lo else s > edge)),
                    "n_same": len(same), "threshold": edge,
                    "direction": "lower" if lo else "higher"})
            print(f"  ablation {rep}: done")

        # ---- string obfuscation ------------------------------------------
        for frac in ([float(x) for x in args.fractions.split(",")]
                     if args.phase in ("all", "obfuscation") else []):
            rng = random.Random(0)
            s_ok = c_ok = 0
            s_min, c_min = 101, 101.0
            for n in pkgs:
                p = d / f"{n}__{va}"
                raw = p.read_bytes()
                secs = mf.parse_sections(str(p))
                mod = obfuscate_rodata(raw, secs, frac, rng)
                tmp = Path("/tmp/_collect_obf.bin")
                tmp.write_bytes(mod)
                sv = mf.set_overlap(mf.extract_string_set(str(tmp)),
                                    strs[(n, vb)])["containment"]
                s2 = mf.text_mnemonic_stream(str(tmp))
                cv = (ng.compare(ng.digest(CA.encode_ascii(s2.decode().split("\n"))),
                                 dgn[(n, vb)]) if s2 else None)
                s_min = min(s_min, sv)
                if sv > t_str:
                    s_ok += 1
                if cv is not None:
                    c_min = min(c_min, cv)
                    if cv > t_code:
                        c_ok += 1
            data["obfuscation"].append({
                "corpus": corpus, "fraction_rewritten": frac,
                "strings_recognised": s_ok, "code_recognised": c_ok,
                "n_pairs": len(pkgs),
                "strings_min": s_min, "code_min": round(c_min, 1),
                "strings_threshold": t_str, "code_threshold": round(t_code, 1)})
        print(f"  obfuscation: done")

    # merge: drop any previous rows for the corpora just recomputed, keep the rest
    # Replace only what this run recomputed. A run may cover one corpus, one
    # phase and one subset of algorithms, so the identity of a row is
    # (corpus, algorithm, representation) where those fields exist.
    def ident(r):
        return (r.get("corpus"), r.get("algorithm"), r.get("representation"),
                r.get("fraction_rewritten"))
    merged = {}
    for key in set(data) | set(existing):
        fresh = data.get(key, [])
        replaced = {ident(r) for r in fresh}
        kept = [r for r in existing.get(key, []) if ident(r) not in replaced]
        merged[key] = kept + fresh
    save_cache(cache)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(merged, indent=1, default=str))
    write_csv_tables(merged, out_path.parent / "tables")
    print(f"\nwritten: {out_path}")
    for k, v in merged.items():
        corp = sorted({r.get("corpus") for r in v})
        print(f"  {k:<15} {len(v):>5} rows   {corp}")


if __name__ == "__main__":
    main()

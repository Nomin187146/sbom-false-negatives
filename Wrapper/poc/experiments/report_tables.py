"""
report_tables.py
================
Print every table in the chapter from results/all_results_v2.json, as plain
text or as LaTeX ready to paste.

Nothing is computed here. collect_all_results.py does the measuring and writes
the JSON; this only formats it, so a table in the chapter can always be
regenerated from the stored data rather than transcribed by hand.

Tables:
  algorithms     the code facet across all datasets: AUC, recognised, threshold
  thresholds     the operating threshold per algorithm and dataset
  ablation       whole file vs raw .text vs mnemonics
  facets         code, strings and constants per pair
  obfuscation    both facets as string literals are rewritten
  datasets       every pair: versions, upstream match, instruction counts, libraries
  structure      what an ELF binary contains, as a share of file size
  scales         what each algorithm's score means: identical, random, and the
                 range unrelated pairs actually reach
  verify         recompute every AUC with scikit-learn and check it against
                 auc() and against the stored JSON

structure and scales read the binaries directly rather than the JSON, because
neither is a per-pair measurement. Everything else is formatting only.

Usage:
  python3 poc/report_tables.py                     everything, plain text
  python3 poc/report_tables.py algorithms          one table
  python3 poc/report_tables.py algorithms --latex  ready to paste
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ["bins", "libs", "debian_vs_fedora", "compiled_vs_apt"]
SHORT = {"bins": "Deb/Ubu bins", "libs": "Deb/Ubu libs",
         "debian_vs_fedora": "Deb/Fedora", "compiled_vs_apt": "source/apt"}
ALGOS = ["ngram-fh", "LZJD", "TLSH", "TLSH/xlen", "Nilsimsa", "ssdeep"]


def load(path):
    f = ROOT / path
    if not f.is_file():
        sys.exit(f"missing {f}; run poc/collect_all_results.py first")
    return json.loads(f.read_text())


def recognised(D, corpus, algo, encoding="ascii"):
    """Recount from the per-pair scores, so the table cannot drift from them."""
    t = next((x for x in D["thresholds"] if x["corpus"] == corpus
              and x["algorithm"] == algo and x["encoding"] == encoding), None)
    if t is None or t["threshold"] is None:
        return None, None, None
    lo = t["direction"] == "lower"
    scores = [p["score"] for p in D["code_pairs"]
              if p["corpus"] == corpus and p["algorithm"] == algo
              and p["encoding"] == encoding and p["score"] is not None]
    hits = sum(1 for v in scores
               if (v < t["threshold"] if lo else v > t["threshold"]))
    return hits, len(scores), t


def t_algorithms(D, latex, enc="ascii"):
    if latex:
        print(r"\begin{tabular}{ll" + "cc" * len(DATASETS) + "}")
        print(r"\toprule")
        print(" & " + " & ".join(
            r"& \multicolumn{2}{c}{\textbf{%s}}" % SHORT[c] for c in DATASETS
        ).replace("& &", "&", 1) + r" \\")
        print(r"\textbf{Algorithm} & \textbf{thr.} & "
              + " & ".join("AUC & rec." for _ in DATASETS) + r" \\")
        print(r"\midrule")
        for a in ALGOS:
            cells = []
            direction = ""
            for c in DATASETS:
                hits, n, t = recognised(D, c, a, enc)
                if t is None:
                    cells += ["--", "--"]
                    continue
                direction = t["direction"]
                cells += [f"{t['auc']:.3f}", f"{hits}/{n}"]
            print(f"{a:<11}& {direction:<7}& " + " & ".join(cells) + r" \\")
        print(r"\bottomrule")
        print(r"\end{tabular}")
        return

    print(f"CODE FACET, {enc} encoding")
    print(f"{'algorithm':<11}{'dir':<8}" + "".join(f"{SHORT[c]:>24}" for c in DATASETS))
    print("-" * (19 + 24 * len(DATASETS)))
    for a in ALGOS:
        row = f"{a:<11}"
        dirn = ""
        cells = []
        for c in DATASETS:
            hits, n, t = recognised(D, c, a, enc)
            if t is None:
                cells.append(f"{'--':>24}")
                continue
            dirn = t["direction"]
            cells.append(f"   {t['auc']:.3f} {hits:>2}/{n:<2} thr{t['threshold']:>7.1f}")
        print(row + f"{dirn:<8}" + "".join(cells))


def t_thresholds(D, latex):
    print("OPERATING THRESHOLD per algorithm and dataset (ascii encoding)")
    print(f"{'algorithm':<11}{'direction':<11}" + "".join(f"{SHORT[c]:>16}" for c in DATASETS))
    print("-" * (22 + 16 * len(DATASETS)))
    for a in ALGOS:
        cells, dirn = [], ""
        for c in DATASETS:
            t = next((x for x in D["thresholds"] if x["corpus"] == c
                      and x["algorithm"] == a and x["encoding"] == "ascii"), None)
            if t is None:
                cells.append(f"{'--':>16}")
            else:
                dirn = t["direction"]
                cells.append(f"{t['threshold']:>16.1f}")
        print(f"{a:<11}{dirn + '=alike':<11}" + "".join(cells))


def t_ablation(D, latex):
    reps = ["whole", "raw_text", "mnemonic"]
    pairs = [("compiled_vs_apt", "source vs apt"), ("debian_vs_fedora", "Debian vs Fedora")]
    if latex:
        print(r"\begin{tabular}{lccc|ccc}")
        print(r"\toprule")
        print(r"& \multicolumn{3}{c|}{\textbf{source vs apt}} & "
              r"\multicolumn{3}{c}{\textbf{Debian vs Fedora}} \\")
        print(r"\textbf{Algorithm} & whole file & \texttt{.text} & mnemonics"
              r" & whole file & \texttt{.text} & mnemonics \\")
        print(r"\midrule")
    for a in ALGOS:
        cells = []
        for c, _ in pairs:
            for r in reps:
                x = next((v for v in D["ablation"] if v["corpus"] == c
                          and v["algorithm"] == a and v["representation"] == r), None)
                cells.append(f"{x['auc']:.3f}" if x else "--")
        if latex:
            print(f"{a:<11}& " + " & ".join(cells) + r" \\")
        else:
            if a == ALGOS[0]:
                print("REPRESENTATION: whole file / raw .text / mnemonics")
                print(f"{'algorithm':<11}{'source vs apt':>26}{'Debian vs Fedora':>26}")
                print("-" * 63)
            print(f"{a:<11}" + "".join(f"{c:>9}" for c in cells[:3])
                  + "  " + "".join(f"{c:>9}" for c in cells[3:]))
    if latex:
        print(r"\bottomrule")
        print(r"\end{tabular}")


def t_facets(D, latex):
    print("FACETS per pair (code = ngram-fh over ascii mnemonics)")
    print(f"{'dataset':<18}{'package':<12}{'code':>8}{'thr':>8}{'strings':>9}{'thr':>6}"
          f"{'const':>7}   decided by")
    print("-" * 86)
    for f in D["facets"]:
        k = f"{f['constants_score']}" if f["constants_score"] is not None else "--"
        print(f"{f['corpus']:<18}{f['package']:<12}{f['code_score']:>8.1f}"
              f"{f['code_threshold']:>8.1f}{f['strings_score']:>9}"
              f"{f['strings_threshold']:>6}{k:>7}   {f['decided_by']}")


def t_obfuscation(D, latex):
    print("STRING OBFUSCATION: pairs recognised as literals are rewritten")
    print(f"{'dataset':<18}{'rewritten':>11}{'strings':>10}{'code':>9}{'n':>5}")
    print("-" * 53)
    for o in sorted(D["obfuscation"], key=lambda x: (x["corpus"], x["fraction_rewritten"])):
        print(f"{o['corpus']:<18}{o['fraction_rewritten']*100:>10.0f}%"
              f"{o['strings_recognised']:>10}{o['code_recognised']:>9}{o['n_pairs']:>5}")


def t_structure(D, latex):
    """Section sizes as a share of the file, for a small tool and a large library."""
    import sys as _s
    _s.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))
    import multi_facet_fuzzy as mf
    groups = [("\\texttt{.text}", [".text", ".plt", ".init", ".fini"]),
              ("\\texttt{.rodata}", [".rodata"]),
              ("symbol tables", [".dynstr", ".dynsym", ".strtab", ".symtab"]),
              ("\\texttt{.dynamic}", [".dynamic"]),
              ("writable data", [".data", ".data.rel.ro", ".got", ".got.plt"]),
              ("unwinding tables", [".eh_frame", ".eh_frame_hdr"]),
              ("relocations", [".rela.dyn", ".rela.plt"]),
              ("build metadata", [".comment", ".note.gnu.build-id",
                                  ".note.ABI-tag", ".note.gnu.property"])]
    files = [ROOT / "poc/datasets/debian_vs_fedora/gzip__debian",
             ROOT / "poc/datasets/libs/libcrypto__debian"]
    files = [f for f in files if f.is_file()]
    if not files:
        print("structure: sample binaries not found")
        return
    print("WHAT AN ELF BINARY CONTAINS (share of file size)")
    print(f"{'part':<20}" + "".join(f"{f.name.split('__')[0]:>14}" for f in files))
    print("-" * (20 + 14 * len(files)))
    for label, names in groups:
        cells = []
        for f in files:
            secs = mf.parse_sections(str(f))
            tot = f.stat().st_size
            sz = sum(secs.get(n, (0, 0))[1] for n in names)
            cells.append(f"{sz / tot:>13.1%}")
        print(f"{label.replace(chr(92)+'texttt{','').replace('}',''):<20}"
              + "".join(cells))


# The random floor is a measurement, so it has to be repeatable: fixed seed,
# averaged over several pairs rather than sampled once.
RANDOM_FLOOR_TRIALS = 10
RANDOM_FLOOR_SEED = 20250803


def t_verify(D, latex):
    """
    Cross-check auc() against scikit-learn on every stored result.

    The chapter prints the summation formula and claims the implementation
    agrees with the standard one. That claim should be reproducible rather
    than taken on trust, so this recomputes every AUC both ways. sklearn
    wants labels and scores with higher always meaning positive, so the
    lower-is-alike algorithms are negated before handing them over.
    """
    from sklearn.metrics import roc_auc_score
    import sklearn

    def ours(same, ctrl, lower):
        t = w = 0
        for x in same:
            for y in ctrl:
                t += 1
                w += 0.5 if x == y else (1 if ((x < y) if lower else (x > y)) else 0)
        return round(w / t, 4)

    print(f"AUC IMPLEMENTATION CHECK (scikit-learn {sklearn.__version__})")
    print(f"{'dataset':18}{'algorithm':11}{'enc':7}{'ours':>8}{'sklearn':>9}{'stored':>8}  ")
    print("-" * 68)
    worst = n = bad = 0
    for c in DATASETS:
        for a in ALGOS:
            for enc in ("ascii", "byte"):
                S = [p["score"] for p in D["code_pairs"]
                     if p["corpus"] == c and p["algorithm"] == a
                     and p["encoding"] == enc and p["score"] is not None]
                C = [p["score"] for p in D["code_controls"]
                     if p["corpus"] == c and p["algorithm"] == a
                     and p["encoding"] == enc and p["score"] is not None]
                t = next((x for x in D["thresholds"] if x["corpus"] == c
                          and x["algorithm"] == a and x["encoding"] == enc), None)
                if not S or not C or t is None:
                    continue
                lower = t["direction"] == "lower"
                m = ours(S, C, lower)
                y = [1] * len(S) + [0] * len(C)
                sc = [-v for v in S + C] if lower else S + C
                sk = round(roc_auc_score(y, sc), 4)
                n += 1
                worst = max(worst, abs(m - sk))
                if abs(m - sk) > 1e-9 or abs(m - t["auc"]) > 1e-9:
                    bad += 1
                    print(f"{c:18}{a:11}{enc:7}{m:>8}{sk:>9}{t['auc']:>8}  MISMATCH")
    print(f"\n{n} combinations checked, {bad} mismatches, "
          f"largest difference {worst}")
    if not bad:
        print("auc() agrees with sklearn.metrics.roc_auc_score and with the stored JSON.")


def t_scales(D, latex):
    """What a score means for each algorithm: identical, random, and observed."""
    import random, sys as _s
    _s.path.insert(0, str(ROOT / "wrapper" / "src" / "checks"))
    _s.path.insert(0, str(ROOT / "poc" / "experiments"))
    import multi_facet_fuzzy as mf
    import confirm_algos as CA
    sample = ROOT / "poc/datasets/debian_vs_fedora/gzip__debian"
    if not sample.is_file():
        print("scales: sample binary not found")
        return
    stream = mf.text_mnemonic_stream(str(sample))
    enc = CA.encode_ascii(stream.decode().split("\n"))

    # The random floor was previously one os.urandom pair, unseeded. A single
    # sample of a random variable is not a measurement: successive runs put
    # TLSH anywhere from 181 to 224, which is a 24% swing in a number the
    # chapter quotes. Average over several seeded pairs instead, so the figure
    # is stable and anyone re-running reproduces it exactly.
    rng_seed = random.Random(RANDOM_FLOOR_SEED)
    pairs = [(rng_seed.randbytes(len(enc)), rng_seed.randbytes(len(enc)))
             for _ in range(RANDOM_FLOOR_TRIALS)]

    meaning = {"ssdeep": "heuristic score from an edit distance, not a proportion",
               "TLSH": "unbounded distance; smaller means more alike",
               "TLSH/xlen": "as TLSH, without the length term",
               "Nilsimsa": "share of its 256 bits that agree",
               "LZJD": "share of retained hashes in common",
               "ngram-fh": "share of set bits in common",
               "nextGen-hash": "share of set bits in common"}
    print("WHAT A SCORE MEANS, PER ALGORITHM")
    print(f"{'algorithm':<12}{'identical':>11}{'random':>21}{'controls seen':>16}   meaning")
    print("-" * 109)
    for A in (CA.Ssdeep(), CA.Tlsh(), CA.TlshXlen(), CA.NilsimsaAlgo(),
              CA.Lzjd(), CA.NGramFeatureHash()):
        if not A.available():
            continue
        same = A.compare(A.digest(enc), A.digest(enc))
        floors = [A.compare(A.digest(a), A.digest(b)) for a, b in pairs]
        lo, hi = min(floors), max(floors)
        mean = sum(floors) / len(floors)
        rnd = f"{mean:.1f} ({lo:.1f}-{hi:.1f})"
        ctl = [c["score"] for c in D.get("code_controls", [])
               if c["algorithm"] == A.name and c["encoding"] == "ascii"]
        rng = f"{min(ctl):.0f} to {max(ctl):.0f}" if ctl else "-"
        print(f"{A.name:<12}{same:>11}{rnd:>21}{rng:>16}   {meaning.get(A.name,'')}")


def t_datasets(D, latex):
    print("EVERY PAIR: versions, upstream match, instruction counts, libraries")
    print(f"{'dataset':<18}{'package':<12}{'ver':<5}{'insn A':>9}{'insn B':>9}"
          f"{'ratio':>7}  libraries differing")
    print("-" * 100)
    for r in D["corpora"]:
        ratio = (max(r["insn_a"], r["insn_b"]) / min(r["insn_a"], r["insn_b"])
                 if r["insn_a"] and r["insn_b"] else 0)
        diff = " | ".join(x for x in (r["linkage_only_a"], r["linkage_only_b"]) if x)
        print(f"{r['corpus']:<18}{r['package']:<12}{'=' if r['version_match'] else '!=':<5}"
              f"{r['insn_a']:>9}{r['insn_b']:>9}{ratio:>7.1f}  {diff[:42]}")


TABLES = {"algorithms": t_algorithms, "thresholds": t_thresholds,
          "ablation": t_ablation, "facets": t_facets,
          "obfuscation": t_obfuscation, "datasets": t_datasets,
          "structure": t_structure, "scales": t_scales,
          "verify": t_verify}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("table", nargs="?", default="all", choices=["all"] + list(TABLES))
    ap.add_argument("--json", default="poc/results/all_results_v2.json")
    ap.add_argument("--latex", action="store_true")
    ap.add_argument("--encoding", default="ascii", choices=["ascii", "byte"])
    args = ap.parse_args()

    D = load(args.json)
    wanted = list(TABLES) if args.table == "all" else [args.table]
    for i, name in enumerate(wanted):
        if i:
            print("\n")
        if name == "algorithms":
            TABLES[name](D, args.latex, args.encoding)
        else:
            TABLES[name](D, args.latex)


if __name__ == "__main__":
    main()

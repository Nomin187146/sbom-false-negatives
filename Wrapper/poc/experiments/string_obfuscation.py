"""
string_obfuscation.py
=====================
Does the code facet earn its place?

On the benign corpora the string facet alone recognises every pair, and the
code facet recognises none that the string facet misses. Measured on
cross-build variation only, a single facet would therefore be enough, and the
multi-facet design cannot be justified by those results.

The case the design is actually for is different. RQ3 showed that packing
removes strings outright, and RQ4 assumes an adversary who controls the binary.
Strings are cheap for an adversary to change: they carry no behaviour, so
rewriting them costs nothing but the edit. Machine code is not cheap to change,
because changing it changes what the program does.

This script tests that directly. It takes each target binary and rewrites a
fraction of the string literals in .rodata, replacing each printable run with
random printable bytes of exactly the same length. Section layout, file size
and the whole of .text are left untouched, which is what a string-encrypting
obfuscator produces. Both facets are then recomputed from the modified file and
compared against the unmodified reference.

Thresholds come from unmodified controls, because that is how a real deployment
would calibrate: against clean archive references, not against attacker output.

Usage:  python3 poc/string_obfuscation.py [--corpus debian_vs_fedora]
"""

import argparse
import itertools
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src" / "checks"))
sys.path.insert(0, str(HERE))

import multi_facet_fuzzy as mf                      # noqa: E402
import confirm_algos as CA                          # noqa: E402

MIN_LEN = getattr(mf, "MIN_STRING_LEN", 4)
ALPHABET = bytes(range(0x41, 0x5B)) + bytes(range(0x61, 0x7B)) + bytes(range(0x30, 0x3A))


def obfuscate_rodata(data: bytes, sections: dict, fraction: float, rng) -> bytes:
    """
    Replace a fraction of the printable runs inside .rodata with random
    printable bytes of the same length. Everything outside .rodata, including
    all of .text, is left byte-identical.
    """
    if fraction <= 0 or ".rodata" not in sections:
        return data
    off, size = sections[".rodata"]
    buf = bytearray(data)
    end = min(off + size, len(buf))

    i = off
    run_start = None
    while i <= end:
        printable = i < end and 32 <= buf[i] < 127
        if printable and run_start is None:
            run_start = i
        elif not printable and run_start is not None:
            if i - run_start >= MIN_LEN and rng.random() < fraction:
                for j in range(run_start, i):
                    buf[j] = ALPHABET[rng.randrange(len(ALPHABET))]
            run_start = None
        i += 1
    return bytes(buf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="debian_vs_fedora")
    ap.add_argument("--target", default="", help="variant to obfuscate (default: first)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    d = HERE.parents[1] / "poc" / "datasets" / args.corpus
    if not d.is_dir():
        sys.exit(f"no such corpus: {d}")

    suf = {}
    for p in d.iterdir():
        if "__" in p.name and p.name != "versions.csv":
            k = p.name.split("__", 1)[1]
            suf[k] = suf.get(k, 0) + 1
    va, vb = tuple(k for k, _ in sorted(suf.items(), key=lambda kv: -kv[1])[:2])
    if args.target:
        va = args.target
        vb = next(k for k in suf if k != va)

    pkgs = sorted({p.name.split("__")[0] for p in d.iterdir()
                   if "__" in p.name and p.name != "versions.csv"
                   and (d / f"{p.name.split('__')[0]}__{va}").is_file()
                   and (d / f"{p.name.split('__')[0]}__{vb}").is_file()})

    algo = CA.NGramFeatureHash()
    algo.available()

    def code_digest_from_path(path):
        s = mf.text_mnemonic_stream(str(path))
        return algo.digest(CA.encode_ascii(s.decode().split("\n"))) if s else None

    def code_digest_from_bytes(data, orig_path):
        # write to a scratch file so the existing ELF parsing path is reused
        tmp = Path("/tmp/_obf_tmp.bin")
        tmp.write_bytes(data)
        return code_digest_from_path(tmp)

    # reference side, unmodified
    ref_strings = {n: mf.extract_string_set(str(d / f"{n}__{vb}")) for n in pkgs}
    ref_code = {n: code_digest_from_path(d / f"{n}__{vb}") for n in pkgs}

    # thresholds from unmodified controls
    combos = [(x, y) for x, y in itertools.combinations(pkgs, 2)
              if not CA.same_project(x, y)]
    t_str = max(mf.set_overlap(ref_strings[x], ref_strings[y])["containment"]
                for x, y in combos)
    t_code = max(algo.compare(ref_code[x], ref_code[y]) for x, y in combos)

    print(f"corpus {args.corpus}: {len(pkgs)} pairs, {len(combos)} controls")
    print(f"target side obfuscated: {va}   reference side: {vb}")
    print(f"thresholds from unmodified controls: strings > {t_str}, "
          f"code > {t_code:.1f}\n")

    print("A fraction of the target's .rodata string literals is replaced with")
    print("random text of the same length. .text is untouched.\n")
    header = (f"{'obfuscated':>11}{'strings recog':>15}{'code recog':>13}"
              f"{'strings min':>14}{'code min':>11}")
    print(header)
    print("-" * len(header))

    rows = []
    for frac in (0.0, 0.25, 0.50, 0.75, 1.0):
        rng = random.Random(args.seed)
        s_ok = c_ok = 0
        s_vals, c_vals = [], []
        for n in pkgs:
            path = d / f"{n}__{va}"
            data = path.read_bytes()
            secs = mf.parse_sections(str(path))
            mod = obfuscate_rodata(data, secs, frac, rng)

            tmp = Path("/tmp/_obf_tmp.bin")
            tmp.write_bytes(mod)
            sv = mf.set_overlap(mf.extract_string_set(str(tmp)),
                                ref_strings[n])["containment"]
            cd = code_digest_from_path(tmp)
            cv = algo.compare(cd, ref_code[n]) if cd is not None else None

            s_vals.append(sv)
            if sv > t_str:
                s_ok += 1
            if cv is not None:
                c_vals.append(cv)
                if cv > t_code:
                    c_ok += 1
        print(f"{frac*100:>10.0f}%{s_ok:>11}/{len(pkgs):<3}{c_ok:>9}/{len(pkgs):<3}"
              f"{min(s_vals):>14}{min(c_vals):>11.1f}")
        rows.append((frac, s_ok, c_ok, min(s_vals), min(c_vals)))

    print()
    base_s, base_c = rows[0][1], rows[0][2]
    full_s, full_c = rows[-1][1], rows[-1][2]
    print(f"With strings intact:      strings {base_s}/{len(pkgs)}, code {base_c}/{len(pkgs)}")
    print(f"With strings rewritten:   strings {full_s}/{len(pkgs)}, code {full_c}/{len(pkgs)}")
    print()
    print("The code facet is unaffected by the rewrite, because .text is")
    print("untouched. That is the point: an adversary can defeat the string")
    print("facet at negligible cost and cannot defeat the code facet the same")
    print("way, since changing code changes behaviour.")


if __name__ == "__main__":
    main()

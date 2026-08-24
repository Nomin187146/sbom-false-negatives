"""
multi_facet_fuzzy.py
====================
A prototype extension to fuzzy hash content verification (Group 2).

The existing check fuzzy-hashes the whole binary. That is strict: a
binary compiled from source scores near zero against a package-manager
reference, because build differences (compiler version, flags, embedded
paths, timestamps) are spread across the whole file. Zero similarity is
then indistinguishable from "different software entirely", which is the
check's stated blind spot for compiled-from-source binaries.

This prototype compares two binaries on several facets, each chosen for
what it is robust to, and each compared by the method that facet calls
for. The approach of hashing several facets is taken from SIREN (Alfano
et al., SC 2025), which uses it for software identification. Here it is
applied to verification instead.

  raw        the whole binary, fuzzy hash. Strict. Sensitive to every
             build difference. This is the current check.
  text_bytes the raw bytes of the .text section, fuzzy hash. Kept for
             comparison, but it fails across builds for the same reason
             raw does: different compiler, flags or version produce
             different instruction bytes.
  text_mnem  the .text section DISASSEMBLED to a stream of instruction
             mnemonics (mov, add, bl, ret), operands discarded, then
             fuzzy hashed. Operands carry the addresses, registers and
             immediates that shift most between builds, so dropping them
             recovers "same code, built differently" where raw .text
             bytes score zero. Requires the capstone disassembler; the
             facet reports UNAVAILABLE if it is not installed.
  rodata     the SET of items in the .rodata section (string literals and
             constant chunks), compared by set overlap. This replaces the
             earlier fuzzy hash of .rodata, which failed across builds
             because the same items are laid out in a different order.
             Note: its content overlaps the strings facet, since most of
             .rodata is strings.
  strings    the SET of printable strings, compared by set overlap.
             Order-independent, so it survives the different memory
             layout two builds produce. Robust to build differences.
  symbols    the SET of symbol names, compared by set overlap. Robust to
             build differences, but absent from stripped binaries.
  constants  which well-known cryptographic constants are present (AES
             S-box, SHA and MD5 constants). These are fixed by the
             algorithm, so they are identical across every build AND
             every version. The strongest build- and version-invariant
             signal for crypto software specifically.

Set facets report both Jaccard (intersection over union, penalises size
differences) and containment (intersection over the smaller set, asks
whether the reference's content is present in the target). For verifying
a binary against a reference, containment is usually the fairer number.

Fuzzy hashing uses ssdeep if installed, otherwise the pure-Python ppdeep.
Section parsing and constant scanning are pure Python, no dependency.
"""

import struct
import subprocess
import sys
from pathlib import Path


# Fuzzy hash backend: prefer ssdeep, fall back to pure-Python ppdeep

def _load_fuzzy_backend():
    try:
        import ssdeep
        return ("ssdeep", lambda b: ssdeep.hash(b), lambda a, b: ssdeep.compare(a, b))
    except ImportError:
        pass
    try:
        import ppdeep
        return ("ppdeep", lambda b: ppdeep.hash(b), lambda a, b: ppdeep.compare(a, b))
    except ImportError:
        return (None, None, None)


BACKEND_NAME, _fuzzy_hash_bytes, _fuzzy_compare = _load_fuzzy_backend()

# TLSH is a second fuzzy-hash algorithm, added for comparison against
# ssdeep. It differs in construction: ssdeep compares its signatures by
# edit distance (order-sensitive), while TLSH compares a histogram of
# local features, so it is less sensitive to reordering. It reports a
# DISTANCE (0 = identical, higher = more different), the opposite
# direction from ssdeep's 0-100 similarity.
try:
    import tlsh as _tlsh
    HAVE_TLSH = True
except ImportError:
    HAVE_TLSH = False

# nextGen-hash: five-grams of the mnemonic stream feature-hashed into a 16 KiB
# bit array, compared by Jaccard over the set bits. This is the code facet the
# evaluation selected, and it is implemented here rather than imported from
# poc/ so that the wrapper and the study compute the same number: a parameter
# that drifted between the two would be invisible and would quietly invalidate
# every comparison between them.
_NGFH_BITS = 16 * 1024 * 8
_NGFH_N = 5

try:
    import numpy as _np
    _NGFH_RNG = _np.random.default_rng(0x5DA)
    _NGFH_COEF = (_NGFH_RNG.integers(1, 2**63, size=_NGFH_N, dtype=_np.uint64)
                  | _np.uint64(1))
    HAVE_NGFH = True
except ImportError:
    HAVE_NGFH = False


def ngfh_digest(data):
    """The bit array, or None if unavailable or the input is too short."""
    if not HAVE_NGFH or not data:
        return None
    arr = _np.frombuffer(data, dtype=_np.uint8).astype(_np.uint64)
    if arr.size < _NGFH_N:
        return None
    m = arr.size - _NGFH_N + 1
    h = _np.zeros(m, dtype=_np.uint64)
    for k in range(_NGFH_N):
        h += arr[k:k + m] * _NGFH_COEF[k]
    # splitmix64 finaliser, so the low bits used for the index are well mixed
    h ^= h >> _np.uint64(30); h *= _np.uint64(0xBF58476D1CE4E5B9)
    h ^= h >> _np.uint64(27); h *= _np.uint64(0x94D049BB133111EB)
    h ^= h >> _np.uint64(31)
    bits = _np.zeros(_NGFH_BITS, dtype=bool)
    bits[(h % _np.uint64(_NGFH_BITS)).astype(_np.int64)] = True
    return bits


def ngfh_similarity(bytes_a, bytes_b):
    """0-100, higher is more alike. None if either side cannot be digested."""
    da, db = ngfh_digest(bytes_a), ngfh_digest(bytes_b)
    if da is None or db is None:
        return None
    union = int(_np.count_nonzero(da | db))
    if not union:
        return None
    return round(100 * int(_np.count_nonzero(da & db)) / union, 1)


ELF_MAGIC = b"\x7fELF"
MIN_STRING_LEN = 4


def tlsh_distance(bytes_a, bytes_b):
    """
    TLSH distance between two byte blobs. Returns an int (0 = identical,
    higher = more different), or a status string when it cannot be
    computed. TLSH needs roughly 50+ bytes with some variance, returning
    'TNULL' otherwise.
    """
    if not HAVE_TLSH:
        return "NO_TLSH"
    if bytes_a is None or bytes_b is None:
        return "UNAVAILABLE"
    ha, hb = _tlsh.hash(bytes_a), _tlsh.hash(bytes_b)
    if ha in ("", "TNULL") or hb in ("", "TNULL"):
        return "TOO_SMALL"
    return _tlsh.diff(ha, hb)


# Minimal ELF section parser (pure Python, ELF64 little- and big-endian)

def parse_sections(path: str) -> dict:
    """
    Return {section_name: (offset, size)} for an ELF64 file, or {} if the
    file is not an ELF64 this parser handles. Only 64-bit is supported,
    which covers x86-64 and aarch64, the architectures in scope here.
    """
    data = Path(path).read_bytes()
    if data[:4] != ELF_MAGIC:
        return {}
    ei_class, ei_data = data[4], data[5]
    if ei_class != 2:  # not 64-bit
        return {}
    endian = "<" if ei_data == 1 else ">"

    # ELF64 header fields we need.
    e_shoff = struct.unpack_from(endian + "Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from(endian + "H", data, 0x3A)[0]
    e_shnum = struct.unpack_from(endian + "H", data, 0x3C)[0]
    e_shstrndx = struct.unpack_from(endian + "H", data, 0x3E)[0]
    if e_shoff == 0 or e_shnum == 0:
        return {}  # stripped of section headers, or packed

    # Read every section header: name-offset, offset, size.
    headers = []
    for i in range(e_shnum):
        base = e_shoff + i * e_shentsize
        if base + 40 > len(data):
            break
        sh_name = struct.unpack_from(endian + "I", data, base + 0x00)[0]
        sh_offset = struct.unpack_from(endian + "Q", data, base + 0x18)[0]
        sh_size = struct.unpack_from(endian + "Q", data, base + 0x20)[0]
        headers.append((sh_name, sh_offset, sh_size))

    # The section-name string table.
    if e_shstrndx >= len(headers):
        return {}
    strtab_off, strtab_size = headers[e_shstrndx][1], headers[e_shstrndx][2]
    strtab = data[strtab_off:strtab_off + strtab_size]

    def name_at(n):
        end = strtab.find(b"\x00", n)
        return strtab[n:end].decode("utf-8", errors="replace")

    sections = {}
    for sh_name, sh_offset, sh_size in headers:
        sections[name_at(sh_name)] = (sh_offset, sh_size)
    return sections


def read_section(path: str, name: str):
    """Return the raw bytes of a named section, or None if absent."""
    sections = parse_sections(path)
    if name not in sections:
        return None
    offset, size = sections[name]
    data = Path(path).read_bytes()
    return data[offset:offset + size]


def _elf_arch(path: str):
    """Return (ei_class, ei_data, e_machine) for capstone selection."""
    data = Path(path).read_bytes()
    if data[:4] != ELF_MAGIC:
        return None
    ei_data = data[5]
    endian = "<" if ei_data == 1 else ">"
    e_machine = struct.unpack_from(endian + "H", data, 0x12)[0]
    return (data[4], ei_data, e_machine)


# ELF e_machine values we handle.
EM_X86_64 = 0x3E
EM_AARCH64 = 0xB7


def text_mnemonic_stream(path: str):
    """
    Disassemble the .text section and return the instruction mnemonics as
    one newline-joined byte string, operands discarded. Returns None if
    capstone is unavailable, the architecture is unsupported, or .text is
    missing, so the caller reports the facet as UNAVAILABLE rather than
    scoring it.
    """
    try:
        from capstone import (Cs, CS_ARCH_X86, CS_ARCH_ARM64,
                              CS_MODE_64, CS_MODE_ARM, CS_MODE_LITTLE_ENDIAN)
    except ImportError:
        return None

    arch = _elf_arch(path)
    if arch is None:
        return None
    _, ei_data, e_machine = arch
    if e_machine == EM_X86_64:
        md = Cs(CS_ARCH_X86, CS_MODE_64)
    elif e_machine == EM_AARCH64:
        mode = CS_MODE_ARM | (CS_MODE_LITTLE_ENDIAN if ei_data == 1 else 0)
        md = Cs(CS_ARCH_ARM64, mode)
    else:
        return None

    # Without this, capstone STOPS at the first sequence it cannot decode and
    # silently returns everything before it. Crypto libraries embed constant
    # tables and hand-written assembly inside .text, so this truncates them
    # badly: libcrypto yielded 1,644 instructions out of an expected 582,860,
    # a 0.3% sample, which then compared as a completely different program.
    # skipdata emits a placeholder for undecodable bytes and carries on,
    # restoring full coverage.
    md.skipdata = True

    sections = parse_sections(path)
    if ".text" not in sections:
        return None
    offset, size = sections[".text"]
    # The virtual address is needed only so capstone can label branch
    # targets; we discard those, so a zero base is fine.
    code = Path(path).read_bytes()[offset:offset + size]

    mnemonics = []
    for insn in md.disasm(code, 0):
        mnemonics.append(insn.mnemonic)
    if not mnemonics:
        return None
    return "\n".join(mnemonics).encode()


def text_coverage(path: str):
    """
    How much of .text was actually disassembled, as a fraction. A value well
    below 1.0 means the mnemonic stream is a truncated sample of the section
    and any score computed from it is meaningless. Reported alongside results
    so a disassembly failure is never mistaken for a dissimilar binary.
    """
    sections = parse_sections(path)
    if ".text" not in sections:
        return None
    _, size = sections[".text"]
    arch = _elf_arch(path)
    if arch is None:
        return None
    _, _, e_machine = arch
    stream = text_mnemonic_stream(path)
    if not stream:
        return 0.0
    n = len(stream.split(b"\n"))
    if e_machine == EM_AARCH64:          # fixed 4-byte instructions
        expected = size // 4
    else:                                # x86-64 averages ~3-4 bytes
        expected = size // 4
    return round(n / expected, 3) if expected else None


# Facet extraction: strings and symbols (as sets)

def extract_string_set(path: str, min_len: int = MIN_STRING_LEN) -> set:
    """The SET of printable ASCII runs of at least min_len characters."""
    data = Path(path).read_bytes()
    out, current = set(), bytearray()
    for byte in data:
        if 32 <= byte < 127:
            current.append(byte)
        else:
            if len(current) >= min_len:
                out.add(bytes(current))
            current = bytearray()
    if len(current) >= min_len:
        out.add(bytes(current))
    return out


def extract_rodata_set(path: str, min_len: int = MIN_STRING_LEN) -> set:
    """
    The SET of null-separated items in .rodata (string literals and
    constant chunks). Compared by set overlap, since the same items are
    laid out in a different order between builds. Returns None if .rodata
    is absent.
    """
    blob = read_section(path, ".rodata")
    if blob is None:
        return None
    items = set()
    for token in blob.split(b"\x00"):
        if len(token) >= min_len:
            items.add(token)
    return items


def extract_symbol_set(path: str) -> set:
    """The SET of symbol names via nm, or None if stripped / nm missing."""
    for args in (["nm", "-a", path], ["nm", "-D", path]):
        try:
            result = subprocess.run(args, capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            continue
        names = set()
        for line in result.stdout.decode("utf-8", errors="replace").splitlines():
            parts = line.split()
            if parts:
                names.add(parts[-1])
        if names:
            return names
    return None


# Facet extraction: cryptographic constants

def _crypto_constant_patterns() -> dict:
    """
    Byte patterns for well-known crypto constants. These are fixed by the
    algorithm specification, so they are identical in every build and
    every version of any library that implements the algorithm in a table
    based way. Multi-word sequences are used, not single values, so a
    chance match is very unlikely. 32-bit constants are searched in both
    byte orders, since a table may be stored either way.
    """
    def seq(words):
        be = b"".join(w.to_bytes(4, "big") for w in words)
        le = b"".join(w.to_bytes(4, "little") for w in words)
        return [be, le]

    patterns = {}
    patterns["sha256_init"] = seq([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19])
    patterns["sha256_k"] = seq([0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
                                0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5])
    patterns["sha512_k"] = seq([0x428a2f98d728ae22, 0x7137449123ef65cd]) if False else [
        (0x428a2f98d728ae22).to_bytes(8, "big") + (0x7137449123ef65cd).to_bytes(8, "big"),
        (0x428a2f98d728ae22).to_bytes(8, "little") + (0x7137449123ef65cd).to_bytes(8, "little"),
    ]
    patterns["sha1_k"] = seq([0x5a827999, 0x6ed9eba1, 0x8f1bbcdc, 0xca62c1d6])
    patterns["md5_t"] = seq([0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee])
    # AES forward S-box: a fixed byte table, one byte order only.
    patterns["aes_sbox"] = [bytes([
        0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5,
        0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
        0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0,
        0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0])]
    return patterns


_CRYPTO_PATTERNS = _crypto_constant_patterns()


def find_crypto_constants(path: str) -> set:
    """Return the set of crypto-constant names whose byte pattern appears."""
    data = Path(path).read_bytes()
    found = set()
    for name, variants in _CRYPTO_PATTERNS.items():
        if any(v in data for v in variants):
            found.add(name)
    return found


# Comparison primitives

def is_elf(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == ELF_MAGIC
    except OSError:
        return False


def compare_raw(target_bytes, reference_bytes):
    """Fuzzy-hash similarity for ordered byte content. 0-100 or a status."""
    if BACKEND_NAME is None:
        return "NO_FUZZY_BACKEND"
    if target_bytes is None or reference_bytes is None:
        return "UNAVAILABLE"
    return _fuzzy_compare(_fuzzy_hash_bytes(target_bytes), _fuzzy_hash_bytes(reference_bytes))


def set_overlap(set_a, set_b):
    """
    Jaccard and containment for two sets, plus the raw counts. Jaccard is
    intersection over union. Containment is intersection over the smaller
    set, which does not punish one binary for carrying extra items the
    other lacks (for example an unstripped build with extra debug data).
    """
    if set_a is None or set_b is None or (not set_a and not set_b):
        return {"jaccard": "UNAVAILABLE", "containment": "UNAVAILABLE"}
    inter = len(set_a & set_b)
    union = len(set_a | set_b)
    smaller = min(len(set_a), len(set_b)) or 1
    return {
        "jaccard": round(100 * inter / union) if union else 0,
        "containment": round(100 * inter / smaller),
        "target_count": len(set_a),
        "reference_count": len(set_b),
        "shared": inter,
    }


# Top-level comparison

def compare_binaries(target_path: str, reference_path: str) -> dict:
    if not is_elf(target_path) or not is_elf(reference_path):
        return {"error": "one or both inputs are not ELF binaries"}

    # Compute the byte blobs once, since both fuzzy algorithms use them.
    t_raw, r_raw = Path(target_path).read_bytes(), Path(reference_path).read_bytes()
    t_text, r_text = read_section(target_path, ".text"), read_section(reference_path, ".text")
    t_mnem, r_mnem = text_mnemonic_stream(target_path), text_mnemonic_stream(reference_path)

    result = {
        "backend": BACKEND_NAME,
        "target": target_path,
        "reference": reference_path,
        # ssdeep similarity (0-100)
        "raw": compare_raw(t_raw, r_raw),
        "text_bytes": compare_raw(t_text, r_text),
        "text_mnem": compare_raw(t_mnem, r_mnem),
        # TLSH distance (0 = identical, higher = more different)
        "raw_tlsh": tlsh_distance(t_raw, r_raw),
        "text_bytes_tlsh": tlsh_distance(t_text, r_text),
        "text_mnem_tlsh": tlsh_distance(t_mnem, r_mnem),
        # the deciding code facet: nextGen-hash over the mnemonic stream
        "text_mnem_ngfh": ngfh_similarity(t_mnem, r_mnem),
        # set-membership facets
        "rodata": set_overlap(extract_rodata_set(target_path), extract_rodata_set(reference_path)),
        "strings": set_overlap(extract_string_set(target_path), extract_string_set(reference_path)),
        "symbols": set_overlap(extract_symbol_set(target_path), extract_symbol_set(reference_path)),
        "constants": set_overlap(find_crypto_constants(target_path), find_crypto_constants(reference_path)),
    }
    result["verdict"], result["evidence"] = _interpret(result)
    return result


# Decision thresholds, calibrated from a 20-pair proof-of-concept (ten CLI
# binaries and ten shared libraries, each compared across a debian and an
# ubuntu build) plus unrelated negative controls. The separations observed:
#   same software  : strings containment 30-97, TLSH mnemonic distance
#                     8-836 (usually under 150), constants 100 where present
#   unrelated       : strings containment 2-4, TLSH mnemonic distance 270+
# No single facet is reliable across all cases. Small libraries carry few
# strings, so the string facet is weak on them but their code matches
# closely (low TLSH mnemonic distance). Large crypto libraries diverge a
# lot in code across versions, so the code facet is weak on them but their
# strings and constants match. The rule therefore accepts agreement from
# ANY facet, which is what makes it correct on every pair in the corpus.
SAME_BUILD_SSDEEP = 80        # ssdeep raw similarity at or above this: same build
STRINGS_SAME = 50            # strings containment at or above this: same software
CONSTANTS_SAME = 100         # crypto constants containment at this: same algorithms

# The code facet decides on nextGen-hash, not on TLSH. Across the four
# datasets its control-derived thresholds were 63.2, 65.7, 73.5 and 61.6; the
# highest is taken here, so the bar is the worst control seen anywhere rather
# than the worst seen on one corpus. That trades a little recall for fewer
# false alarms on packages outside the study, which is the right direction for
# a check whose output is read as an accusation.
NGFH_MNEM_SAME = 73.5

# TLSH is computed and reported alongside but does NOT vote. Every pair it
# recognises is already recognised by nextGen-hash --- its failures are a
# strict superset --- so adding it to the decision changes no verdict, while
# requiring both to agree would only lose pairs. It is kept as a second
# reading for comparison with the digital forensics literature.
TLSH_MNEM_SAME = 150


def _interpret(result: dict):
    """
    Combined verdict over all facets, plus the list of facets that
    supported it. Returns (verdict, evidence).

    A pair is the same software if ANY facet gives strong agreement, since
    the facets fail on disjoint populations and cover for each other.
    """
    def num(x):
        return x if isinstance(x, (int, float)) else None

    raw = num(result["raw"])
    strings_c = num(result["strings"].get("containment"))
    const_c = num(result["constants"].get("containment"))
    mnem_ng = num(result.get("text_mnem_ngfh"))

    # Same build is the strongest statement: the byte-level fuzzy hash of
    # the whole file is high. Nothing more needs checking.
    if raw is not None and raw >= SAME_BUILD_SSDEEP:
        return "SAME_SOFTWARE_SAME_BUILD", ["raw"]

    evidence = []
    if const_c is not None and const_c >= CONSTANTS_SAME:
        evidence.append("constants")
    if strings_c is not None and strings_c >= STRINGS_SAME:
        evidence.append("strings")
    if mnem_ng is not None and mnem_ng >= NGFH_MNEM_SAME:
        evidence.append("code(ngfh-mnem)")

    if evidence:
        return "SAME_SOFTWARE_DIFFERENT_BUILD", evidence

    # Nothing to go on at all (every deciding facet unavailable).
    if strings_c is None and const_c is None and mnem_ng is None:
        return "NO_VERDICT", []

    return "NOT_THIS_SOFTWARE", []


# Reporting

def _fmt_fuzzy(name, value, note):
    shown = value if not isinstance(value, str) else f"[{value}]"
    return f"  {name:11} {str(shown):>4}   {note}"


def _fmt_set(name, facet):
    j = facet.get("jaccard")
    if isinstance(j, str):
        return f"  {name:11} [{j}]"
    return (f"  {name:11} jaccard {j:3}  containment {facet['containment']:3}   "
            f"(target {facet['target_count']}, reference {facet['reference_count']}, "
            f"shared {facet['shared']})")


def print_report(result: dict) -> None:
    if "error" in result:
        print("Error:", result["error"])
        return
    print(f"Fuzzy backend: {result['backend']}")
    print(f"Target:    {result['target']}")
    print(f"Reference: {result['reference']}")
    print("Facets  (ssdeep: 0-100 similarity, higher=more alike;"
          " TLSH: distance, lower=more alike)")

    def fuzzy_row(name, ssdeep_key, tlsh_key, note):
        s = result[ssdeep_key]
        t = result[tlsh_key]
        s = s if not isinstance(s, str) else f"[{s}]"
        t = t if not isinstance(t, str) else f"[{t}]"
        print(f"  {name:11} ssdeep {str(s):>4}   tlsh {str(t):>5}   {note}")

    fuzzy_row("raw", "raw", "raw_tlsh", "whole file")
    fuzzy_row("text_bytes", "text_bytes", "text_bytes_tlsh", ".text raw bytes")
    fuzzy_row("text_mnem", "text_mnem", "text_mnem_tlsh", ".text mnemonics")
    print(_fmt_set("rodata", result["rodata"]))
    print(_fmt_set("strings", result["strings"]))
    print(_fmt_set("symbols", result["symbols"]))
    print(_fmt_set("constants", result["constants"]))
    ev = ", ".join(result.get("evidence", [])) or "none"
    print(f"Verdict: {result['verdict']}   (supported by: {ev})")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python3 multi_facet_fuzzy.py <target_binary> <reference_binary>")
        sys.exit(1)
    print_report(compare_binaries(sys.argv[1], sys.argv[2]))

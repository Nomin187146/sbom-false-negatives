"""
compare_binaries_direct.py
============================
Standalone utility: directly compares two local binary files via both
SHA256 (exact match) and ssdeep fuzzy hash (structural similarity).

Built specifically to test whether fuzzy hashing solves the
reproducibility problem this thesis found empirically: two genuinely
identical builds of the same source (same compiler, same flags) can
still produce different SHA256 hashes if the binary embeds build-path
information (confirmed for redis in RQ3). Cryptographic hashing treats
that as a total mismatch; fuzzy hashing should recognize the two
binaries as highly similar despite the localized difference.

Usage:
    python3 compare_binaries_direct.py <path_to_binary_1> <path_to_binary_2>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared_utils import sha256_of_file

sys.path.insert(0, str(Path(__file__).resolve().parent / "checks"))
from fuzzy_hash_baseline import compute_fuzzy_hash, compare_fuzzy_hashes


def main(path1: str, path2: str):
    print(f"Comparing:\n  1: {path1}\n  2: {path2}\n")

    sha1 = sha256_of_file(path1)
    sha2 = sha256_of_file(path2)
    print(f"SHA256 (1): {sha1}")
    print(f"SHA256 (2): {sha2}")
    print(f"SHA256 match: {sha1 == sha2}")
    print()

    h1 = compute_fuzzy_hash(path1)
    h2 = compute_fuzzy_hash(path2)
    if h1 is None or h2 is None:
        print("ssdeep is not installed — cannot compute fuzzy hash similarity.")
        return

    similarity = compare_fuzzy_hashes(h1, h2)
    print(f"Fuzzy hash (1): {h1}")
    print(f"Fuzzy hash (2): {h2}")
    print(f"Fuzzy hash similarity: {similarity}")
    print()

    if sha1 != sha2 and (similarity or 0) >= 70:
        print("RESULT: SHA256 differs but fuzzy hash similarity is high.")
        print("This confirms fuzzy hashing tolerates the kind of localized,")
        print("non-functional difference (e.g. an embedded build path) that")
        print("defeats exact cryptographic hashing.")
    elif sha1 == sha2:
        print("RESULT: Files are byte-identical (SHA256 match).")
    else:
        print("RESULT: Files differ meaningfully — low fuzzy hash similarity")
        print("despite matching filenames/versions. Worth investigating why.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python3 compare_binaries_direct.py <path_to_binary_1> <path_to_binary_2>")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])

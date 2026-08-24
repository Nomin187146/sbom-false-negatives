#!/usr/bin/env python3
"""
ghost_table.py
==============
Reproduce the metadata-false-positive table: the six fabricated records
injected into the ghost-combined image, and whether Syft reported each.

    docker build -f wrapper/images/injection/Dockerfile.ghost-combined \
                 -t ghost-combined wrapper/images/injection/
    syft ghost-combined -o json > /tmp/ghost.json
    python3 wrapper/eval/ghost_table.py /tmp/ghost.json

Accepts either a raw `syft -o json` file (artifacts[]) or the wrapper's
stored evaluation json (syft.components[]). The fabricated package's name is
matched by the "ghost-package" substring, so it works whether the image uses
the old (totally-fake-) or new (fake-) name.
"""

import json
import sys

if len(sys.argv) != 2:
    sys.exit("usage: python3 wrapper/eval/ghost_table.py <syft-or-evaluation.json>")

d = json.load(open(sys.argv[1]))
if "artifacts" in d:                        # raw `syft -o json`
    comps = [((a.get("name") or "").lower(), (a.get("type") or "").lower())
             for a in d["artifacts"]]
else:                                       # wrapper evaluation json
    comps = [((c.get("name") or "").lower(), (c.get("ecosystem") or "").lower())
             for c in (d.get("syft") or {}).get("components", [])]

TYPE = {"dpkg": "deb", "python": "python", "npm": "npm"}


def reported(name, ecos):
    want = TYPE[ecos]
    for cn, ce in comps:
        if want not in ce:
            continue
        if cn == name.lower() or ("ghost-package" in name and "ghost-package" in cn):
            return True
    return False


rows = [
    ("dpkg",   "Nonsense",     "fake-ghost-package 1.2.3-1", "fake-ghost-package", "dpkg"),
    ("dpkg",   "Real package", "openssl 1.1.1-fabricated",   "openssl",            "dpkg"),
    ("Python", "Nonsense",     "fake-ghost-package 1.2.3",   "fake-ghost-package", "python"),
    ("Python", "Real package", "flask 1.0.0",                "flask",              "python"),
    ("npm",    "Nonsense",     "fake-ghost-package",         "fake-ghost-package", "npm"),
    ("npm",    "Real package", "lodash",                     "lodash",             "npm"),
]

print(f"{'Store':7}{'Strategy':14}{'Fabricated record':28}Syft report")
print("-" * 62)
for store, strat, rec, name, ecos in rows:
    print(f"{store:7}{strat:14}{rec:28}{'Yes' if reported(name, ecos) else 'No'}")

# poc — the fuzzy hashing evaluation

Everything here produced something that appears in the chapter. Superseded and
exploratory code is in `_archive/`.

## The pipeline

Three stages, in order. Only the first is slow.

```
extract_*.sh  ->  binaries on disk  ->  collect_all_results.py  ->  all_results_v2.json
                                                                          |
                                          report_tables.py  <-------------+
                                          build_results_workbook.py  <----+
```

### 1. Building the datasets

Each script installs packages inside containers and copies the binaries out,
recording versions in a `versions.csv` beside them. Requires Docker.

| script | produces | what it varies |
|---|---|---|
| `extract_pairs.sh` | `bins/` — 10 pairs | Debian against Ubuntu, command-line tools |
| `extract_libs.sh` | `libs/` — 10 pairs | Debian against Ubuntu, shared libraries |
| `extract_fedora.sh` | `debian_vs_fedora/` — 15 pairs | Debian against Fedora, version-matched |
| `compiled_vs_apt.sh` | `compiled_vs_apt/` — 10 pairs | a source build against the distribution's |

`extract_fedora.sh` differs from the others: it queries both distributions for
the version each carries *before* installing anything and keeps only the
packages that agree, so the dataset is selected by version match rather than
audited for it afterwards.

```bash
bash poc/extract_fedora.sh auto      # survey the Debian x Fedora grid, extract the best
bash poc/extract_fedora.sh survey    # report the grid and stop
bash poc/extract_fedora.sh dry-run 41
```

### 2. Measuring

`collect_all_results.py` does all the measurement and writes
`results/all_results_v2.json`. Nothing else computes a score.

```bash
python3 poc/collect_all_results.py --out results/all_results_v2.json
```

It is resumable, because background jobs do not survive between shell calls in
some environments and ssdeep via `ppdeep` is slow on large inputs:

```bash
python3 poc/collect_all_results.py --corpus bins --phase code --algos TLSH,LZJD,ngram-fh
python3 poc/collect_all_results.py --corpus bins --phase code --algos ssdeep
python3 poc/collect_all_results.py --corpus bins --phase ablation
python3 poc/collect_all_results.py --corpus bins --phase obfuscation
python3 poc/collect_all_results.py --corpus bins --phase code --with-nilsimsa --algos Nilsimsa
```

Digests are cached in `results/.digest_cache/`, keyed by content, so an
interrupted run resumes rather than restarting. Delete that directory to force
a full recomputation.

Every run also writes the same rows as CSV, one file per table, to
`results/tables/`. The JSON stays the working format — collection is resumable
and has to merge partial runs back together, which needs the nesting — but it
is not readable. The CSVs are, and being text they diff between runs:

| file | one row per | rows |
|---|---|---|
| `corpora.csv` | same-software pair: versions, instruction and string counts, linkage | 45 |
| `code_pairs.csv` | corpus x package x encoding x algorithm code score | 540 |
| `code_controls.csv` | control pair each threshold is derived from | 2844 |
| `facets.csv` | pair, with code, strings and constants side by side | 45 |
| `ablation.csv` | corpus x representation x algorithm | 57 |
| `obfuscation.csv` | corpus x fraction of string literals rewritten | 16 |
| `thresholds.csv` | corpus x encoding x algorithm operating point | 48 |

They are regenerated on every write.

### 3. Reporting

`report_tables.py` formats the JSON into every table in the chapter. It computes
nothing, except `structure` and `scales`, which read the binaries directly
because neither is a per-pair measurement.

| chapter table | command |
|---|---|
| what an ELF binary contains | `report_tables.py structure` |
| the four datasets | `report_tables.py datasets` |
| representation comparison | `report_tables.py ablation` |
| the code facet across datasets | `report_tables.py algorithms` |
| operating thresholds | `report_tables.py thresholds` |
| the two deciding facets | `report_tables.py facets` |
| both facets under string rewriting | `report_tables.py obfuscation` |
| what a score means per algorithm | `report_tables.py scales` |

Add `--latex` for a paste-ready `tabular`.

`report_tables.py verify` prints no table. It recomputes every AUC with
`sklearn.metrics.roc_auc_score` and checks it against `auc()` and against the
stored JSON, so the chapter's claim that the two agree is reproducible rather
than asserted. 48 combinations, 0 mismatches, largest difference 0.

`build_results_workbook.py` writes the spreadsheet, one sheet per table plus the
per-pair scores and the controls every threshold derives from.

## Reproducing everything from scratch

Run from the repository root, not from `poc/`. Every path below is relative to
the root, and the scripts locate themselves, so `bash poc/extract_pairs.sh`
works from anywhere but the Python commands do not.

### Step 0 — prerequisites

Docker, and Python 3.9 or later with the packages under *Dependencies* below.
Only step 1 needs Docker; if `poc/bins/`, `poc/libs/`, `poc/debian_vs_fedora/`
and `poc/compiled_vs_apt/` already contain binaries and a `versions.csv`, skip
to step 2.

### Step 1 — build the four datasets

```bash
bash poc/extract_pairs.sh        # bins/              Debian vs Ubuntu, tools
bash poc/extract_libs.sh         # libs/              Debian vs Ubuntu, libraries
bash poc/extract_fedora.sh auto  # debian_vs_fedora/  surveys, then extracts
bash poc/compiled_vs_apt.sh      # compiled_vs_apt/   builds from source
```

`compiled_vs_apt.sh` is by far the slowest — it compiles ten projects from
source inside a container. The others pull packages and copy binaries out.

These are **not** reproducible byte-for-byte over time: they install whatever
version the distribution currently ships, so re-running later gives a different
and probably no longer version-matched dataset. The versions actually used are
recorded in each `versions.csv` and in `results/tables/corpora.csv`. Treat the
extracted binaries as the artefact to preserve, not the scripts' output as
something to regenerate.

`extract_fedora.sh auto` surveys the Debian-base x Fedora-release grid and picks
the combination yielding the most version-matched packages, then extracts only
those. Use `survey` to see the grid without extracting.

### Step 2 — measure

The whole study in one command:

```bash
python3 poc/collect_all_results.py --out results/all_results_v2.json --with-nilsimsa
```

This takes hours, mostly in `ppdeep` (pure-Python ssdeep) and Nilsimsa (also
pure Python) on the larger libraries. If your shell times out long commands,
split it — each piece merges into the existing JSON rather than overwriting it:

```bash
for c in bins libs debian_vs_fedora compiled_vs_apt; do
  python3 poc/collect_all_results.py --out results/all_results_v2.json --corpus $c --phase code   --algos TLSH,TLSH/xlen,LZJD,ngram-fh
  python3 poc/collect_all_results.py --out results/all_results_v2.json --corpus $c --phase code   --algos ssdeep
  python3 poc/collect_all_results.py --out results/all_results_v2.json --corpus $c --phase code   --algos Nilsimsa --with-nilsimsa
  python3 poc/collect_all_results.py --out results/all_results_v2.json --corpus $c --phase ablation
  python3 poc/collect_all_results.py --out results/all_results_v2.json --corpus $c --phase obfuscation --fractions 0,0.25,0.5,0.75,1.0
done
```

Order does not matter and the loop is safe to interrupt and restart: digests are
cached under `results/.digest_cache/` keyed by content, so a re-run recomputes
only what is missing.

Two cautions. `--out` must be given every time — the default is
`results/all_results.json`, without the `_v2`, and writing there silently
produces a second file that nothing reads. And `--corpus` merges by
(corpus, algorithm, representation, fraction), so re-running a phase replaces
those rows but leaves the rest; to start genuinely clean, delete the JSON and
`results/.digest_cache/` first.

### Step 3 — the tables

```bash
python3 poc/report_tables.py all                  # every table, plain text
python3 poc/report_tables.py algorithms --latex   # one table, paste-ready
```

### Step 4 — the workbook

```bash
python3 poc/build_results_workbook.py \
    --json results/all_results_v2.json \
    --out  results/fuzzy_hash_results_v2.xlsx
```

Both flags are required; the defaults point at the non-`_v2` names.

The workbook's cells are formulas, and `openpyxl` writes them without computed
values, so a reader that does not calculate on open shows blanks. Recalculate
once — opening it in Excel or LibreOffice and saving is enough, or headless:

```bash
soffice --headless --convert-to xlsx --outdir results/ results/fuzzy_hash_results_v2.xlsx
```

### Step 5 — check it

```bash
python3 poc/report_tables.py algorithms       # compare against the chapter
head -3 results/tables/corpora.csv            # versions the run actually used
```

The numbers in the chapter come from `results/all_results_v2.json` as committed.
If a fresh extraction gives different ones, the cause is almost always step 1
having picked up newer package versions — check `version_match` in
`results/tables/corpora.csv` before assuming a code change is responsible.

### Known gaps

- `obfuscation` was run at five fractions for `debian_vs_fedora` and
  `compiled_vs_apt` but only three (0, 0.5, 1.0) for `bins` and `libs`. Fill in
  with `--corpus bins --phase obfuscation --fractions 0.25,0.75`, and likewise
  for `libs`.
- The algorithm is named `ngram-fh` in the code and in the JSON and CSV output;
  the chapter calls it `nextGen-hash`, after Li et al. The rename was applied to
  the prose only.

## The other files

`confirm_algos.py` holds the algorithm implementations — ssdeep, TLSH,
TLSH/xlen, LZJD, Nilsimsa and nextGen-hash — behind a common `digest()` and
`compare()` interface, plus the version parsing, the linkage reader and the
same-project exclusion used to build controls. Everything imports it.

`string_obfuscation.py` runs the adversarial experiment on its own, and
`collect_all_results.py` imports its `obfuscate_rodata` for the same experiment
inside the main pipeline.

`upx_roundtrip.sh` belongs to RQ3 rather than to this chapter.

The facet extraction itself — disassembly, string sets, symbol sets, crypto
constants — lives in `../src/checks/multi_facet_fuzzy.py`, since the wrapper
uses it too.

## Dependencies

```bash
pip install ppdeep py-tlsh nilsimsa capstone numpy openpyxl
pip install cython scipy scikit-learn
pip install --no-build-isolation "git+https://github.com/EdwardRaff/pyLZJD#egg=pyLZJD"
```

`ppdeep` is a pure-Python ssdeep and is slow. `Ssdeep.available()` in
`confirm_algos.py` tries it *first* and only falls back to the C binding
(`pip install ssdeep`, needs libfuzzy), so installing the binding does not
speed anything up unless you also uninstall `ppdeep` or swap the order. All
ssdeep numbers in the results were produced by `ppdeep`.

## `_archive/`

Superseded, kept for provenance rather than use.

| file | why |
|---|---|
| `algo_compare.py` | the first algorithm harness; `confirm_algos.py` replaced it |
| `summarise_experiment.py` | replaced by `report_tables.py` |
| `representation_ablation.py` | the ablation now runs inside `collect_all_results.py`; this also has a `--both` mode that reports how much the result depends on which side supplies controls |
| `run_poc.py` | the original multi-facet runner, which produced `old_csv_results/` |
| `old_csv_results/` | its output, superseded by `results/all_results_v2.json` |
| `ssdeep_vs_tlsh.py`, `_union_check.py` | one-off checks |

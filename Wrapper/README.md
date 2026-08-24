# Wrapper

Code and data for the wrapper chapter. Two things live here, and they are
independent of each other:

**The wrapper** (`wrapper/src/`, `wrapper/eval/`, `wrapper/images/`) — a set of checks that run after
an SBOM scanner and revise what it reported. Validated on thirteen held-out
images.

**The fuzzy-hashing study** (`poc/`) — the measurements behind the content
verification method: which algorithm, which input form, which facets, and what
a similarity score can and cannot tell you.

Everything below regenerates from what is in this repository. Steps that need
Docker are marked; the rest run from the checked-in data.

---

## Requirements

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r poc/requirements.txt
```

Install into a virtual environment, never a base Anaconda install — `poc/requirements.txt`
pins numpy 2.2.6, which conflicts with numba and streamlit if installed globally.

On PATH for anything marked *needs Docker*: `docker`, `syft`, `grype`, `trivy`.

---

## Layout

```
wrapper/        the wrapper, and everything that validates it (a self-contained unit)
  src/            the wrapper itself
    orchestrator.py          runs every check, writes results/COMBINED_<tag>/report.json
    shared_utils.py          AptSession (fetches reference packages), container helpers
    compare_binaries_direct.py   compare two binaries by hand, for inspection
    run_full_suite.py        older all-checks driver, superseded by orchestrator.py
    checks/
      content_verification.py  the central check: fetch the archive's build, compare bytes
      multi_facet_fuzzy.py     the comparison engine — facets, algorithms, thresholds
      ghost_package_detector.py  records with nothing behind them
      version_crosscheck.py    ask a program its version, compare against the record
      runtime_introspection.py import an unnamed module in a sandbox and ask it
      binary_detection.py      packed binaries, every ELF regardless of attribution
      entrypoint_opacity.py    flags when the entrypoint will defeat the version check
      metadata_consistency.py  manifest against lockfile
      dpkg_crossref.py         files a package manager does not account for
      fuzzy_hash_baseline.py   single-hash baseline, kept for comparison
  eval/           validation apparatus (paths inside resolve relative to wrapper/)
    validation6.yaml         pre-registered expectations, eleven images
    validation7.yaml         pre-registered expectations, two metadata-deletion images
    ground_truth.yaml        the development corpus, used by score.py
    run_evaluation.py        build, scan and run the wrapper over a corpus
    score_validation.py      score a run against its pre-registered YAML
    score.py                 score the development corpus
    plot_validation.py       the tool-comparison matrix figure
    plot_content.py          the content-verification volume figure
  images/         one directory per purpose
    validation6/    the eleven pre-registered images  + build.sh
    validation7/    the two metadata-deletion images  + build.sh
    compiled-vs-apt/  ten source-build-vs-apt pairs (fuzzy-hashing study)
    comprehensive/, positive-control/, redis-repro/, injection/
                    the development corpus
  tests/          unit tests for the checks (python3 wrapper/tests/test_*.py)
  results/        wrapper outputs — evaluation/, validation_matrix, content_volume

poc/            the fuzzy-hashing study
  datasets/       one extractor script per corpus, plus the checked-in binaries
    extract_pairs.sh      Debian vs Ubuntu executables      -> datasets/bins/
    extract_libs.sh       Debian vs Ubuntu libraries        -> datasets/libs/
    extract_fedora.sh     Debian vs Fedora                  -> datasets/debian_vs_fedora/
    compiled_vs_apt.sh    source build vs apt               -> datasets/compiled_vs_apt/
    extract_versions.sh   three Debian suites + two Ubuntu  -> datasets/versions/
    build_source_ladder.sh   three upstream versions in one container -> datasets/source_ladder/
    build_source_targets.sh  the same versions recompiled at -O1      -> datasets/source_targets/
  experiments/    the analysis, all reading from datasets/
    confirm_algos.py      all six algorithms × three input forms
    collect_all_results.py  gather every score into one JSON
    report_tables.py      the chapter's tables, plain text or LaTeX
    ensemble_vote.py      does combining algorithms help? (it does not)
    plot_ensemble.py      the figure for that
    string_obfuscation.py rewrite string literals, rescore both facets
    symbol_facet.py       measure the symbol facet
    source_packages.py    PyPI and npm: exact test, then similarity
    extension_module.py   the compiled C extension inside a Python package
    version_ranking.py    can similarity name the version? (apt and -O1 targets)
    suite_distance.py     does the score track build distance?
    pyLZJD/               vendored, not on PyPI
  upx_roundtrip.sh      does `upx -d` return a byte-identical file? (RQ3)

thesis/         chapter source, bibliography, figures
```

---

## The wrapper

### Run it against one image

```bash
rm -rf wrapper/_scan && mkdir -p wrapper/_scan/rootfs
docker create --name tmp <image> && docker export tmp | tar -x -C wrapper/_scan/rootfs
docker rm tmp
syft <image> -o syft-json > wrapper/_scan/syft.json
python3 wrapper/src/orchestrator.py wrapper/_scan/rootfs <image> wrapper/_scan/syft.json <tag>
```

`wrapper/_scan/` is git-ignored scratch, cleared at the start of each run.
Writes `wrapper/results/COMBINED_<tag>/report.json`. *Needs Docker.* The runtime
version check and runtime introspection start containers from the image under
scan; do not point this at an image you do not trust without hardening
`run_container_command` in `wrapper/src/shared_utils.py` first.

### Reproduce the validation result

The corpora are held out from development, so build and score them without
touching `wrapper/src/`:

```bash
bash wrapper/images/validation6/build.sh                       # needs Docker
bash wrapper/images/validation7/build.sh                       # needs Docker
python3 wrapper/eval/run_evaluation.py --truth eval/validation6.yaml
python3 wrapper/eval/run_evaluation.py --truth eval/validation7.yaml
python3 wrapper/eval/score_validation.py --truth eval/validation6.yaml
python3 wrapper/eval/score_validation.py --truth eval/validation7.yaml
```

`run_evaluation.py` builds its own image tags — do not pass `--skip-build`
unless you have already built those exact tags. About an hour; almost all of it
is fetching reference packages.

---

## Which command produces which result

### Wrapper

| Result | Command | Reads | Writes |
|---|---|---|---|
| Content verification, 13 images (8,204 / 6,779 / 3 / 1,421) | `python3 wrapper/eval/score_validation.py --truth eval/validation6.yaml` | `wrapper/results/evaluation/v6-*.json` | stdout |
| Runtime introspection on unnamed packages | `python3 wrapper/eval/score_validation.py --truth eval/validation7.yaml` | `wrapper/results/evaluation/v7-*.json` | stdout |
| Tool-comparison matrix (figure) | `python3 wrapper/eval/plot_validation.py --latex` | `wrapper/results/evaluation/v6-*, v7-*` | `wrapper/results/validation_matrix.{png,pdf,tex}` |
| Content volume per image (figure) | `python3 wrapper/eval/plot_content.py` | same | `wrapper/results/content_volume.{png,pdf}` |
| Development-corpus findings | `python3 wrapper/eval/score.py` | `wrapper/results/evaluation/*.json`, `wrapper/eval/ground_truth.yaml` | `wrapper/results/evaluation_summary.json` |

### Fuzzy-hashing study

Datasets first (all *need Docker*, all write into `poc/datasets/`):

```bash
bash poc/datasets/extract_pairs.sh      # Debian vs Ubuntu executables   10 pairs
bash poc/datasets/extract_libs.sh       # Debian vs Ubuntu libraries     10 pairs
bash poc/datasets/extract_fedora.sh     # Debian vs Fedora               15 pairs
bash poc/datasets/compiled_vs_apt.sh    # source build vs apt            10 pairs
bash poc/datasets/extract_versions.sh   # 12 packages × 5 distributions
```

The extracted binaries are checked in. They are **not reproducible later** —
`apt` versions move, so re-running these scripts next year yields different
material and different numbers.

| Result | Command | Writes |
|---|---|---|
| Algorithms × input forms (AUC, recognised) | `python3 poc/experiments/confirm_algos.py --csv poc/results/confirm_algos.csv` | `poc/results/confirm_algos.csv` |
| Every score in one place | `python3 poc/experiments/collect_all_results.py` | `poc/results/all_results_v2.json` |
| The chapter's tables | `python3 poc/experiments/report_tables.py --latex` | `poc/results/tables/*.csv`, stdout |
| Algorithms fail on nested sets | `python3 poc/experiments/ensemble_vote.py` | stdout |
| — and its figure | `python3 poc/experiments/plot_ensemble.py` | `poc/results/ensemble_vote.{png,pdf}` |
| Both facets under string rewriting | `python3 poc/experiments/string_obfuscation.py` | `poc/results/string_obfuscation_*.log` |
| Symbol facet (38/45, adds nothing) | `python3 poc/experiments/symbol_facet.py --json poc/results/symbol_facet.json` | `poc/results/symbol_facet.json` |
| PyPI/npm: exact test then similarity | `python3 poc/experiments/source_packages.py fetch` then `compare`, then `report` | `poc/results/source_packages.json`, `poc/results/source_fuzzy.json` |
| The C extension inside `markupsafe` | `python3 poc/experiments/extension_module.py` *(needs Docker)* | `poc/results/extension_module.json` |
| Can similarity name the version? (apt vs -O1 targets, strings 11-12/12) | `bash poc/datasets/build_source_ladder.sh` then `bash poc/datasets/build_source_targets.sh` *(both need Docker)*, then `python3 poc/experiments/version_ranking.py` | `poc/results/version_ranking_targets.json` |
| Does the score track build distance? | `python3 poc/experiments/suite_distance.py` | `poc/results/suite_distance.json` |
| Facet separation (figure) | `python3 thesis/figures/make_figure.py` | `thesis/figures/facet_separation.{png,pdf}` |
| Does `upx -d` round-trip? | `bash poc/upx_roundtrip.sh` *(needs Docker)* | stdout |

Run all figures at once:

```bash
python3 wrapper/eval/plot_validation.py --latex
python3 wrapper/eval/plot_content.py
python3 poc/experiments/plot_ensemble.py
python3 thesis/figures/make_figure.py
```

---

## Results directory

The two studies write to two separate results directories.

**`wrapper/results/`** — the wrapper:

| Path | What |
|---|---|
| `evaluation/v6-*.json`, `v7-*.json` | the thirteen validation images, one file each |
| `evaluation/*.json` (others) | development corpus |
| `validation_matrix.*`, `content_volume.*` | the chapter figures |
| `validation_summary.json`, `evaluation_summary.json` | scored outputs |

**`poc/results/`** — the fuzzy-hashing study:

| Path | What |
|---|---|
| `all_results_v2.json` | every fuzzy-hash score, the input to the tables and figures |
| `confirm_algos.csv` | algorithm × input form × dataset |
| `tables/*.csv` | the numbers behind the chapter's tables |
| `source_packages.json`, `source_fuzzy.json` | PyPI and npm |
| `version_ranking_targets.json`, `suite_distance.json` | the version experiments |
| `ensemble_vote.{png,pdf}` | the ensemble figure |
| `experiment_report.md`, `experiment_summary.csv` | the algorithm-selection write-up and its data |

---


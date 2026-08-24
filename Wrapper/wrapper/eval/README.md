# Valuation

The claim needs a ground truth. 

## Running it

Needs Docker, `syft`, `trivy` and `grype` on PATH.

```bash
python3 eval/run_evaluation.py          # builds 6 images, pulls 7, scans all
python3 eval/score.py                   # prints the four tables
```

The first stage is slow — `comprehensive-test` compiles OpenSSL from source and
`redis-repro` compiles Redis. Expect an hour or two on a first run. It is
resumable by image:

```bash
python3 eval/run_evaluation.py --images redis-repro,ghost-combined
python3 eval/run_evaluation.py --clean-only --skip-build
python3 eval/run_evaluation.py --seeded-only --skip-build   # reuse built images
```

Collection and scoring are deliberately separate. `run_evaluation.py` records
what each tool said and makes no judgement; `score.py` decides who was right.
So the scoring can be rerun, argued with and changed without repeating hours of
container builds.

## The ground truth

`ground_truth.yaml` holds 45 seeded components across 6 images, every one
derived from the Dockerfile that builds it. What matters is each component's
`state`:

| state | what is true | what a scanner should do |
|---|---|---|
| `present-registered` | real files, package manager owns them | report it |
| `present-unregistered` | real files, installed outside any package manager | will miss it (RQ1) |
| `present-metadata-removed` | real files, record deleted afterwards | will miss it |
| `present-packed` | real files, UPX-packed | will miss it (RQ3) |
| `fabricated` | metadata only, nothing on disk | **must not** report it (RQ4) |
| `file-deleted` | record intact, file removed | reports a package that is gone |
| `version-spoofed` | real files, metadata claims a different version | reports the wrong version |

`wrapper_should` names the check expected to fire, so a check firing for the
wrong reason shows up rather than counting as a success.

## What the tables can and cannot claim

This is the part to be careful about in the write-up.

**Recall is over seeded components only.** A base image holds hundreds of
packages nobody listed, so there is no global recall figure and none is
claimed.

**Precision is over fabricated components only.** A scanner reporting something
absent from the manifest is almost always right — it found something real from
the base image. The only entries known to be wrong are the ones deliberately
invented, so those are the only ones counted against it.

**The wrapper surfaces, it does not identify.** For unregistered software it
reports that an unaccounted-for file is present; it does not name the package.
Say "surfaces N files the scan attributed to nothing", not "finds N more
packages" — the distinction will be made for you otherwise.

**Table 2 is the strongest result.** Fabricated entries are the one category
where a scanner is actively wrong rather than merely silent, so the wrapper
corrects it rather than supplementing it.

**Flags on clean images are classified, not counted.** On `node:20-slim` the
node binary genuinely is installed outside the package manager, so flagging it
is *correct*. `score.py` sorts flags into three buckets — known implementation
artefact, genuinely unregistered software, and needs-review — and only the
first is noise. The third must be classified by hand before any false-positive
rate is quoted.

## Output

```
results/evaluation/<image>.json      raw, per image, one file each
results/evaluation/_environment.json tool versions
results/evaluation_summary.json      the scored result behind the tables
```

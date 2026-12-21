# Randomancer update pipeline skeleton (v3)

Randomancer is a static client application; builds, challenge cards, local saves, and shareable build codes are handled entirely in the browser.

This pass remains intentionally **orchestration-only**.

It does **not** replace or rewrite the logic inside your existing helper scripts. Instead, it:

- shells out to the current helper scripts in a controlled order
- verifies that expected outputs exist
- snapshots artifact summaries and hashes before/after
- writes a structured report to `data/reports/update_runs/`
- prints a compact terminal summary
- optionally adds a **semantic stability** layer so the wrapper can distinguish byte-only drift from likely content drift

That keeps the boundary you called out intact:

> Given the same helper scripts, the same inputs, the same flags, and the same external conditions, this pipeline should produce the same enriched outputs because it is only coordinating the existing scripts.

## Files

- `data/helperScripts/update_app_data.py`
- `data/helperScripts/lib/pipeline_runner.py`
- `data/helperScripts/lib/pipeline_diff.py`
- `data/helperScripts/lib/__init__.py`

## Profiles

- `full-patch`
- `fast-local`
- `tags-only`
- `verify-only`
- `skills-only`
- `passives-only`
- `uniques-only`
- `keystones-only`

## Examples

```bash
python3 data/helperScripts/update_app_data.py --profile verify-only --fail-fast
python3 data/helperScripts/update_app_data.py --profile fast-local --fail-fast
python3 data/helperScripts/update_app_data.py --profile full-patch --poe-version 1.0.0c --fail-fast
python3 data/helperScripts/update_app_data.py --profile tags-only --strict
python3 data/helperScripts/update_app_data.py --profile skills-only --semantic-stability-check
```

Add `--resume` to reuse the existing uniques scrape when retrying a refresh for the same patch.

## Semantic stability mode

Use `--semantic-stability-check` when you want the report to classify changed artifacts as one of:

- `unchanged`
- `byte_changed_semantically_same`
- `semantic_changed`
- `artifact_presence_changed`

This is meant to answer questions like:

- “Did the helper just reorder arrays or object entries?”
- “Did the file hash change, but the semantic content stay effectively the same?”
- “Did something materially change in the enriched output?”

The implementation is still **reporting-only**:

- it computes a second normalized fingerprint for each tracked artifact
- it ignores row ordering at the artifact level for list-backed outputs
- it normalizes dictionary key order and scalar-list order when computing semantic hashes
- it does **not** rewrite any output files or modify helper behavior

In other words, this mode helps you interpret rerun drift. It does not change generation logic.

## Notes

- `enrich_skills.py` is treated as a no-argument script, matching the current uploaded version.
- `enrich_passives.py` still owns its own logic. The wrapper only forwards `--lang`, `--timeout`, and optionally `--disable-network`.
- `generate_keystone_tooltips.py` and `scrape_poe2db_uniques_min.py` are treated as network-backed steps and are skipped when `--disable-network` is provided.
- The report includes both raw SHA-256 hashes and semantic SHA-256 hashes for tracked artifacts.

Important caveat: semantic stability is intentionally conservative. It is designed to tell you when a raw byte hash changed **without obvious content drift**. It should not be treated as a formal proof that two files are identical in every meaningful way. Its job is to help separate likely ordering noise from likely real content changes.


## v4 hardening

- `generate_keystone_tooltips` is invoked with `--allow-fallback`.
- The pipeline now fails that step if `data/enriched/keystone_tooltips.json` is written but contains zero entries.
- Python 3.9 compatibility: removed `dataclass(slots=True)` usage in the wrapper modules.
# Build presentation assets

Build titles are composed from `randomancer_build_names.json`. Vocabulary is grouped by
ascendancy, normalized weapon, offense family, and exact-offense override. Keep words in
their grammatical role (`adjective`, `identity`, `noun`, `motif`, or `possessiveMotif`); templates
may use placeholders such as `{ascendancy.adjective}`, `{weapon.identity}`, and
`{offense.noun}`. A template is automatically skipped when any required role is absent.
Exact offense entries can declare `inherits` to layer specific words over a family. Add
`collisionKeys` to object-form terms when two choices should never appear together.

Complete build subtitles live under `build_flavor` in
`randomancer_flavor_manifest.json`. The configurable pool weights choose between sparse
`Ascendancy:family` combinations, ascendancy, exact/family offense, weapon, and class
pools. Every array item must be a finished sentence: subtitle selection never joins
fragments. New vocabulary, templates, Poison lines, or combination lines require only a
JSON edit; retain the documented role/pool names and valid JSON.

For an editorial review across rotating ascendancies, weapons, offense families, and
exact-offense overrides, run `node scripts/sample-build-names.mjs`. Pass a number to
change the sample size, for example `node scripts/sample-build-names.mjs 120`.

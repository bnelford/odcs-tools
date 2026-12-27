# ODCS change map (prototype)

[![Unofficial community project](https://img.shields.io/badge/unofficial-community%20project-c5f24a?labelColor=0a0a0b)](#unofficial)
[![Website](https://img.shields.io/website?url=https%3A%2F%2Fbnelford.github.io%2Fodcs-tools%2F&label=site)](https://bnelford.github.io/odcs-tools/)
[![Covers ODCS 2.2.1 to 3.2.0](https://img.shields.io/badge/ODCS-2.2.1%E2%80%933.2.0-3b6a00)](https://github.com/bitol-io/open-data-contract-standard)
[![Code: MIT](https://img.shields.io/badge/code-MIT-555)](LICENSE)
[![Docs: CC BY 4.0](https://img.shields.io/badge/docs-CC%20BY%204.0-555)](LICENSE-DOCS)
[![Last commit](https://img.shields.io/github/last-commit/bnelford/odcs-tools)](https://github.com/bnelford/odcs-tools/commits/main)
[![Open issues](https://img.shields.io/github/issues/bnelford/odcs-tools)](https://github.com/bnelford/odcs-tools/issues)

**Open the tool: https://bnelford.github.io/odcs-tools/**

Upgrade map, field history, and post-release changes for the
[Open Data Contract Standard](https://github.com/bitol-io/open-data-contract-standard), v2.2.1 to v3.2.0.

- [Upgrade map](https://bnelford.github.io/odcs-tools/#upgrade): what changed between any two versions, and which changes can fail an existing contract.
- [Field history](https://bnelford.github.io/odcs-tools/#history): every field, release by release, with its renames and rewording.
- [Changes after release](https://bnelford.github.io/odcs-tools/#silent): what changed in a version's schema file after that version shipped.

## Unofficial

A personal and community project by Beau Nelford. Not a Bitol or Linux Foundation publication. Where this and
the standard disagree, the standard is right.

## Run or rebuild

The site is GitHub Pages from the root of `main`, so a push to `main` updates it. The page has no build step:
you can also open `index.html` from a clone. To rebuild its data from a clone of the standard:

    python3 build_data.py --spec ../open-data-contract-standard            # standard library only
    python3 build_data.py --spec ../open-data-contract-standard --check    # exit 1 if stale
    python3 build_data.py --spec ../open-data-contract-standard --review   # pattern changes with no ruling
    python3 tests/test_against_validator.py --spec ../open-data-contract-standard   # needs jsonschema, pyyaml

## How it works

- Each release's JSON Schema is read from its git tag and flattened to paths as a contract author writes
  them (`schema[].properties[].primaryKey`), so a definition that only moved inside the schema is not a change.
  `servers[]{Postgres}.host` means `host` when the server is Postgres.
- Every pair of versions is compared directly. A field "can break" when a contract that used it may now fail:
  newly required, narrower type or values, removed or renamed where unknown fields are rejected.
- The test relabels ODCS's own example contracts for later releases, validates them, and checks that each
  failing contract has at least one error on a field the map flags. No v2.2.1 example validates at its own
  tag, so that release is untested.

## Judgment calls, in `curation.json`

- `renames`: v2 to v3 field matches, taken from the v3.0.0 changelog.
- `pattern_rulings`: whether a changed pattern got looser or stricter, each with its reason.

## When a new version ships

Add it to `versions` in `curation.json`, run with `--review`, rule on any pattern listed, then run the test.

## Limits

Reads the JSON Schema only; rules that live only in the text are not covered. ODCS says the text is the standard.

## Licenses

Code, scripts, and the HTML/JS page are [MIT](LICENSE). Written documentation is [CC BY 4.0](LICENSE-DOCS).
Field descriptions in `data/odcs.js` are quoted from ODCS, Copyright The Bitol Contributors,
[Apache License 2.0](LICENSE-ODCS). See [LICENSE-NOTES.md](LICENSE-NOTES.md).

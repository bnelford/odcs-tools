# ODCS change map (prototype)

Upgrade map, field history, and post-release changes for the
[Open Data Contract Standard](https://github.com/bitol-io/open-data-contract-standard), v2.2.1 to v3.2.0.
Unofficial. Where this and the standard disagree, the standard is right.

Open `index.html`; there is no build step for the page. To rebuild its data from a clone of the standard:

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

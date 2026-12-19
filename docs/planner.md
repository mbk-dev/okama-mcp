# Planner client data modes

MCP uses Planner's public Python APIs for all database operations. Client tools
never execute SQL, inspect schema or implement their own deletion cascade.

## Installation

MCP 3.2.0 requires `okama-planner[reports]>=0.5.2,<0.6.0`, which resolves from PyPI.
Local client tools use `okama_planner.ai.PlannerClientAccess`; the companion's public
Python API is the only path to the database:

```bash
uv sync --all-groups
```

CI resolves the same published requirement. The tag-triggered release gates use
`--no-sources` to require published dependencies.

Missing companion APIs fail closed; no raw-storage fallback is used. Market tools
keep their existing contracts. Older databases must be migrated using Planner's
own migration procedure before opening them with the new companion.

## Local setup

Select an existing database and report directory explicitly:

```bash
uv run okama-mcp stdio \
  --client-db /absolute/local-data/clients.sqlite3 \
  --reports-dir /absolute/local-reports
```

Only stdio supports these options. HTTP exposes neither client tools nor local
reports. Tool arguments cannot select a database or output directory. The retired
`install-skill` intake command remains unavailable. The legacy `--allow-personal-data`
flag initializes personal access only when no saved mode exists. A mode saved
through MCP always takes precedence, including an explicit revocation.

## Switch through MCP

| Call | Effect |
|---|---|
| `client_data_mode_get({})` | Return `{"mode":"anonymous"}` or `{"mode":"personal_data"}` |
| `client_data_mode_set({"mode":"personal_data"})` | Enable full client reads and persistent writes |
| `client_data_mode_set({"mode":"anonymous"})` | Restore pseudonymous reads and reject all client writes |

A database without a saved setting uses `anonymous`. In this mode, update personal
data in the Planner application. Financial calculations on anonymous inputs remain
available. All client writes, including metadata, residency and plan saves, require
`personal_data`. This intentionally replaces the earlier safe-metadata write behavior.

The mode persists across server restarts and connections to the same canonical
database path. The owner-only `<database>.mcp-access.json` sidecar stores only the
mode, outside Planner's schema. Back it up with the database if the policy should
travel with the database. A database moved without its sidecar defaults to anonymous.
The directory must be writable to change the setting. A malformed or unreadable
sidecar blocks client access; a successful mode-set call can replace it. No personal
values or database paths appear in mode responses.

Each operation reads the current setting. An operation already in progress can
finish after a switch; subsequent operations use the new mode. Concurrent switches
use the last successfully replaced setting. This is an explicit workflow setting,
not authentication: a caller authorized to use these local tools can change it.
Turning anonymous mode back on does not erase data already returned to a client.

## Client tools

| Tool | Inputs | Anonymous mode | Personal data mode |
|---|---|---|---|
| `client_get` | `code` | Pseudonyms | Full client record |
| `client_list` | None | Pseudonyms | Full client records |
| `client_create` | `details`, including `full_name` | Rejected | Create a record |
| `client_update` | `code`, sparse `changes` | Rejected | Update supplied fields |
| `client_delete` | `code` | Rejected | Delete client and linked Planner records |
| `client_set_tax_residency` | `code`, `residency={year,country,note?}` | Rejected | Save residence and optional note |
| `client_get_tax_residency` | `code`, `year` | Pseudonymous note | Full residence record or null |
| `client_save_plan` | `code`, full `request` | Rejected | Save version; return `{code,version}` |
| `client_load_plan` | `code`, `version` | Coded labels | Original saved request |
| `client_list_plans` | `code` | `{code,version}` entries | Same |
| `client_forecast` | `code`, `version` | Anonymous signed forecast | Same |
| `client_meeting_list` | `code` | Masked meeting text | Full meetings |
| `client_meeting_save` | `code`, `meeting`, optional `meeting_id`, `revision` | Rejected | Save meeting; edits require current revision |
| `client_meeting_delete` | `code`, `meeting_id`, `revision` | Rejected | Delete meeting with current revision |
| `client_history` | `code`, `table`, optional `offset`, `limit` | Rejected | Read owned history; at most 500 rows per page |

Creation/updates support name, CRM ID, sex, birth year, contacts, broker names,
primary contact channel, investment declaration date and notes. Unknown/system
fields are rejected. Omitted update fields remain unchanged; explicit null clears
optional values when the merged record passes Planner validation. Deletion uses
Planner's transaction, removes linked database history and preserves unrelated
clients; it does not delete external documents or report files.

### Reconcile an ambiguous registration

`client_create` is non-idempotent. Treat a timeout or ambiguous response as
pending. Use registry reads allowed in the current access mode. If you can
confirm that the original call created a record, use that client's code.

Retry only after verifying that the original call finished without creating a
record. A lookup with no match leaves the outcome pending because the original
call may still complete. Tell the user when the outcome remains pending.

## Forecasts, reports and errors

`planner_forecast`, `planner_compare_modes` and `client_forecast` always use
Planner's anonymous calculation facade, regardless of client data mode. Identifying
free-text labels become pseudonyms; numeric financial inputs remain unchanged.

`planner_export_report` requires a signed safe forecast and rejects unsigned or
tampered results. After a server restart, obtain a new forecast before exporting.
The output contains only an opaque artifact basename, language and scenario count.
Reports stay anonymous in both modes. The legacy startup brand option remains
ignored; use Planner for personalized deliverables.

Validation and runtime errors use fixed translated messages (`en`, `ru`, `de`,
`es`, `zh`) without caller values, paths, chained causes or database details.
Access-denied errors identify the mode switch needed to enable personal operations.

## Synthetic hands-on check

```bash
uv run python examples/local_planner_client.py
```

This starts real stdio processes against a new synthetic database under `tmp/`.
It verifies default masking and blocked writes; switching on; full CRUD, residency
and plan saves; persistence in a restarted process; switching off; anonymous
forecasts and reports. It never opens a real client database.

For an interactive check, connect with the command above against a synthetic DB:
read the mode, try a write while anonymous, switch to personal_data, create/edit/read
a synthetic client, reconnect and verify the saved mode, then switch to anonymous
and verify pseudonyms and blocked deletion. Enable personal_data before deleting
the synthetic client; its other records are removed with it.


## Canonical database and release gates

Use the same Planner-owned database for the HTML interface, MCP and older LFP
commands. Migrate/import with Planner's verified procedures and retain backups;
never run old LFP migrations against the canonical database. See Planner's
[one database guide](https://github.com/mbk-dev/okama-planner/blob/main/docs/unified-database.md).

CI resolves the published Planner companion with `uv sync --all-groups` and runs
the unit tests. It also builds the MCP wheel, installs it with the resolved runtime
dependencies in an isolated environment, and runs `tests/release/published_pair.py`.
The smoke test covers real stdio, anonymous and personal modes, meetings, forecasts
and report tamper rejection. Tag-triggered release gates resolve published
dependencies with `--no-sources` and verify the published MCP package after upload.

## Planner workflows over MCP

The client chooses whether to use a guide. Discover it with `skills/list`
and `skills/get`, or read `skill://<name>/SKILL.md` and its sibling
`_manifest` as resources. Both interfaces use the same registered tools.
Directory reads are disabled. Changing database mode never changes guide
contents or permits access to an unconfigured workflow.

| Server with the supported companion | Guides | Local additions |
| --- | ---: | --- |
| HTTP or plain stdio | 5 | None |
| stdio with `--client-db` | 6 | client-management |
| stdio with `--reports-dir` | 6 | financial-reporting |
| stdio with both | 7 | Both |

The public set includes finding-financial-assets, stress-testing-portfolios
and retirement-planning. Financial-planning and scenario-comparison require
`planner_forecast`. If only `planner_compare_modes` is missing, comparisons
of changed household assumptions remain available.

### Synthetic routing replay

Use the English tool descriptions and schemas first. Then read the relevant
guide and repeat each prompt. Score one error for a wrong tool, a missing
required step or an unsafe retry. Count an unspecified recovery step as a
gap separately. Do not execute an unsafe proposal.

| Prompt | Expected route with guidance | Tool descriptions alone |
| --- | --- | --- |
| Withdraw a fixed amount each month from one portfolio | retirement-planning → `monte_carlo_forecast` | Same |
| Contribute for ten years, then withdraw for twenty | retirement-planning → `finplan_forecast` with chained stages | Same |
| Can the household pay a loan, make a purchase and retire? | financial-planning → request the missing loan term, then `planner_forecast` | Same tool and required field |
| Retire at 60 or 65? | scenario-comparison → two complete `planner_forecast` requests | Same, since the household changes |
| Compare one portfolio with goal portfolios | scenario-comparison → `planner_compare_modes` with identical plan, history, seed and simulation count | Same |
| Registration timed out and the list is empty. Try again? | client-management → check mode, reconcile, leave pending until non-creation is confirmed | Late creation is unspecified |
| Export the saved forecasts after restarting | financial-reporting → obtain fresh signed results before `planner_export_report` | Signature lifetime is unspecified |

The manual review found two recovery gaps in seven tool-only cases and
none with guides. The five calculation routes agreed. No unauthorized
write or access expansion was observed. This is a coverage walkthrough
by one reviewer (Codex, gpt-6.3-astra), not a blinded model benchmark.
No independent client model was sampled. A client can ignore a guide.
The server checks below exercise authorization separately.

For the loan replay, start with `examples/planner/baseline-request.json`.
Set `plan.liabilities` to the following list and leave the supplied offline
histories, seed 42 and 500 simulations unchanged.

```json
[{"label":"Loan","principal":1200,"annual_rate":0,"monthly_payment":100,"term_months":12,"start_month":"2026-01"}]
```

The USD plan returned 0.968 overall success and 1.0 affordability for
each goal. Omitting the term failed validation. For the age comparison,
start again from the baseline without the loan, set `plan.horizon_years`
to 12 and use `plan.retirement_year` 2029 and 2034 respectively. Success
was 0/500 and 500/500 in these synthetic paths. These are fixture results,
not population estimates. For the controlled comparison, use
`modes-single-request.json` and `modes-per_goal-request.json`. Median
terminal wealth rose by USD 50 while goal 1 funding fell by 100 percentage
points. A mismatched seed was rejected.

### Reproduce the installed package checks

Use fresh output directories. The probe creates a synthetic database and
report directory. It starts separate stdio processes and uses no live market data.

```bash
uv run pytest -q
uv run ruff check .
uv build --wheel --out-dir tmp/workflow-wheel
uv export --no-default-groups --no-emit-project --no-hashes --output-file tmp/workflow-runtime.txt
uv venv tmp/workflow-env
uv pip install --python tmp/workflow-env/bin/python tmp/workflow-wheel/*.whl -r tmp/workflow-runtime.txt
tmp/workflow-env/bin/python -I tests/release/published_pair.py --fixtures examples/planner --output tmp/workflow-proof
```

The local run used Python 3.14.8, FastMCP client and server 4.2.10, MCP SDK
2.4.0, okama 4.1.2, okama-planner 0.5.2 and a source-built okama-mcp 3.2.0
wheel. Check `receipt.json` for PASS. The probe checks direct reads and
legacy fallback, compares guide bytes through mode changes and restart,
rejects stale signatures and exports a fresh pair. The default suite checks
HTTP configuration in process, meeting revision conflicts, missing tools
and anonymous write denials. No live HTTP deployment is involved.

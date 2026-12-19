# Planner skills implementation plan

Use superpowers:executing-plans for the [approved sequence](https://github.com/mbk-dev/okama-mcp/issues/50).

The goal is five discoverable workflows with identical MCP extension and resource access.
Use Python, FastMCP SkillCatalogProvider and the existing Planner tools. Resolve required
tool names after transport setup. Serve only the allowlisted SKILL.md bytes.

## Global constraints

Use synthetic records only. Preserve the existing three names, directoryRead=false,
and Planner authority. No release, deployment, personal intake or database migration.
Verify each wave before merging to main and starting its successor.

## Review focus

Check direct reads of hidden manifests, optional companion absence, missing comparison
support, mode changes across connections and invalid signatures after a restart.

### Task 1: Capability catalog (#51)

- [x] Exercise HTTP and four stdio configurations in tests/test_workflow_skills.py.
  Use fixture requirements to expose stale registration before local setup.
- [x] Run uv run pytest -q tests/test_workflow_skills.py and verify the visibility mismatch.
- [x] Filter the packaged allowlist in src/okama_mcp/server.py using registered tools.
- [x] Verify lookup, hashes and legacy reads including rejected URIs. Run uv run pytest -q
  and uv run ruff check . before committing.

### Task 2: Household and retirement (#52)

- [x] Extend the catalog test to expect financial-planning only with planner_forecast.
- [x] Add financial-planning and update retirement-planning under src/okama_mcp/workflows.
  Replay single regime, stages, debt and missing inputs against docs/planner.md.
- [x] Verify the catalog and offline sample history, then commit.

### Task 3: Comparisons (#53)

- [x] Expect scenario-comparison with planner_forecast even without planner_compare_modes.
- [x] Add its workflow and replay age 60 vs 65 and matched portfolio modes.
- [x] Check refusal of uncontrolled comparisons and commit.

### Task 4: Local guides (#54)

- [ ] Replace fixture requirements with client-management and financial-reporting in the matrix.
- [ ] Add the guides for client_data_mode_get and planner_export_report independently.
- [ ] Verify anonymous denials, revision conflicts and signed pairs with synthetic examples and commit.

### Task 5: Installed package (#55)

- [ ] Exercise the installed wheel with tests/release and synthetic fixtures in examples/planner.
- [ ] Verify counts of 5/6/6/7, restart, access and signature boundaries.
- [ ] Record versions, route outcomes and limitations in docs/planner.md.
- [ ] Run uv run pytest -q and uv run ruff check . and verify the wheel smoke test before delivery.

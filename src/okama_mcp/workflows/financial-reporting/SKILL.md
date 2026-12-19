---
name: financial-reporting
description: Use when a user wants an anonymous Excel workbook for one or two Planner forecasts on a local server.
---

# Export an anonymous workbook

Check for `planner_export_report` on local stdio. A reports directory is
required. Client tools and mode changes are unnecessary. If unavailable,
provide a text summary or refer to Planner. Personalized documents and
branding belong in the Planner application.

1. Use one or two complete anonymous requests with compatible horizons and
   currency. Obtain each signed result from `planner_forecast` on this
   server. Keep each exact request paired with its unmodified result,
   including `privacy_proof`. Never copy a signature between scenarios.
2. Build `report.scenarios` with `label`, `request` and `result` for each
   pair. Use neutral labels. Set `report.filename` to a simple new basename
   such as `comparison.xlsx` and `report.language` to a supported language.
   Omit paths, client identifiers, contacts, branding and personal labels.
3. Call `planner_export_report` with the report. Return the opaque
   `filename`, language and scenario count from the response. The requested
   name is not the saved name. Do not infer a path or claim a download.

**Example.** For a baseline and delayed purchase, use labels “A” and “B”
with their respective forecasts. After a restart, recalculate both with
the original inputs before export. For a missing, stale or modified result,
obtain a fresh signed forecast. If that is impossible, stop at a summary.
Never repair a rejected signature or increase access to resolve an error.

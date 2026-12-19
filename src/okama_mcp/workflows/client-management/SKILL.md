---
name: client-management
description: Use when a local Planner user asks about saved clients, access mode, meetings, tax residency, history or versioned plans.
---

# Work with a local Planner client

Use only the configured stdio tools. If a required tool is absent, direct
the user to Planner. Never access storage directly. Guide visibility grants
no permission. Planner enforces access on each operation.

## Check access first

Call `client_data_mode_get` before client work and recheck before sensitive
actions. If mode is unknown, stop. In `anonymous`, use pseudonymous reads
only. All client writes and `client_history` require `personal_data`.
On denial stop the operation, explain the restriction and offer Planner.
Never switch to overcome a denial.

Only a separate explicit request to change mode warrants
`client_data_mode_set`. Explain that this affects the database across
connections and restarts. Verify the result with a fresh read. An instruction
to save a record does not authorize a mode change. Returning to anonymous
cannot retract previously disclosed data.

| Task | Procedure |
| --- | --- |
| Identify | Use `client_list` and `client_get`. Resolve ambiguity by code without inferring identity from a pseudonym. |
| Change | Use `client_create` with approved details or `client_update` with sparse changes. Confirm the exact code and linked record loss before `client_delete`. |
| Residency | Read `client_get_tax_residency` by code and year. Save confirmed details with `client_set_tax_residency`. |
| Plan | Use `client_list_plans` and `client_load_plan` by code and version. Send a complete request to `client_save_plan` and report its new version. `client_forecast` remains anonymous. |
| Meeting | Read `client_meeting_list` before editing or deleting. Use the current ID and revision for `client_meeting_save` or `client_meeting_delete`. |

**Example.** If a meeting changed while the user was editing notes, re-read
the meeting, explain the conflict and reconcile the intended change before
submitting the current revision. Never overwrite a newer edit blindly.

If creation times out, report it as pending. Check permitted registry reads.
If creation is confirmed, use the returned client code. An empty lookup
cannot rule out a delayed insertion.
Retry only after confirming the original operation ended without creation.

# MCP workflows and client integrations

[Milestone](https://github.com/mbk-dev/okama-mcp/milestone/1) · [Acceptance criteria](https://github.com/mbk-dev/okama-mcp/issues/34)

Users should discover appropriate financial tools, follow reproducible methods and inspect results in
clients with different capabilities. Keep ordinary full-spec calls, PNGs and anonymous defaults.
Keep client records and report export local to explicitly configured stdio servers.

## Approaches

Use native optional MCP extensions and retain the existing catalog. A custom shell adapter would
duplicate MCPFS. A single dispatcher would hide typed contracts from clients. Centralized guidance
in server instructions would load every workflow on every request.

## First increment

Declare readOnlyHint at registration. A tool that can save a file is write-capable even when
the default invocation returns an image. Planner reads are explicitly enumerated so new local
actions cannot inherit read-only status. Leave unrelated hints unspecified. Authorization remains
in Planner. Compare schema and name snapshots across transports before publishing skills.

Subsequent increments require separate evidence for client support, paired workflow quality,
calculation latency and user interaction. Defer persistent subscriptions pending a decision on
ownership and consent. No deployment or processing of real client data is part of this work.

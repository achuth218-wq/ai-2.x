# Package validation

Offline checks performed on 10 December 2026:

- 52 Python tests cover configuration isolation, release provenance, receipts, plan integrity, rejection of a changed target or run, and protocol smoke logic using simulated responses.
- The release builder rendered all five targets, validated LLM/MCP/A2A payloads against the schemas reported by kongctl 1.30.0, and verified the resulting 14-file manifest.
- Actionlint checked all eight GitHub Actions workflows.
- Terraform 1.17.2 validated the read-only configuration. Both plan-mode tests passed, including rejection of a mismatched gateway.
- The colour diagrams were rendered and inspected. Editable SVGs and high-resolution PNGs are included.

The deployment jobs require your GitHub Environments, credentials, existing gateway IDs, accessible proxy URLs and upstream contracts. A sandbox deployment is the next end-to-end verification against your Konnect installation. Endpoint smoke checks establish behavior through the proxy. Fleet-wide synchronization can be checked in your existing Konnect topology view.

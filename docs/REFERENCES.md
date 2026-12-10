# Official architecture and implementation references

Consulted 9 December 2026. The pipeline architecture is a proposed composition of these documented capabilities, not an official Kong reference implementation or certification.

| Topic | Official source |
| --- | --- |
| AI Gateway architecture and control/data plane separation | https://developer.konghq.com/ai-gateway/architecture/ |
| AI Gateway native configuration with kongctl; external references | https://developer.konghq.com/ai-gateway/kongctl/ |
| LLM AI Model entity | https://developer.konghq.com/ai-gateway/entities/ai-model/ |
| MCP server entity and listener types | https://developer.konghq.com/ai-gateway/entities/ai-mcp-server/ |
| A2A AI Agent entity | https://developer.konghq.com/ai-gateway/entities/ai-agent/ |
| Existing authentication strategy | https://developer.konghq.com/ai-gateway/entities/ai-auth-strategy/ |
| GitHub Actions with kongctl | https://developer.konghq.com/kongctl/ci-cd/github-actions/ |
| Environment namespaces and independent synchronization | https://developer.konghq.com/kongctl/declarative/environments/ |
| Saved plans, apply versus sync, recovery | https://developer.konghq.com/kongctl/declarative/planning/ |
| Deferred and stored environment values | https://developer.konghq.com/kongctl/declarative/environment-values/ |
| kongctl authentication | https://developer.konghq.com/kongctl/authentication/ |
| CLI schemas | https://developer.konghq.com/kongctl/supported-resources/ |
| AI Gateway runtime compatibility | https://developer.konghq.com/ai-gateway/data-plane-version-compatibility/ |
| AI Gateway version support | https://developer.konghq.com/ai-gateway/version-support-policy/ |
| Kong Terraform provider | https://github.com/Kong/terraform-provider-konnect |
| GitHub deployment environments and approvals | https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments |
| Reusable workflows | https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows |

The diagrams use solid arrows for release/application flows and dashed arrows for reference lookups, configuration synchronization, or telemetry as identified by their legends. Existing gateways and data planes are prerequisites, not resources created by this package.

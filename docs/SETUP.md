# Configure the first release

Use an existing GitHub.com repository with Actions enabled, a protected main branch, five existing Konnect AI Gateway instances, and HTTPS access to the endpoints you want to onboard. The repository root must contain the package's hidden `.github` directory. Allow the Linux x64 release runner to download the pinned CLI and Python dependencies.

## Map each target

In each `onboarding/environments/<environment>.yaml` set the existing gateway's exact UUID and API name, its Konnect region, and its proxy HTTPS origin. Keep the namespace unique. Choose the existing inbound OIDC strategy and existing model provider by name. Enter the upstream model name and three upstream URLs. Set the allowlist to the exact hostnames used by these URLs. Enter the intended data-plane minor version. Confirm fleet health and version in your existing Konnect topology before rollout.

The example sandbox uses a mock model and a private mock DNS zone. For existing non-mock sandbox services, change `sandbox.mocks_only` to the YAML boolean `false` and set the actual model and upstreams. When using mock mode, set the mock DNS suffix and keep all three upstreams in that zone.

Replace the contracts in `onboarding/contracts`. The bundled examples assume an OpenAI-compatible non-streaming chat completion, MCP 2025-06-18 discovery, and an A2A 0.3.0 Agent Card. For different protocols or model providers, adapt the service renderer and smoke checks to the actual contracts first. Keep service paths stable across all environments.

## Set up GitHub Environments

Create five deployment environments named `sandbox`, `dev`, `test`, `preprod`, `prod` and their five planning counterparts `sandbox-plan`, `dev-plan`, `test-plan`, `preprod-plan`, `prod-plan`. Restrict each to protected main. Configure required reviewers on the deployment environments that need a release decision, particularly preprod and prod. GitHub enforces the configured environment rules before starting the apply job. Without required reviewers the apply job proceeds automatically.

| Setting | Where | Value |
| --- | --- | --- |
| Variable `EXPECTED_AI_GATEWAY_ID` | Both environments in each pair | Existing target UUID confirmed independently in Konnect |
| Variable `EXPECTED_NAMESPACE` | Both in each pair | `onboarding-sandbox`, `onboarding-dev`, `onboarding-test`, `onboarding-preprod`, or `onboarding-prod` |
| Secret `KONNECT_TOKEN` | Planning environment | Read-only system-account token for target identity and configuration planning |
| Secret `KONNECT_TOKEN` | Deployment environment | Target-scoped service deployment token with the read and write rights needed for the three native AI entity types |
| Secret `SMOKE_BEARER_TOKEN` | Deployment environment | Valid client access token authorized to reach the three target proxy routes |
| Variable `AI_APPLY_RUNNERS` | Repository, optional | A JSON map of environment name to Linux amd64 runner label for private proxy access |

For example, set the repository variable to `{"dev":"ai-dev-runner","preprod":"ai-preprod-runner","prod":"ai-prod-runner"}` if those targets use private proxy URLs. Configure ephemeral runners with the named labels, Python 3.12 and access to the required URLs and certificate authorities. Targets absent from the map use `ubuntu-24.04`. The planning runner needs only management API and installer access. Scope all deployment secrets to their corresponding environment. Keep upstream provider keys in your existing provider configuration.

## Run a deployment

1. Enable configured targets, merge the reviewed change, open **AI onboarding - validate and build release**, and copy the successful release run ID from the Actions URL.
2. Open **AI onboarding - sandbox** on main. Enter the release run ID. Choose **plan** for a read-only preview, or **deploy** to generate a plan that can be approved and applied in that same run.
3. For a deployment, review the **Prepare target plan and show the review diff** step and the selected gateway in the planning job. Approve the pending environment job under your configured review policy.
4. After the three smoke checks succeed, copy the **sandbox deployment** run ID. Dispatch dev using the **original release** run ID and that **sandbox deployment** run ID as its predecessor.
5. Repeat with dev as test's predecessor, test as preprod's predecessor, and preprod as prod's predecessor. Choose a fresh workflow run for retries so the plan, approval and attempt stay together. GitHub's default concurrency keeps only one pending invocation per group, so avoid queuing multiple releases for the same target at once.

The example config manages one model, one listener, and one agent per target. For an endpoint already managed by another controller, confirm ownership with your platform team before enabling writes. Existing gateway/provider/strategy names identify dependencies. The parent AI Gateway is referenced by exact external UUID.

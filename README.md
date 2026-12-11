# Kong AI Gateway 2.2+ • Deploy one service folder

In **Actions → AI services → Run workflow**, choose an environment, a service folder (for example **assistant**) and **plan** or **deploy**. A deploy run builds a plan, waits for any configured environment approval and applies that same plan. LLM, MCP and A2A services are independently deployable. The same service template serves every environment. Konnect hosts the control plane and your existing data planes serve the routes.

![Deployment workflow](diagrams/deployment-workflow.png)

## Folder layout

    LLM/assistant/
        manifest.yaml          # LLM endpoint, its policies, and attachment list
        service.json           # Contract, public path and smoke request identity
        contracts/             # OpenAPI specification
        environments/          # Per-target upstream, provider, auth, limits and owner
    MCP/tools/               # Same layout, MCP tool contract
    A2A/helper/              # Same layout, A2A Agent Card
    environments/              # Shared target gateway UUID, region, proxy origin, runtime floor
    terraform/                 # Shared provider resources and state configuration
    scripts/                   # Onboarding, selection, plan/apply and protocol smoke client
    .github/workflows/ai-services.yml

## Onboard a service

From the repository root, install the dependencies in requirements.txt. Run the matching command, substituting the name of your service:

    python scripts/new_service.py llm claims-chat
    python scripts/new_service.py mcp inventory-tools
    python scripts/new_service.py a2a billing-agent

Each command makes a folder from the matching example, creates distinct Kong resource and policy names and route, and updates the workflow choice list. Edit the new folder's manifest, contract, service.json and target environments. Upstream URLs begin as .invalid placeholders. Keep the public path in service.json aligned with the manifest. Configure the actual model/provider for an LLM, tool list for MCP or Agent Card for A2A. For additional policy requirements, define the policy under ai_gateway_policies in this folder's manifest and attach its !ref under the endpoint's policies list. The LLM example combines a request limit with a prompt guard. Each entity supports one attachment per policy type. Avoid reusing managed policy names or route selectors across folders.

**Commit both the service folder and the updated workflow to main.** GitHub's native dropdown uses the choice list committed in the workflow YAML. For a manually created folder, run **python scripts/folders.py** to regenerate it. The PR check detects an outdated list. Keep the three example folders available as source templates for the onboarding helper.

## Configure GitHub for a target

1. Put your real gateway UUID, API name, region and HTTPS proxy origin in environments/<target>.json. The example sandbox references my-test. Fill in the selected folder's environments/<target>.json with real upstream URLs and the name of an existing OIDC strategy. Configure the LLM provider in that folder when applicable.
2. For QA, create GitHub Environments **qa-plan** and **qa**, restricted to main. Repeat for dev, preprod, prod or sandbox as needed. On both set **EXPECTED_AI_GATEWAY_ID** (variable) and **KONNECT_TOKEN** (secret). Use a read token for planning and a system account authorized to manage the selected endpoint and policies for deployment. Configure required reviewers on qa if desired.
3. Set **SMOKE_BEARER_TOKEN** on qa for the inbound endpoint check. Sandbox can opt out via the selected folder's smoke_tests setting. For private proxy access configure a reachable Linux x64 runner via the optional repository variable AI_APPLY_RUNNERS, e.g. `{"qa":"private-qa-linux"}`. The online installers require internet access.
4. For Terraform set repository variable **TF_ORGANIZATION** and set **TF_TOKEN** as a secret on both qa-plan and qa. Use separate HCP Terraform workspaces in **Local execution mode**, with state read/lock permissions on plan and write/lock on deploy. Create **kong-ai-qa-llm-claims-chat** for the new LLM/claims-chat folder. Each new folder uses kong-ai-<target>-<family>-<slug>. For compatibility the three original folders retain their former per-type workspace names (e.g. kong-ai-qa-llm for llm/assistant).
5. Select **qa / claims-chat / deploy**. Only that folder is planned/applied; other services and their states are excluded. Review the plan, approve if required, and check the selected gateway in Konnect for the expected endpoint and policies. A failed smoke test can follow a successful configuration write.

## Moving from the previous ZIP

Preserve your real configuration values before copying. Transfer gateway-wide fields to the top-level environment file, and service-specific fields into each folder's environment file. Retain **owner: kongctl** for objects already managed by kongctl until explicitly migrating to Terraform. Do not apply unexpected creates for existing objects. Freeze other writers and import them into the intended service workspace before enabling Terraform. If a previous per-type workspace already manages several endpoints, split/migrate that state before using this package. A plan with deletes or replacements is rejected. Renaming a folder changes its selector and may change its state workspace; migrate first. Replace the old AI services workflow rather than installing a second writer.

Terraform 1.17.2 with kong/konnect 3.25.0 and kongctl 1.30.0 are pinned. The sample Terraform adapter supports OpenAI-compatible models, MCP passthrough listeners and A2A agents. Review custom manifest fields against the adapter before extending the schema. Never put provider secrets in service folders or plan artifacts.

[Kong AI Policies](https://developer.konghq.com/ai-gateway/entities/ai-policy/) · [Kong policy attachment example](https://developer.konghq.com/ai-gateway/rate-limit-a2a-traffic/) · [Kong Terraform provider](https://github.com/Kong/terraform-provider-konnect/tree/v3.25.0/docs/resources)

## Subfolder selection and migration

The selector displays just the subfolder name, so choose a unique name across all three families. A deployment uses a concurrency lock for the environment and selected subfolder. Different subfolders can run independently against the same gateway. Keep Kong entity names, policy names and routes distinct. The original three services retain their prior Terraform workspace names. When upgrading, move each existing services/<family>/<name> folder into its uppercase family directory at repository root, keeping its settings and secrets configuration. Run python3 scripts/folders.py and commit the generated workflow.

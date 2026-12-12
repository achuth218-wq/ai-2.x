# Kong AI Gateway 2.2+ • Deploy one service folder

In **Actions → AI services → Run workflow**, choose an environment, an AI deployment type (**LLM**, **MCP**, or **A2A**), a service folder, and **plan** or **deploy**. GitHub Actions uses a fixed choice list, so the folder dropdown contains every family’s subfolders; the workflow checks that the folder matches the selected type before planning. A deploy run builds a plan, waits for any configured environment approval and applies that same plan. The same service template serves every environment. Konnect hosts the control plane and your existing data planes serve the routes.

![Deployment workflow](diagrams/deployment-workflow.png)

## Folder layout

    LLM/assistant/
        manifest.yaml          # LLM endpoint, its policies, and attachment list
        service.json           # Contract and public path metadata
        contracts/             # OpenAPI specification
        environments/          # Per-target upstream, provider, auth, limits and owner
    MCP/tools/               # Same layout, MCP tool contract
    A2A/helper/              # Same layout, A2A Agent Card
    environments/              # Shared target gateway UUID, region, proxy origin, runtime floor
    terraform/                 # Shared provider resources and state configuration
    scripts/                   # Onboarding, selection and plan/apply tools
    .github/workflows/ai-services.yml

## Onboard a service

From the repository root, install the dependencies in requirements.txt. Run the matching command, substituting the name of your service:

    python scripts/new_service.py llm claims-chat
    python scripts/new_service.py mcp inventory-tools
    python scripts/new_service.py a2a billing-agent

Each command makes a folder from the matching example, creates distinct Kong resource and policy names and route, and updates the workflow choice list. Edit the new folder's manifest, contract, service.json and target environments. Upstream URLs begin as .invalid placeholders. Keep the public path in service.json aligned with the manifest. Configure the actual model/provider for an LLM, tool list for MCP or Agent Card for A2A. For additional policy requirements, define the policy under ai_gateway_policies in this folder's manifest and attach its !ref under the endpoint's policies list. The LLM example combines request limiting, a prompt guard, and two weighted model targets. Each entity supports one attachment per policy type. Avoid reusing managed policy names or route selectors across folders.

## Kong AI Gateway 2.2 examples

These are AI Gateway entities, not hand-configured legacy plugin instances:

| Sample | Configuration | Policies |
| --- | --- | --- |
| LLM | [assistant](LLM/assistant/manifest.yaml) and [support-assistant](LLM/support-assistant/manifest.yaml): two OpenAI targets behind one model, weighted 80/20 with round-robin balancing. Both targets reference the existing provider named in the environment file. | Request-count limit and prompt deny-list guard |
| MCP | [tools](MCP/tools/manifest.yaml) and [knowledge-tools](MCP/knowledge-tools/manifest.yaml): proxy existing MCP servers with OAuth consumer identity. | Request-count limit |
| A2A | [helper](A2A/helper/manifest.yaml) and [research-agent](A2A/research-agent/manifest.yaml): expose upstream A2A agents through stable gateway routes. | Request-count limit |

Each folder is an independently deployable example with its own route, managed entity and policy names, contract, and per-environment settings. The sandbox LLM examples use OpenAI's chat-completions endpoint with `gpt-4o-mini` and `gpt-4.1-mini`; configure valid credentials on the `onboarding-sandbox-openai` provider before sending requests. OpenAI may bill usage. Replace the remaining `.invalid` upstream placeholders before deploying MCP or A2A examples.

For the LLM model, add more entries to `targets` and set `config.balancer.algorithm` to the distribution strategy you need. Every target's `provider` must reference an existing AI Model Provider. `round-robin` uses target weights for weighted distribution; use `priority` for tiered failover. The LLM sample environment files provide `model_name`, `llm_fallback_model_name`, and the shared `model_provider_name`.

The examples use the general `rate-limiting-advanced` policy for request quotas because it supports AI Models, MCP Servers, and AI Agents. Use `ai-rate-limiting-advanced` instead when limiting LLM token usage or cost; it can attach to AI Models, consumers, consumer groups, or globally, but not directly to MCP or A2A entities. The prompt guard uses `deny_patterns` and a `stealth` rejection response so the blocked pattern is not disclosed to clients.

**Commit both the service folder and updated deployment selectors to main.** GitHub's native dropdowns use choice lists committed in the workflow and issue form. For a manually created folder, run **python3 scripts/folders.py** to regenerate both lists. The PR check detects outdated lists. Keep the three original example folders available as source templates for the onboarding helper.

## Configure GitHub for a target

1. Put your real gateway UUID, API name, region and runtime floor in environments/<target>.json. The example sandbox references my-test. Fill in the selected folder's environments/<target>.json with real upstream URLs and the name of an existing OIDC strategy. Configure the LLM provider in that folder when applicable.
2. For QA, create GitHub Environments **qa-plan** and **qa**, restricted to main. Repeat for dev, preprod, prod or sandbox as needed. On both set **EXPECTED_AI_GATEWAY_ID** (variable) and **KONNECT_TOKEN** (secret). Use a read token for planning and a system account authorized to manage the selected endpoint and policies for deployment. Configure required reviewers on every deployment environment; the issue-based deployment waits at the apply environment for this approval.
3. For private proxy access configure a reachable Linux x64 runner via the optional repository variable AI_APPLY_RUNNERS, e.g. `{"qa":"private-qa-linux"}`. The online installers require internet access.
4. For Terraform set repository variable **TF_ORGANIZATION** and set **TF_TOKEN** as a secret in both **qa-plan** and **qa** GitHub Environments; the plan and deploy jobs use separate environments. Use separate HCP Terraform workspaces in **Local execution mode**, with state read/lock permissions on plan and write/lock on deploy. Create **kong-ai-qa-llm-claims-chat** for the new LLM/claims-chat folder. Each new folder uses kong-ai-<target>-<family>-<slug>. For compatibility the three original folders retain their former per-type workspace names (e.g. kong-ai-qa-llm for llm/assistant).
5. Select **qa / claims-chat / deploy**. Only that folder is planned/applied; other services and their states are excluded. Review the plan, approve if required, and check the selected gateway in Konnect for the expected endpoint and policies.

## Request deployment with a GitHub Issue Form

Open **Issues → New issue → AI service deployment** and select the target environment, AI deployment type, and service folder. Create the repository label **ai-deployment-request** first so GitHub can apply it from the form. The folder choices are a static combined list; Actions validates that the folder belongs to the selected family. Only repository owners, members, and collaborators can start this automation.

Submitting the form dispatches the existing **AI services** workflow in deploy mode. It first creates a plan, then waits for approval configured on the selected target GitHub Environment before applying that exact plan. After a successful apply, the AI service and its policies are managed in the selected Konnect AI Gateway. Track the run from the status comment on the issue or **Actions → AI services**.

The form supports request-rate-limit and AI Prompt Guard policy controls. For rate limiting, keep the service-folder default, set a custom limit from 1 to 100,000 requests per minute, or detach the policy from this service. For LLMs, keep the folder's prompt-guard default, enable or disable its attachment, and optionally replace its deny list with up to 20 literal phrases (128 characters each, case-insensitive; enter one per line). Prompt Guard cannot be enabled for MCP or A2A; incompatible choices are rejected before dispatch. Disabling a policy detaches it from the service without deleting its managed policy definition. Other policy types must be added to and validated in the service manifest.

The manual workflow input accepts comma-separated phrases; prefix a JSON array with `json:` when a phrase itself contains a comma, for example `json:["private, key"]`.

The provider itself is still selected by the service folder's environment configuration and must already exist in Konnect. Policy options configure the selected service; they do not create or configure OpenAI, Azure OpenAI, Bedrock, or Gemini providers.

The issue form does not replace deployment credentials or remote state. Terraform-owned services still require **TF_ORGANIZATION** and **TF_TOKEN**, plus the environment's **KONNECT_TOKEN** and **EXPECTED_AI_GATEWAY_ID**. Configure required environment reviewers before enabling issue-driven deployment.

## Moving from the previous ZIP

Preserve your real configuration values before copying. Transfer gateway-wide fields to the top-level environment file, and service-specific fields into each folder's environment file. Retain **owner: kongctl** for objects already managed by kongctl until explicitly migrating to Terraform. Do not apply unexpected creates for existing objects. Freeze other writers and import them into the intended service workspace before enabling Terraform. If a previous per-type workspace already manages several endpoints, split/migrate that state before using this package. A plan with deletes or replacements is rejected. Renaming a folder changes its selector and may change its state workspace; migrate first. Replace the old AI services workflow rather than installing a second writer.

Terraform 1.17.2 with kong/konnect 3.25.0 and kongctl 1.30.0 are pinned. The sample Terraform adapter supports OpenAI-compatible models, MCP passthrough listeners and A2A agents. Review custom manifest fields against the adapter before extending the schema. Never put provider secrets in service folders or plan artifacts.

[AI Models and targets](https://developer.konghq.com/ai-gateway/entities/ai-model/) · [AI Gateway load balancing](https://developer.konghq.com/ai-gateway/load-balancing/) · [Rate Limiting Advanced policy](https://developer.konghq.com/ai-gateway/policies/rate-limiting-advanced/) · [AI Prompt Guard policy](https://developer.konghq.com/ai-gateway/policies/ai-prompt-guard/) · [AI Agents](https://developer.konghq.com/ai-gateway/entities/ai-agent/) · [AI MCP Servers](https://developer.konghq.com/ai-gateway/entities/ai-mcp-server/) · [Kong Terraform provider](https://github.com/Kong/terraform-provider-konnect/tree/v3.25.0/docs/resources)

## Subfolder selection and migration

The selector displays just the subfolder name, so choose a unique name across all three families. A deployment uses a concurrency lock for the environment and selected subfolder. Different subfolders can run independently against the same gateway. Keep Kong entity names, policy names and routes distinct. The original three services retain their prior Terraform workspace names. When upgrading, move each existing services/<family>/<name> folder into its uppercase family directory at repository root, keeping its settings and secrets configuration. Run python3 scripts/folders.py and commit the generated workflow and issue form.

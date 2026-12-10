# Kong AI Gateway 2.3 — service deployment automation

Deploy LLM models, MCP endpoints, and A2A agents to **existing Konnect-managed AI Gateways** using GitHub Actions and kongctl. Build a configuration release once and promote the same release through **sandbox → dev → test → preprod → prod**. Each environment has an independent entry workflow and uses the shared deployment implementation.

This package is scoped to service onboarding. Your AI Gateways, data planes, model providers, authentication strategies, upstream applications, TLS, and platform policies must already exist. No cluster, gateway, data plane, certificate, consumer, provider credential, or authentication strategy is provisioned by the service workflow. The optional Terraform component reads existing gateway references and validates the target; it does not own or deploy the same services as kongctl.

[Colour pipeline diagram](diagrams/delivery-architecture.png) · [Colour runtime diagram](diagrams/runtime-architecture.png) · [Editable pipeline SVG](diagrams/delivery-architecture.svg)

## Start here

1. Copy this package into your GitHub repository, including the hidden `.github` directory. Review any older workflows that could also write the same resources. Use a protected `main` branch.
2. Configure the five files in `onboarding/environments/`. Replace the sample UUIDs, names, and `.invalid` URLs with your existing values. Keep each environment bound to a distinct AI Gateway, namespace, and proxy origin. Use **`preprod`** as the fourth GitHub Environment name.
3. Replace the example LLM OpenAPI contract, MCP tool contract, and A2A Agent Card in `onboarding/contracts/` with the contracts of your upstream applications. Configure service names and gateway paths in `onboarding/catalog.yaml`.
4. Configure the GitHub Environments, variables, tokens, and runner access described in [SETUP.md](docs/SETUP.md).
5. Set `deployment_enabled: true` in each environment file once its values are ready. A disabled or placeholder target cannot be planned or deployed. Commit the configuration through a pull request.
6. Merge to `main`. **AI onboarding - validate and build release** validates and publishes one immutable `onboarding-release` artifact. Record its GitHub Actions run ID.
7. Dispatch the sandbox workflow with that `release_run_id`. For a deployment, select `deploy`: the planning job produces the review artifact, then the protected apply job waits for your environment approval. Inspect that run's diff before approving it.
8. Promote by independently dispatching dev, test, preprod, and prod with the **same release run ID** and the immediately previous successful deployment run ID. Every target creates its own fresh plan.

See the local test results and live deployment prerequisites in [VALIDATION.md](docs/VALIDATION.md).

## What is included

| Directory | Purpose |
| --- | --- |
| `.github/workflows/` | Release validation, five manual environment entry points, reusable plan/apply implementation, optional Terraform reference verification |
| `onboarding/catalog.yaml` | Example LLM, MCP, and A2A service identities, paths, and contracts |
| `onboarding/environments/` | Five versioned non-secret configuration files |
| `onboarding/contracts/` | OpenAPI, MCP discovery, and A2A Agent Card contracts |
| `onboarding/scripts/` | Rendering, CLI installation, provenance verification, planning, deployment, and smoke tests |
| `onboarding/tests/` | Configuration, promotion, plan integrity, and protocol test coverage |
| `terraform/` | Optional read-only target-reference validation |
| `diagrams/` | Colour architecture diagrams and editable diagram sources |
| `docs/` | Setup, operation, architecture references, and validation notes |

## Service ownership

| Object | Ownership |
| --- | --- |
| Existing AI Gateway and its data planes | Existing platform automation |
| Existing model provider, OIDC strategy, credentials and global policies | Existing platform automation |
| LLM AI Model | This package, through kongctl |
| MCP passthrough listener | This package, through kongctl |
| A2A AI Agent | This package, through kongctl |
| Terraform gateway reference | Read-only identity verification |

The examples contain one service of each type and apply them together as one tested release. They expose existing MCP and A2A implementations; they do not generate or deploy upstream server code. Provider-specific settings and application contracts are inputs you must supply.

The shared configuration is rendered for all environments during the release build. The contracts remain identical; target gateway IDs, URLs, provider/auth names, and model names come from the selected environment file. Editing any versioned input creates a new release. Secrets are supplied at runtime and are not put into release bundles.

## Deployment behavior

- Pull requests run offline checks without Konnect deployment credentials.
- Deployments accept artifacts only from a successful trusted `main` release workflow in the same repository. File membership and SHA-256 digests are verified.
- Environment entry workflows fix their target and predecessor. A successful receipt must match the release being promoted. A preview cannot authorize promotion.
- Planning and applying are separate jobs. The apply job executes the plan produced and reviewed in that same workflow run, rather than silently creating a different plan after approval.
- Per-environment workflow concurrency serializes this package's writes and does not cancel an in-progress deployment. Administrative writes and other repositories still need organizational coordination.
- Existing gateway IDs and namespaces are checked against independent GitHub Environment variables before live operations.
- `kongctl apply` creates and updates declared endpoints. It does not prune omitted endpoints or alter the external parent gateway.
- A failed apply is not a transaction rollback. A failed apply or smoke check produces no successful promotion receipt.

See [OPERATIONS.md](docs/OPERATIONS.md) for recovery, drift review, and routine changes.

## Version scope

The environment examples target **AI Gateway 2.3** and the automation pins **kongctl 1.30.0**. The CLI version is independent of the data-plane version. This package does not install or upgrade your gateways. The managed service fields use the native AI Gateway 2.x entity model, not traditional Gateway Services/Routes/Plugins.

As checked on **9 December 2026**, Kong lists AI Gateway 2.3 full support ending **4 December 2026**, with sunset support ending **4 January 2027**. Confirm your organization's runtime support decision before production use. The current [official support policy](https://developer.konghq.com/ai-gateway/version-support-policy/) is authoritative. An offline schema validation cannot certify your live fleet's version or feature compatibility.

## Local checks

Use Python 3.12 and the pinned kongctl version for reproducibility. CI installs kongctl on Linux amd64 with checksum verification. For another workstation architecture, install the matching official release and verify its checksum.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r onboarding/requirements.txt
python -m unittest discover -s onboarding/tests -v
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform test

# Run inside your committed repository, with kongctl 1.30.0 on PATH.
python onboarding/scripts/build.py \
  --output build/local-release \
  --source-sha "$(git rev-parse HEAD)"
python onboarding/scripts/promotion.py verify --bundle build/local-release
```

Use a new build output directory for each build. The renderer refuses to mix a new release with stale files. The optional Terraform integration has its own instructions in [INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md); despite the filename, it is reference verification only.

## Official references

See [REFERENCES.md](docs/REFERENCES.md) for the Kong and GitHub sources used for the architecture and implementation.

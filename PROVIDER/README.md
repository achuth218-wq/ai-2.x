# Provider setup examples

Each subfolder contains a provider type and five environment files. The sample vault names and Azure instance names illustrate the required format. Replace them with resources available to the selected gateway.

| Subfolder | Dev provider name used by a model | Upstream configuration |
|---|---|---|
| openai | onboarding-dev-openai | Register the dev-ai vault and store the complete Authorization header value, including the Bearer prefix, under openai-authorization. |
| anthropic | onboarding-dev-anthropic | Register the dev-ai vault and store the raw Anthropic API key under anthropic-api-key. Kong sends this value in x-api-key. |
| azure-openai | onboarding-dev-azure-openai | Set instance to the resource subdomain from your Azure OpenAI endpoint. Enable system-assigned managed identity on the Azure compute hosting the data plane and grant it inference access to the Azure OpenAI resource. The data plane must be able to acquire that identity and reach Azure OpenAI. |

## Deploy one sample

1. Configure the gateway name, UUID, namespace, region and runtime in the shared environment file. Set EXPECTED_AI_GATEWAY_ID and KONNECT_TOKEN on the corresponding GitHub plan and deployment environments as described in the root README.
2. Open the chosen provider folder and edit environments/dev.json. Verify the vault backend and data-plane access or the Azure identity permissions described above.
3. In Actions select AI services → dev → PROVIDER → your subfolder → deploy. Review the kongctl plan and approve if your environment requires it.
4. In Konnect open Models → Providers, select the same gateway, and verify the configured name and type. A provider registration alone does not test inference.
5. For a separate model deployment, use the Dev provider name from the table as model_provider_name and configure the actual upstream model or Azure deployment. The bundled LLM example targets OpenAI. Anthropic and Azure require a corresponding model target configuration before performing an inference test. Repeat using the matching environment file for each gateway.

[Kong OpenAI providers](https://developer.konghq.com/ai-gateway/ai-providers/openai/) · [Anthropic provider](https://developer.konghq.com/ai-gateway/ai-providers/anthropic/) · [Azure OpenAI provider](https://developer.konghq.com/ai-gateway/ai-providers/azure/) · [AI Vaults](https://developer.konghq.com/ai-gateway/entities/ai-vault/)

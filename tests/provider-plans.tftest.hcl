mock_provider "konnect" {}
run "plan_llm" {
command = plan
variables {
 gateway_id = "a1a6c4e3-1911-437c-8090-206975cf695d"
 server_url = "https://us.api.konghq.com"
 token = "offline"
 desired = jsondecode(<<-DATA
{"llm": {"onboarding-assistant": {"name": "onboarding-assistant", "display_name": "Onboarding assistant", "enabled": true, "labels": {"environment": "dev", "application": "onboarding"}, "access": {"auth_strategies": ["onboarding-dev-oidc"]}, "formats": [{"type": "openai"}], "capabilities": ["generate"], "config": {"route": {"paths": ["/llm/assistant"], "protocols": ["https"], "strip_path": true, "preserve_host": false, "model": {"body_param": "model", "values": ["assistant"]}}, "logging": {"payloads": false}, "max_request_body_size": 1048576}, "targets": [{"name": "gpt-4o-mini", "provider": "onboarding-dev-openai", "allow_auth_override": false, "config": {"openai": {"upstream_url": "https://llm.dev.invalid/v1/chat/completions", "max_tokens": 128}}}], "policies": ["onboarding-llm-rate-limit", "onboarding-llm-prompt-guard"]}}, "mcp": {}, "a2a": {}, "policy": {"onboarding-llm-rate-limit": {"name": "onboarding-llm-rate-limit", "display_name": "LLM request limit", "type": "rate-limiting-advanced", "config": {"limit": [60], "window_size": [60], "strategy": "local", "sync_rate": -1, "namespace": "onboarding-llm-rate-limit"}}, "onboarding-llm-prompt-guard": {"name": "onboarding-llm-prompt-guard", "display_name": "Assistant prompt deny list", "type": "ai-prompt-guard", "config": {"deny": ["BLOCK_ME_TEST"]}}}}
DATA
)
}
}
run "plan_mcp" {
command = plan
variables {
 gateway_id = "a1a6c4e3-1911-437c-8090-206975cf695d"
 server_url = "https://us.api.konghq.com"
 token = "offline"
 desired = jsondecode(<<-DATA
{"llm": {}, "mcp": {"onboarding-tools": {"name": "onboarding-tools", "display_name": "Onboarding tools", "enabled": true, "labels": {"environment": "dev", "application": "onboarding"}, "access": {"oauth_access_token": {"auth_strategies": ["onboarding-dev-oidc"], "access_token_claim_field": ".scope"}}, "config": {"url": "https://tools.dev.invalid/mcp", "route": {"paths": ["/mcp/tools"], "protocols": ["https"], "strip_path": true, "preserve_host": false}, "logging": {"payloads": false}, "max_request_body_size": 1048576}, "policies": ["onboarding-mcp-rate-limit"]}}, "a2a": {}, "policy": {"onboarding-mcp-rate-limit": {"name": "onboarding-mcp-rate-limit", "display_name": "MCP request limit", "type": "rate-limiting-advanced", "config": {"limit": [60], "window_size": [60], "strategy": "local", "sync_rate": -1, "namespace": "onboarding-mcp-rate-limit"}}}}
DATA
)
}
}
run "plan_a2a" {
command = plan
variables {
 gateway_id = "a1a6c4e3-1911-437c-8090-206975cf695d"
 server_url = "https://us.api.konghq.com"
 token = "offline"
 desired = jsondecode(<<-DATA
{"llm": {}, "mcp": {}, "a2a": {"onboarding-helper": {"name": "onboarding-helper", "display_name": "Onboarding helper", "enabled": true, "labels": {"environment": "dev", "application": "onboarding"}, "access": {"auth_strategies": ["onboarding-dev-oidc"]}, "config": {"url": "https://agent.dev.invalid", "route": {"paths": ["/agents/helper"], "protocols": ["https"], "strip_path": true, "preserve_host": false}, "logging": {"payloads": false}, "max_request_body_size": 1048576}, "policies": ["onboarding-a2a-rate-limit"]}}, "policy": {"onboarding-a2a-rate-limit": {"name": "onboarding-a2a-rate-limit", "display_name": "A2A request limit", "type": "rate-limiting-advanced", "config": {"limit": [60], "window_size": [60], "strategy": "local", "sync_rate": -1, "namespace": "onboarding-a2a-rate-limit"}}}}
DATA
)
}
}

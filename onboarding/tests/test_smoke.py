"""Contract and transport guards without any live network calls."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("smoke", ROOT / "scripts" / "smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class ResponseValidationTests(unittest.TestCase):
    def test_openapi_response_validates_local_ref_and_nullable(self):
        document = {"openapi": "3.0.3", "paths": {"/chat/completions": {"post": {"responses": {
            "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Completion"}}}}
        }}}}, "components": {"schemas": {"Completion": {"type": "object", "required": ["content"],
            "properties": {"content": {"type": "string", "nullable": True}}}}}}
        smoke.validate_openapi_response(document, "/chat/completions", "post", {"content": None})
        with self.assertRaisesRegex(smoke.SmokeError, "does not match"):
            smoke.validate_openapi_response(document, "/chat/completions", "post", {"content": 5})

    def test_external_schema_reference_is_rejected(self):
        document = {"$ref": "https://external.example/schema"}
        with self.assertRaisesRegex(smoke.SmokeError, "locally"):
            smoke.validate_openapi_response(document, "/chat/completions", "post", {})

    def test_contract_response_rejects_wrong_value_without_logging_payload(self):
        document = smoke.load_contract(ROOT, "contracts/llm/assistant.openapi.yaml")
        completion = {"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
        smoke.validate_openapi_response(document, "/chat/completions", "post", completion)
        with self.assertRaises(smoke.SmokeError) as result:
            smoke.validate_openapi_response(document, "/chat/completions", "post", {"choices": "sensitive-value"})
        self.assertNotIn("sensitive-value", str(result.exception))

    def test_sse_selects_matching_result_and_accepts_crlf(self):
        raw = (b': heartbeat\r\n\r\n'
               b'data: {"jsonrpc":"2.0","method":"notifications/progress"}\r\n\r\n'
               b'event: message\r\ndata: {"jsonrpc":"2.0","id":2,"result":{"tools":[]}}\r\n\r\n')
        self.assertEqual(smoke.decode_rpc(raw, "text/event-stream", 2), {"tools": []})

    def test_rpc_wrong_id_error_and_oversized_response_fail(self):
        cases = [b'{"jsonrpc":"2.0","id":3,"result":{}}',
                 b'{"jsonrpc":"2.0","id":2,"error":{"message":"sensitive-error"}}',
                 b"x" * (smoke.MAX_RESPONSE_BYTES + 1)]
        for raw in cases:
            with self.subTest(length=len(raw)):
                with self.assertRaises(smoke.SmokeError) as result:
                    smoke.decode_rpc(raw, "application/json", 2)
                self.assertNotIn("sensitive-error", str(result.exception))

    def test_sse_incomplete_result_is_not_accepted(self):
        raw = b'data: {"jsonrpc":"2.0","id":2,"result":{}}'
        with self.assertRaisesRegex(smoke.SmokeError, "requested"):
            smoke.decode_rpc(raw, "text/event-stream", 2)

    def test_tools_reject_extra_tool_modified_schema_and_pagination(self):
        contract = smoke.load_contract(ROOT, "contracts/mcp/tools.json")
        valid = {"tools": copy.deepcopy(contract["tools"])}
        smoke.validate_tools(valid, contract)
        extra = copy.deepcopy(valid)
        extra["tools"].append({"name": "delete_order", "inputSchema": {"type": "object"}})
        changed = copy.deepcopy(valid)
        changed["tools"][0]["inputSchema"] = {}
        for response in (extra, changed, {**valid, "nextCursor": "next"}):
            with self.assertRaises(smoke.SmokeError):
                smoke.validate_tools(response, contract)

    def test_agent_card_requires_gateway_urls_and_exact_skills(self):
        contract = smoke.load_contract(ROOT, "contracts/a2a/agent-card.json")
        card = copy.deepcopy(contract)
        card["url"] = "https://ai.example/agents/helper"
        card["additionalInterfaces"] = [{"transport": "JSONRPC", "url": "https://ai.example:443/agents/helper"}]
        smoke.validate_agent_card(card, contract, "https://ai.example")
        invalid = copy.deepcopy(card)
        invalid["additionalInterfaces"][0]["url"] = "https://backend.example/agent"
        with self.assertRaisesRegex(smoke.SmokeError, "bypasses"):
            smoke.validate_agent_card(invalid, contract, "https://ai.example")
        card["skills"][0]["id"] = "unexpected-skill"
        with self.assertRaisesRegex(smoke.SmokeError, "skills"):
            smoke.validate_agent_card(card, contract, "https://ai.example")

    def test_non_tls_and_credential_urls_are_rejected(self):
        for url in ("http://ai.example", "https://user:password@ai.example", "https://ai.example?token=x"):
            with self.subTest(url=url), self.assertRaises(smoke.SmokeError):
                smoke.origin(url)

    def test_redirect_handler_never_forwards_request(self):
        self.assertIsNone(smoke.NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://external.example"))

    @patch.object(smoke.time, "sleep")
    @patch.object(smoke, "request_json")
    def test_get_retries_only_bounded_transient_failures(self, request, sleep):
        request.side_effect = [smoke.TransportError("not ready", True), ({"name": "Order helper"}, {})]
        url = "https://ai.example/agents/helper/.well-known/agent-card.json"
        self.assertEqual(smoke.get_json(url, "token"), {"name": "Order helper"})
        self.assertEqual(request.call_count, 2)
        request.reset_mock()
        request.side_effect = smoke.TransportError("unauthorized", False)
        with self.assertRaises(smoke.TransportError):
            smoke.get_json(url, "token")
        self.assertEqual(request.call_count, 1)

    @patch.dict(os.environ, {"SMOKE_BEARER_TOKEN": "test-only-token"})
    @patch.object(smoke, "request_json")
    def test_full_smoke_never_calls_tools_or_sends_agent_tasks(self, request):
        catalog = smoke.load_contract(ROOT, "catalog.yaml")
        card = smoke.load_contract(ROOT, "contracts/a2a/agent-card.json")
        card["url"] = "https://ai.example/agents/helper"
        tools = smoke.load_contract(ROOT, "contracts/mcp/tools.json")
        request.side_effect = [
            ({"choices": [{"message": {"role": "assistant", "content": "OK"}}]}, {}),
            ({"protocolVersion": tools["protocolVersion"]}, {"mcp-session-id": "test-session"}),
            (None, {}), ({"tools": tools["tools"]}, {}), (card, {}),
        ]
        smoke.smoke(ROOT, {"name": "sandbox", "ai_proxy_url": "https://ai.example"}, catalog)
        methods = [call.kwargs.get("body", {}).get("method") for call in request.call_args_list]
        self.assertEqual([method for method in methods if method],
                         ["initialize", "notifications/initialized", "tools/list"])
        self.assertEqual(request.call_args_list[3].kwargs["headers"]["Mcp-Session-Id"], "test-session")
        self.assertEqual(request.call_args_list[0].kwargs["body"]["max_tokens"], 8)
        self.assertEqual(request.call_count, 5)

    @patch.dict(os.environ, {"SMOKE_BEARER_TOKEN": "test-only-token"})
    @patch.object(smoke, "request_json", side_effect=smoke.TransportError("model unavailable", True))
    def test_llm_request_respects_lower_token_budget_without_retry(self, request):
        catalog = smoke.load_contract(ROOT, "catalog.yaml")
        catalog["llm"]["max_tokens"] = 4
        with self.assertRaises(smoke.TransportError):
            smoke.smoke(ROOT, {"name": "sandbox", "ai_proxy_url": "https://ai.example"}, catalog)
        self.assertEqual(request.call_args.kwargs["body"]["max_tokens"], 4)
        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()

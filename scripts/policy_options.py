"""Validate and apply safe policy options to a service manifest."""
import json
import re

ENTITY_GROUPS = {
    "llm": "ai_gateway_models",
    "mcp": "ai_gateway_mcp_servers",
    "a2a": "ai_gateway_agents",
}
RATE_LIMIT_MODES = {"folder-default", "custom", "disabled"}
PROMPT_GUARD_MODES = {"folder-default", "enabled", "disabled"}
MAX_REQUESTS_PER_MINUTE = 100_000
MAX_PROMPT_PHRASES = 20
MAX_PROMPT_PHRASE_LENGTH = 128


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_prompt_phrases(value):
    value = value.strip()
    if not value:
        return []
    if value.startswith("json:"):
        try:
            phrases = json.loads(value[5:])
        except json.JSONDecodeError as error:
            raise ValueError("JSON prompt guard phrases must be a valid array") from error
        require(
            isinstance(phrases, list) and all(isinstance(phrase, str) for phrase in phrases),
            "JSON prompt guard phrases must be an array of strings",
        )
        phrases = [phrase.strip() for phrase in phrases]
    else:
        phrases = [phrase.strip() for phrase in value.split(",")]
    require(len(phrases) <= MAX_PROMPT_PHRASES, "Use at most 20 prompt guard phrases")
    require(all(phrases), "Prompt guard phrases must not be empty")
    for phrase in phrases:
        require(len(phrase) <= MAX_PROMPT_PHRASE_LENGTH, "Prompt guard phrases must be 128 characters or fewer")
        require(not any(ord(char) < 32 for char in phrase), "Prompt guard phrases must not contain control characters")
    return phrases


def validate_policy_options(kind, rate_limit_mode, requests_per_minute, prompt_guard_mode, prompt_guard_phrases):
    require(kind in ENTITY_GROUPS, f"Unknown service family: {kind}")
    require(rate_limit_mode in RATE_LIMIT_MODES, f"Unknown rate-limit option: {rate_limit_mode}")
    require(prompt_guard_mode in PROMPT_GUARD_MODES, f"Unknown prompt-guard option: {prompt_guard_mode}")

    raw_limit = str(requests_per_minute).strip()
    limit = None
    if rate_limit_mode == "custom":
        require(re.fullmatch(r"[0-9]+", raw_limit) is not None, "Enter a whole-number requests-per-minute limit")
        limit = int(raw_limit)
        require(1 <= limit <= MAX_REQUESTS_PER_MINUTE, f"Requests per minute must be between 1 and {MAX_REQUESTS_PER_MINUTE}")
    else:
        require(not raw_limit, "Only set requests per minute when the rate-limit option is custom")

    phrases = parse_prompt_phrases(str(prompt_guard_phrases))
    require(
        kind == "llm" or prompt_guard_mode != "enabled",
        "Prompt guard can only be enabled for an LLM service",
    )
    require(
        kind == "llm" or not phrases,
        "Prompt guard phrases can only be set for an LLM service",
    )
    require(
        prompt_guard_mode != "disabled" or not phrases,
        "Clear prompt guard phrases when disabling the prompt guard",
    )
    return limit, phrases


def _policy(document, policy_type):
    matches = [
        policy
        for policy in document.get("ai_gateway_policies", [])
        if policy.get("type") == policy_type
    ]
    require(len(matches) <= 1, f"Only one {policy_type} policy is supported per service")
    return matches[0] if matches else None


def _is_attached(endpoint, policy):
    reference = policy["ref"] + "#name"
    return any(str(item) == reference for item in endpoint["policies"])


def _detach(endpoint, policy):
    reference = policy["ref"] + "#name"
    endpoint["policies"] = [
        item for item in endpoint["policies"] if str(item) != reference
    ]


def apply_policy_options(document, kind, rate_limit_mode, requests_per_minute, prompt_guard_mode, prompt_guard_phrases):
    limit, phrases = validate_policy_options(
        kind,
        rate_limit_mode,
        requests_per_minute,
        prompt_guard_mode,
        prompt_guard_phrases,
    )
    endpoints = document[ENTITY_GROUPS[kind]]
    require(len(endpoints) == 1, "Use one endpoint per service folder")
    endpoint = endpoints[0]

    rate_policy = _policy(document, "rate-limiting-advanced")
    if rate_limit_mode == "custom":
        require(rate_policy is not None, "This service folder does not define a request rate-limit policy")
        require(_is_attached(endpoint, rate_policy), "The request rate-limit policy is not attached to this service")
        rate_policy["config"]["limit"] = [limit]
    elif rate_limit_mode == "disabled" and rate_policy is not None:
        _detach(endpoint, rate_policy)

    guard_policy = _policy(document, "ai-prompt-guard")
    if prompt_guard_mode == "enabled":
        require(kind == "llm", "Prompt guard can only be enabled for an LLM service")
        require(guard_policy is not None, "This service folder does not define an AI prompt guard policy")
        require(_is_attached(endpoint, guard_policy), "The AI prompt guard policy is not attached to this service")
    elif prompt_guard_mode == "disabled" and guard_policy is not None:
        _detach(endpoint, guard_policy)

    if phrases:
        require(guard_policy is not None, "This service folder does not define an AI prompt guard policy")
        require(_is_attached(endpoint, guard_policy), "Prompt guard phrases require the prompt guard to be attached")
        guard_policy["config"]["deny_patterns"] = ["(?i)" + re.escape(phrase) for phrase in phrases]

    return document

variable "gateway_id" { type = string }
variable "desired" { type = any }

resource "konnect_ai_gateway_policy" "policy" {
  for_each     = var.desired.policy
  gateway_id   = var.gateway_id
  name         = each.value.name
  display_name = each.value.display_name
  type         = each.value.type
  global       = false
  enabled      = true
  config       = jsonencode(each.value.config)
}

resource "konnect_ai_gateway_model" "llm" {
  for_each   = var.desired.llm
  gateway_id = var.gateway_id
  model = merge(each.value, {
    policies = [for key in each.value.policies : konnect_ai_gateway_policy.policy[key].name]
  })
}

resource "konnect_ai_gateway_mcp_server" "mcp" {
  for_each   = var.desired.mcp
  gateway_id = var.gateway_id
  passthrough_listener = merge(each.value, {
    policies = [for key in each.value.policies : konnect_ai_gateway_policy.policy[key].name]
  })
}

resource "konnect_ai_gateway_agent" "a2a" {
  for_each     = var.desired.a2a
  gateway_id   = var.gateway_id
  name         = each.value.name
  display_name = each.value.display_name
  type         = "a2a"
  enabled      = each.value.enabled
  labels       = each.value.labels
  config       = each.value.config
  access       = each.value.access
  policies     = [for key in each.value.policies : konnect_ai_gateway_policy.policy[key].name]
}

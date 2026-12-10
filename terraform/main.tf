terraform {
  required_version = ">= 1.9.0, < 2.0.0"
}

# The reference workflow supplies a public-only snapshot fetched from Konnect.
# No providers, managed resources, remote state or apply step are needed.
variable "target" {
  type = object({
    environment  = string
    region       = string
    gateway_id   = string
    gateway_name = string
    namespace    = string
  })
}

variable "observed" {
  type = object({
    id                  = string
    name                = string
    min_runtime_version = string
  })
}

variable "expected_gateway_id" {
  type = string
}

variable "expected_namespace" {
  type = string
}

output "gateway_reference" {
  value = merge(var.target, { control_plane_runtime_floor = var.observed.min_runtime_version })
  precondition {
    condition = (
      var.target.gateway_id == var.expected_gateway_id &&
      var.target.gateway_id == var.observed.id &&
      var.target.gateway_name == var.observed.name &&
      var.target.namespace == var.expected_namespace &&
      var.target.namespace == "onboarding-${var.target.environment}"
    )
    error_message = "The reviewed target, independent environment binding and live gateway must agree."
  }
}

terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    konnect = {
      source  = "kong/konnect"
      version = "= 3.25.0"
    }
  }
  backend "remote" {}
}
provider "konnect" {
  server_url                  = var.server_url
  system_account_access_token = var.token
}
variable "server_url" { type = string }

variable "token" {
  type      = string
  ephemeral = true
  sensitive = true
}

# Verify an existing target with Terraform

Run **Verify existing gateway with Terraform** from main and select an environment. This optional workflow uses the matching planning environment's read-only Konnect token, expected gateway ID and expected namespace.

The helper `scripts/infra_reference.py` reads the environment file and issues one authenticated GET to the regional Konnect AI Gateway API by exact UUID. It passes only the public gateway ID, name and reported runtime floor to the local Terraform configuration. Terraform checks that the returned ID/name and configured namespace agree with the environment binding. The public reference appears in the plan output. The runtime floor is a control-plane setting. Check the actual data-plane versions in Konnect.

This configuration uses Terraform core only, with no provider downloads or managed resources. Each invocation ends after `terraform plan` and does not require durable Terraform state. Service releases use kongctl with an independent live identity check.

For a local run, install Terraform and the Python dependencies listed in the root README. Export the same three environment settings and run `python scripts/infra_reference.py dev`. To exercise the identity checks with sample values offline, run `terraform -chdir=terraform init -backend=false`, then `terraform -chdir=terraform test`.

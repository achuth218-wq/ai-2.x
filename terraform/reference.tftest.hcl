variables {
  target = {
    environment  = "dev"
    region       = "us"
    gateway_id   = "33333333-3333-4333-8333-333333333333"
    gateway_name = "ai-dev"
    namespace    = "onboarding-dev"
  }
  expected_gateway_id = "33333333-3333-4333-8333-333333333333"
  expected_namespace  = "onboarding-dev"
  observed = {
    id                  = "33333333-3333-4333-8333-333333333333"
    name                = "ai-dev"
    min_runtime_version = "2.3"
  }
}
run "matching_reference" {
  command = plan
  assert {
    condition     = output.gateway_reference.environment == "dev"
    error_message = "Expected a public dev gateway reference."
  }
}
run "wrong_gateway_id" {
  command = plan
  variables {
    expected_gateway_id = "wrong"
  }
  expect_failures = [output.gateway_reference]
}

# Operate the workflow

**Inspect changes.** Dispatch the target workflow with the same release run ID and operation `plan`. The log contains the target-specific kongctl diff. An independent `deploy` run generates its own reviewable plan. Review that run before releasing its apply job.

**Confirm success.** The smoke client sends a small authenticated chat completion, initializes an MCP session and compares the returned tools and their schemas, and validates the A2A Agent Card and advertised gateway URLs. These checks verify traffic through the selected proxy. Use Konnect topology to verify synchronization across every node. For an existing policy that must be validated for your rollout, add its expected response to the checks before issuing a success receipt.

**If a plan check fails.** Check the selected release, predecessor receipt, gateway UUID, namespace, API name, region, and credential permissions. A control-plane configuration revision change (when reported by the API), a changed run attempt, an expired one-day plan or an integrity mismatch requires a new plan. End stale runs and start a fresh deployment. Review the current state if another controller can write to the same target.

**If apply or verification fails.** An apply can complete some operations before a later failure. Inspect the live gateway, review the target diff, correct the contracts or target inputs, and start a new run. Confirm private DNS, TLS, access-token permissions, provider/model availability and configuration propagation if the first smoke test fails. A receipt is published only when all three checks pass.

**Rollback.** Select a previously successful release whose artifacts and predecessor receipt remain available. Create a new target plan against current Konnect state, review it and execute it through the same environment workflow. Alternatively revert the desired configuration in a reviewed commit and requalify the resulting release. Apply mode updates the declared fields. Any endpoint added by a later release that must be removed needs its own reviewed cleanup. Renames, deletions and ownership transfers are deliberate operations outside the normal service deployment.

**Artifact access.** Release bundles and receipts use 90-day retention, subject to repository policy. Executable plans use one-day retention. Restrict artifact access to the appropriate repository audience. Plans can contain internal URLs and service configuration. Keep credentials out of literal manifest fields. Do not replay plans from earlier deployments.

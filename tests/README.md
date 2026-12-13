# tests/

Cross-case tests. Each case study also keeps its own unit tests.

- **Isolation:** two tenants in parallel never mix context; tenant A cannot read tenant B even when the agent passes B's ID.
- **Failure injection:** dropped replies, slow or failing suppliers, killed pods and workers.
- **Load:** 10x ramp in 2 minutes with one noisy tenant.

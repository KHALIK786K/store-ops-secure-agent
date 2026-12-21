# AI usage note

OpenAI Codex was used to help interpret the take-home assignment, draft the architecture and threat-model material, write the Python application and tests, and review implementation details. Web research was used for current Microsoft Agent Framework, MCP authorization, A2A, Entra Agent ID, and Azure pricing documentation.

The work was checked by compiling the Python source, installing the chosen local dependencies, running the complete offline test suite, exercising the order workflow including a simulated interruption, and running the golden evaluator. The reviewer should still inspect the source, contracts, package lock or build artifact, and test output. No AI-generated line should be treated as a guarantee of security or production readiness.

The local evaluation does not include a live Foundry model because no endpoint or credential was configured. The local demo uses dummy data and sample demo identities only. There are no real customer records or production credentials in this repository.

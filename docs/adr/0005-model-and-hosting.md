# ADR 0005 — Use Foundry when configured and keep the POC local by default

## Context

The assignment requires Microsoft Agent Framework and allows a local Docker or Azure deployment. The demo should also be testable without paid model access.

## Options

1. Make a hosted model and Azure subscription mandatory.
2. Ship a deterministic mock and no Agent Framework integration.
3. Use Agent Framework with Azure Foundry for policy wording when configured, while keeping orchestration, tests, the mock ERP, and policy retrieval usable offline.

## Decision

Use the Python Agent Framework core package and the Foundry connector as an optional model path. Use local FastAPI services and SQLite for the POC. Keep the default model configuration blank so the golden evaluations can run offline. The production target is private Azure Container Apps with Entra, Key Vault, Azure AI Search, and Application Insights.

## Consequences

The demo remains inexpensive and reproducible. The offline policy answer is less conversational than a live model. The real Foundry path has not been exercised without tenant credentials. The core package is pinned directly instead of installing the `agent-framework` meta-package, following Microsoft's November 2026 package notice.

## Evidence

`pyproject.toml` pins Agent Framework core 1.29.0 and Foundry connector 1.16.2. `tests/evals/test_golden_set.py` runs without a model endpoint.

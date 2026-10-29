# Security Policy

## Reporting Security Issues

We take the security of RecoverySim AI seriously. If you believe you have found a security vulnerability in this project, please do NOT file a public issue.

Instead, please send an email with vulnerability details, reproduction steps, and impact assessment to:
`security@recoverysim.ai`

You should receive a response within 48 business hours acknowledging receipt.

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

## Core Security Tenets

1. **Safety First**: Simulation routines are disabled by default (`SIMULATION_ENABLED=false`).
2. **Least Privilege & Isolation**: All operational data, runbooks, incidents, and embeddings are isolated strictly by workspace boundary.
3. **No Unbounded Execution**: LLM outputs are never executed as arbitrary system commands. Recovery steps require human authorization.
4. **Credential Protection**: Real secrets, tokens, or private keys must never be committed to source code or embedded in container layers.
5. **Prompt Injection Hardening**: All RAG inputs are sanitized and system prompts include boundary markers to resist adversarial manipulation.

# ADR 0001: Anthropic Claude via the official SDK, with Pydantic schemas

- **Status:** accepted
- **Date:** 2026-12-04

## Context
The pipeline needs an LLM that extracts reliably from long, messy transcripts and returns machine-checkable output. Reviewers need to be able to rerun it with minimal setup.

## Decision
- Use the official `anthropic` Python SDK with Pydantic models as output schemas, so responses are validated.
- The default model is `claude-opus-5-5`, configurable through `SCRIBE_MODEL`.
- No orchestration framework: no LangChain, DSPy or Instructor.

## Consequences
- **Good:**
  - Few dependencies.
  - Every prompt and call is visible in our own code.
  - Schema-validated output means downstream code can trust the shape of the data.
- **Cost:** running the pipeline requires an Anthropic API key. Mitigation: generated outputs are committed, and responses are cached on disk.
- **Alternatives considered:**
  - LiteLLM: works with any provider, but structured-output behaviour is less predictable.
  - LangChain: adds abstraction without benefit for a pipeline of three calls.

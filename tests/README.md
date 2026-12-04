# Tests

| Folder | What | Network |
|---|---|---|
| `unit/` | one module at a time: normalization, grounding rules, phase input/output handling, API wrapper (SDK mocked) | no |
| `integration/` | the full pipeline on a synthetic transcript with a fake LLM that returns planted errors | no |
| `e2e/` | `test_live.py`: the full pipeline against the real API, marker `live` | **yes** |
| `fixtures/` | `synthetic_visit.txt`, an invented transcript (no real patient data) | |
| `helpers/` | `fake_llm.py`: `FakeLLM` (canned response per schema, records every call) and builders for facts, sentences, encounters | |

- `pytest` runs everything except `live` (set in `pyproject.toml`). CI runs exactly this.
- `pytest -m live` runs the real API test; it is skipped if `ANTHROPIC_API_KEY` is not set.
- To test a new safety rule, add a corrupted case to the parametrized lists in `unit/test_grounding.py`.
- To test pipeline behaviour, change what `visit_responses()` in `helpers/fake_llm.py` returns, or override one phase:
  `FakeLLM(visit_responses() | {Extraction: RuntimeError("boom")})`.

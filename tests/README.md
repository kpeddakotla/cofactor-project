# Tests

| Folder | What | Network |
|---|---|---|
| `unit/` | one module at a time: normalization, grounding rules, phase input/output handling, redaction, note layout and review list, model backends (mocked) | no |
| `integration/` | the full pipeline on a synthetic transcript with a fake LLM that returns planted errors | no |
| `e2e/` | `test_live.py`: the full pipeline against the real API, marker `live` | **yes** |
| `fixtures/` | `synthetic_visit.txt`, an invented transcript (no real patient data) | |
| `helpers/` | `fake_llm.py`: `FakeLLM` (canned response per schema, records every call) and builders for facts, sentences, encounters | |

- `pytest` runs everything except `live` (set in `pyproject.toml`). CI runs exactly this.
- `pytest -m live` runs the real API test; it is skipped if `ANTHROPIC_API_KEY` is not set.
- Code rules (quotes, numbers, citations): add a corrupted case to the lists in `unit/test_grounding.py`.
- Meaning errors: add a case to `test_contradicted_fact_is_removed_with_its_sentences` in `unit/test_stages.py`; `fake_validator()` contradicts any item containing the given text.
- To test pipeline behaviour, change what `visit_responses()` in `helpers/fake_llm.py` returns, or override one phase:
  `FakeLLM(visit_responses() | {Extraction: RuntimeError("boom")})`.

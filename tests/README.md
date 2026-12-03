# Tests

- `unit/`        fast, isolated, no I/O
- `integration/` multiple components, real files/DB where practical
- `e2e/`         full workflow from entrypoint to output
- `fixtures/`    static sample inputs and expected outputs
- `helpers/`     shared test utilities / factories

Naming: mirror `src/` paths; one test file per module.
Config lives in `pyproject.toml`; shared fixtures in `conftest.py`. Markers: `integration`, `e2e`.

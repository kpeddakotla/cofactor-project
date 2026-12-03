# cofactor-project

## Setup
```
python -m venv .venv
.venv\Scripts\activate        # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"
pre-commit install
```

## Run
TODO

## Test
```
pytest                    # all
pytest tests/unit         # unit only
pytest -m integration     # by marker
pytest --cov              # coverage
```

## Lint / format
```
ruff check . --fix
ruff format .
```

## Design decisions & tradeoffs
TODO (see `docs/decisions/`)

## What I'd do with more time
TODO

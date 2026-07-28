# Development

Pixi owns the Python environment and all tasks:

```bash
pixi install
pixi run testmon tests/integration/test_apply.py
pixi run check
```

The complete gate runs Ruff, formatting, mypy strict, pytest with xdist,
coverage, wheel/sdist builds, and strict MkDocs.

Tests use real temporary Git repositories. The installed Git executable is an
independent oracle and fixture builder; production repository semantics remain
inside the Dulwich adapter.

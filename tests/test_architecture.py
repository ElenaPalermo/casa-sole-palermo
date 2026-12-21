"""Guard the hexagonal architecture: the core must not depend on channels or web frameworks."""

import ast
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "app" / "core"

# Modules the core is never allowed to import.
FORBIDDEN_PREFIXES = ("app.adapters", "app.config", "fastapi", "starlette", "uvicorn")


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_core_does_not_import_adapters_or_web_frameworks():
    violations = [
        f"{path.relative_to(CORE_DIR.parent.parent)} imports {module}"
        for path in CORE_DIR.rglob("*.py")
        for module in _imported_modules(path)
        if module.startswith(FORBIDDEN_PREFIXES)
    ]
    assert not violations, "Core must stay independent:\n" + "\n".join(violations)

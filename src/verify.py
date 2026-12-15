"""Automatic check after code changes: finds and runs the tests of the project."""
import json
import re
from pathlib import Path

import tools

SAVED = tools.BASE / "memory" / "verify.json"  # commands chosen with /verify
MAX_FIXES = 3
CODE = {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".go", ".rs", ".rb", ".php",
        ".java", ".kt", ".swift", ".c", ".h", ".cpp", ".sh", ".sql", ".css", ".html", ".json", ".toml"}


def saved():
    try:
        return json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember(folder, command):
    data = saved()
    data[str(folder)] = command
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    SAVED.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read(p):
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def python_tests(d):
    files = [p for pattern in ("test_*.py", "tests/**/test_*.py", "test/**/test_*.py") for p in d.glob(pattern)]
    if not files:
        return None
    venv = next((v for v in (".venv", "venv") if (d / v / "bin/python").exists()), None)
    python = f"{venv}/bin/python" if venv else "python3"
    uses_pytest = (d / "pytest.ini").exists() or (d / "conftest.py").exists() or "pytest" in read(d / "pyproject.toml") \
        or any(re.search(r"^(import|from) pytest|^(async )?def test_", read(f), re.M) for f in files[:20])
    if uses_pytest:
        return f"{python} -m pytest -q"
    if any(f.parent == d for f in files):
        return f"{python} -m unittest"
    folder = files[0].relative_to(d).parts[0]
    return f"{python} -m unittest discover -s {folder}" + (" -t ." if (d / folder / "__init__.py").exists() else "")


def detect(d):
    """Test command of a folder, or None."""
    if (d / "package.json").exists():
        try:
            script = json.loads(read(d / "package.json")).get("scripts", {}).get("test", "")
        except (ValueError, AttributeError):
            script = ""
        if script and "no test specified" not in script:
            tool = "pnpm" if (d / "pnpm-lock.yaml").exists() else "yarn" if (d / "yarn.lock").exists() else "npm"
            return f"CI=1 {tool} test"  # CI=1: no watch mode
    if (d / "Cargo.toml").exists():
        return "cargo test"
    if (d / "go.mod").exists():
        return "go test ./..."
    if command := python_tests(d):
        return command
    if re.search(r"^test:", read(d / "Makefile"), re.M):
        return "make test"
    return None


def find(path):
    """(folder, command) for the project that contains this file, or None."""
    chosen = saved()
    for d in Path(path).parents:
        if d == tools.HOME or d in tools.HOME.parents or d == d.parent:
            return None
        command = chosen.get(str(d)) or detect(d)
        if command:
            return d, command
        if (d / ".git").exists():
            return None
    return None

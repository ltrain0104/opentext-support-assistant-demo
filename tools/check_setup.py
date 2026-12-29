"""Offline project checks. No application logic, credentials or network calls."""
import json
import re
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from shutil import which

ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE_CASES = 25
_CASE_ROW = re.compile(r"^\| (A\d+) ", re.M)


def acceptance_cases(text: str) -> int:
    """Both tables in docs/acceptance.md list A01..A25 exactly once, in order."""
    expected = [f"A{i:02}" for i in range(1, ACCEPTANCE_CASES + 1)]
    cases, marker, status = text.partition("## Implementation status")
    if not marker:
        raise SystemExit("Missing the Implementation status section in docs/acceptance.md.")
    for label, section in (("case", cases), ("status", status)):
        if _CASE_ROW.findall(section) != expected:
            raise SystemExit(f"Expected {label} rows A01 through A{ACCEPTANCE_CASES:02} "
                             "exactly once and in order.")
    return ACCEPTANCE_CASES


def check():
    if sys.version_info < (3, 12):
        raise SystemExit("Use Python 3.12 or newer.")
    for name in ("README.md", "CLAUDE.md", "OpenText-Session-01.md",
                 "docs/ai/README.md", "docs/decisions.md", "requirements-dev.txt"):
        if not (ROOT / name).is_file():
            raise SystemExit(f"Missing {name}")
    workspace = json.loads((ROOT / "OpenText.code-workspace").read_text("utf-8"))
    labels = {task["label"] for task in workspace["tasks"]["tasks"]}
    if not {"Check workspace", "Run offline tests", "Start Claude Code"} <= labels:
        raise SystemExit("Missing a required VS Code task.")
    count = acceptance_cases((ROOT / "docs/acceptance.md").read_text("utf-8"))
    if not (ROOT / ".git").exists():
        raise SystemExit("Initialize or clone the Git repository before running the check.")
    checks = {".env": True, ".env.local": True, ".venv/pyvenv.cfg": True,
              "exports/raw.md": True, "transcripts/session.txt": True,
              "session-01.txt": True, ".claude/settings.local.json": True,
              "docs/ai/reviewed/session-01.md": False, "CLAUDE.md": False,
              "requirements-dev.txt": False}
    for path, expected in checks.items():
        result = subprocess.run(["git", "check-ignore", "--no-index", "-q", "--", path],
                                cwd=ROOT, check=False)
        if result.returncode != (0 if expected else 1):
            raise SystemExit(f"Check Git exclusion for {path}")
    print(f"PASS: project files, workspace tasks, {count} planned cases and Git exclusions.")
    print("Virtual environment active:", sys.prefix != sys.base_prefix)
    print("Claude CLI available:", bool(which("claude") or
          (Path.home() / ".local/bin/claude.exe").is_file()))
    print("Optional pytest available:", find_spec("pytest") is not None)
    print("This check does not run the application or verify provider access.")


if __name__ == "__main__":
    check()

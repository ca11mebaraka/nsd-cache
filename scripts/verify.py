"""Run the repeatable checks for a locally built Naumen Cache."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="naumen-verification-") as directory:
        coverage = Path(directory) / "coverage.json"
        checks = (
            ("ruff", "check", "."),
            ("ruff", "format", "--check", "."),
            ("mypy",),
            (
                "pytest",
                "--cov=naumen_cache",
                "--cov-report=term-missing",
                f"--cov-report=json:{coverage}",
                "--cov-fail-under=80",
            ),
        )
        for check in checks:
            result = subprocess.run([sys.executable, "-m", *check], cwd=root, check=False)
            if result.returncode:
                return result.returncode

        files = json.loads(coverage.read_text(encoding="utf-8"))["files"]
        required = {"storage.py", "sync.py", "maintenance.py"}
        critical = {
            Path(path).name: item["summary"]["percent_covered"]
            for path, item in files.items()
            if Path(path).name in required
        }
        missing = required - critical.keys()
        failed = {name: score for name, score in critical.items() if score < 90}
        for name in sorted(missing):
            print(f"{name}: coverage not measured", file=sys.stderr)
        for name, score in sorted(failed.items()):
            print(f"{name}: {score:.1f}% below 90%", file=sys.stderr)
        if missing or failed:
            return 1
        for name, score in sorted(critical.items()):
            print(f"{name}: {score:.1f}%")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

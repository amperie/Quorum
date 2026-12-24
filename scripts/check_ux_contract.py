"""Minimum AI extension gate; not a substitute for the full UX acceptance plan."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args: str, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def main() -> None:
    run(sys.executable, "scripts/generate_research_presentation.py", "--check")
    run(sys.executable, "-m", "pytest", "tests/test_architecture.py", "tests/test_research_presentation.py", "tests/test_analysis_series_metadata.py", "tests/test_semantic_communication.py", "tests/test_projections.py", "-q")
    for command in ("check", "test", "build", "test:browser-assets"):
        run("npm", "run", command, cwd=ROOT / "frontend")
    run(sys.executable, "-m", "pytest", "tests/test_research_question_browser.py", "tests/test_ux_accessibility_browser.py", "-k", "file", "-q")
    run(sys.executable, "-m", "pytest", "tests/test_cleanroom_pack.py", "tests/test_cleanroom_repeat.py", "-q")


if __name__ == "__main__":
    main()

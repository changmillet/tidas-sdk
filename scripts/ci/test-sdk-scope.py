"""Exercise the actual SDK workflow shell with small, disposable Git histories."""
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


WORKFLOW = (Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml").read_text()
SCRIPT = textwrap.dedent(WORKFLOW.split("id: classify\n", 1)[1]
                        .split("run: |\n", 1)[1].split("\n  typescript:", 1)[0])


class ScopeTests(unittest.TestCase):
    def test_trigger_and_exact_candidate(self):
        trigger = WORKFLOW.split("  pull_request:\n", 1)[1].split("  workflow_dispatch:", 1)[0]
        self.assertIn("      - main\n", trigger)
        for path in ("sdks/**", "scripts/**", "test-data/**", "pnpm-lock.yaml", ".github/workflows/**"):
            self.assertIn(f"      - {path}\n", trigger)
        for step in WORKFLOW.split("uses: actions/checkout@")[1:]:
            self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.sha }}",
                          step.split("\n\n", 1)[0])

    def test_complete_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

            def selected(base, event="pull_request", full="false"):
                output = root / "result"
                output.write_text("")
                subprocess.run(["bash", "-ec", SCRIPT], check=True, cwd=root,
                               env=dict(os.environ, BASE_SHA=base, EVENT_NAME=event,
                                        HAS_FULL_LABEL=full, RUNNER_TEMP=temp,
                                        GITHUB_OUTPUT=str(output)))
                return output.read_text().splitlines()

            git("init", "-q")
            git("config", "user.email", "ci@example.invalid")
            git("config", "user.name", "SDK check")
            git("commit", "-qm", "base", "--allow-empty")
            base = git("rev-parse", "HEAD")
            both = ["run_ts=true", "run_python=true"]
            self.assertEqual(selected(base), both)
            src = root / "sdks/python/src/types with spaces.py"
            src.parent.mkdir(parents=True)
            src.write_text("value = 1\n")
            git("add", "sdks")
            git("commit", "-qm", "Python")
            self.assertEqual(selected(base), ["run_ts=false", "run_python=true"])
            self.assertEqual(selected(base, full="true"), both)
            self.assertEqual(selected(base, event="workflow_dispatch"), both)
            self.assertEqual(selected("f" * 40), both)
            previous = git("rev-parse", "HEAD")
            dest = root / "sdks/typescript/tests/types.ts"
            dest.parent.mkdir(parents=True)
            src.rename(dest)
            git("add", "-A", "sdks")
            git("commit", "-qm", "move across packages")
            self.assertEqual(selected(previous), both)
            self.assertEqual(selected(base), ["run_ts=true", "run_python=false"])
            (root / "scripts").mkdir()
            (root / "scripts/pin.json").write_text("{}")
            git("add", "scripts")
            git("commit", "-qm", "shared pin")
            self.assertEqual(selected(base), both)


if __name__ == "__main__":
    unittest.main()

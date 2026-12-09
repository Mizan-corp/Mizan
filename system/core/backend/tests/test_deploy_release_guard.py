"""The release guard for Deploy (homie): deploy/server/verify-release.sh.

The deploy job's SSH key is powerful enough to run the release script on production, and
images for every past commit stay in GHCR, so an old SHA is deployable unless something
refuses it. deploy.sh migrates the database and the database is not rolled back, so a
release of an older commit against a newer schema is a one-way step. The guard refuses
any commit that is not the current master head, and any commit whose checks are not green,
before the production environment (and the key) is ever reached.

The script shells out to `gh`, so these tests put a stub `gh` on PATH and read the exit
code and the message, the same way the storefront-hosts test drives its shell script.
"""
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "deploy" / "server" / "verify-release.sh"

SHA = "c" * 40
OTHER = "d" * 40
REQUIRED = [
    "Backend CI",
    "Frontend CI (system · website · owner · admin)",
    "Manage script check",
    "Unit tests (backends · installer · sdk)",
]

GH_STUB = textwrap.dedent(
    """\
    #!/bin/sh
    # Stub for `gh`: the master head for the commits/master call, the canned TSV otherwise.
    case "$*" in
      *"commits/master"*) printf '%s\\n' "$FAKE_MASTER" ;;
      *"check-runs"*) cat "$FAKE_CHECKS" ;;
      *) echo "unexpected gh call: $*" >&2; exit 1 ;;
    esac
    """
)


def green(name):
    return f"{name}\tcompleted\tsuccess"


def run_guard(checks, master=SHA, sha=SHA, required=REQUIRED):
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        stub = tmp_path / "gh"
        stub.write_text(GH_STUB)
        stub.chmod(0o755)
        checks_file = tmp_path / "checks.tsv"
        checks_file.write_text("\n".join(checks) + "\n")
        env = {
            "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
            "GH_TOKEN": "stub",
            "GITHUB_REPOSITORY": "Mizan-corp/Mizan",
            "SHA": sha,
            "REQUIRED_CHECKS": "\n".join(required),
            "FAKE_MASTER": master,
            "FAKE_CHECKS": str(checks_file),
        }
        return subprocess.run(
            ["sh", str(SCRIPT)], capture_output=True, text=True, env=env
        )


class ReleaseGuardTest(unittest.TestCase):
    def test_accepts_the_master_head_with_green_checks(self):
        out = run_guard([green(n) for n in REQUIRED])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("release guard passed", out.stdout)

    def test_refuses_a_commit_that_is_not_the_master_head(self):
        out = run_guard([green(n) for n in REQUIRED], master=OTHER)
        self.assertEqual(out.returncode, 1)
        self.assertIn("is not the current master head", out.stderr)
        self.assertIn(SHA, out.stderr)

    def test_refuses_a_failed_required_check(self):
        checks = [green(n) for n in REQUIRED if n != "Backend CI"]
        checks.append("Backend CI\tcompleted\tfailure")
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("required check 'Backend CI' is completed/failure", out.stderr)

    def test_accepts_the_names_a_master_run_gives_them(self):
        # On master the checks are wrapped in the reusable workflow that produced them:
        # "Fast tiers (frontend · backend · unit · manage) / Unit tests (backends · installer · sdk)".
        # The guard must not be bound to today's prefix, so it matches the suffix.
        checks = [
            f"Fast tiers (frontend · backend · unit · manage) / {n}" + "\tcompleted\tsuccess"
            for n in REQUIRED
        ]
        out = run_guard(checks)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_refuses_a_prefixed_required_check_that_failed(self):
        checks = [green(n) for n in REQUIRED if n != "Backend CI"]
        checks.append("Fast tiers (frontend · backend · unit · manage) / Backend CI\tcompleted\tfailure")
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("Backend CI", out.stderr)

    def test_the_refusal_lists_the_checks_the_commit_actually_has(self):
        # A name that changed shape is visible in the refusal itself, not one API call later.
        checks = ["Fast tiers (x) / Something else\tcompleted\tsuccess"]
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("checks on " + SHA + ":", out.stderr)
        self.assertIn("Fast tiers (x) / Something else = completed = success", out.stderr)

    def test_refuses_a_required_check_that_has_not_run(self):
        out = run_guard([green(n) for n in REQUIRED if n != "Unit tests (backends · installer · sdk)"])
        self.assertEqual(out.returncode, 1)
        self.assertIn("has not run", out.stderr)

    def test_refuses_while_a_required_check_is_still_running(self):
        checks = [green(n) for n in REQUIRED if n != "Manage script check"]
        checks.append("Manage script check\tin_progress\t")
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("in_progress/none", out.stderr)

    def test_refuses_any_other_failing_check_on_the_commit(self):
        checks = [green(n) for n in REQUIRED]
        checks.append("ci-full / stack E2E\tcompleted\tfailure")
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("check ci-full / stack E2E is completed/failure", out.stderr)

    def test_ignores_this_workflow_s_own_in_flight_jobs(self):
        # The deploy run's own check-runs sit on the same commit while the guard runs.
        checks = [green(n) for n in REQUIRED]
        checks += [
            "Image (api)\tcompleted\tsuccess",
            "Image (web)\tin_progress\t",
            "Release on homie\tqueued\t",
            "Refuse anything but green master\tin_progress\t",
        ]
        out = run_guard(checks)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_skipped_and_neutral_checks_do_not_refuse_the_release(self):
        checks = [green(n) for n in REQUIRED]
        checks += ["docs only\tcompleted\tskipped", "advisory\tcompleted\tneutral"]
        out = run_guard(checks)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_names_every_problem_at_once(self):
        checks = ["Backend CI\tcompleted\tfailure"]
        out = run_guard(checks)
        self.assertEqual(out.returncode, 1)
        self.assertIn("Backend CI", out.stderr)
        self.assertIn("Frontend CI", out.stderr)


if __name__ == "__main__":
    unittest.main()

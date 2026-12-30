"""The release guard for Deploy (homie): deploy/server/verify-release.sh.

The deploy job's SSH key is powerful enough to run the release script on production, and
images for every past commit stay in GHCR, so an old SHA is deployable unless something
refuses it. deploy.sh migrates the database and the database is not rolled back, so a
release of an older commit against a newer schema is a one-way step. The guard refuses
any commit that is not the current master head, and any commit whose checks are not green,
before the production environment (and the key) is ever reached.

A release's branch and its merge hold the same files, so a CI full that passed on the branch stands for the merge's own
while that is still running (deploy/server/green-tree.sh). What must not stand for it is tried in SameFilesTest.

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
TREE, PARENT, BRANCH_HEAD = "7" * 40, "a" * 40, "b" * 40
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
      *"/git/commits/"*) printf '%s\\t%s\\n' "$FAKE_TREE" "$FAKE_PARENT" ;;
      *"/workflows/ci-full.yml/runs"*) printf '%s' "$FAKE_RUNS" ;;
      *"/compare/$FAKE_PARENT..."*) printf '%s\\n' "$FAKE_COMPARE" ;;
      *"/actions/runs/700/jobs"*) [ "$FAKE_JOBS" != unreadable ] || exit 1; printf '%s' "$FAKE_JOBS" ;;
      *"commits/master"*) printf '%s\\n' "$FAKE_MASTER" ;;
      *"check-runs"*) cat "$FAKE_CHECKS" ;;
      *) echo "unexpected gh call: $*" >&2; exit 1 ;;
    esac
    """
)

FAST = "Fast tiers (frontend · backend · unit · manage) / "


def green(name):
    return f"{name}\tcompleted\tsuccess"


def full_run(tree=TREE, event="workflow_dispatch", status="completed", conclusion="success", repo="Mizan-corp/Mizan"):
    return ["700", BRANCH_HEAD, tree, event, status, conclusion, repo, "release/r1"]


def run_guard(checks, master=SHA, sha=SHA, required=REQUIRED, run=None, jobs=None, compare="ahead"):
    """`run`: another CI full GitHub lists, with its `jobs`; `compare`: how its commit stands to the parent of `sha`."""
    jobs = [FAST + green(n) for n in REQUIRED] + [green("E2E (live API)")] if jobs is None else jobs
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
            "FAKE_TREE": TREE,
            "FAKE_PARENT": PARENT,
            "FAKE_RUNS": "\t".join(run) + "\n" if run else "",
            "FAKE_COMPARE": compare,
            "FAKE_JOBS": jobs if isinstance(jobs, str) else "".join(j + "\n" for j in jobs),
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


class SameFilesTest(unittest.TestCase):
    """The commit's own CI full is still running; another one may have passed on the same files."""

    RUNNING = [f"{FAST}{n}\tin_progress\t" for n in REQUIRED] + ["E2E (live API)\tqueued\t"]

    def assert_waits(self, out, why=""):
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("required check 'Backend CI' is in_progress/none", out.stderr)
        self.assertIn(why, out.stderr)

    def test_a_run_that_passed_on_the_same_files_stands_for_the_one_still_running(self):
        out = run_guard(self.RUNNING, run=full_run())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"CI full 700 passed on the same files: commit {BRANCH_HEAD}, release/r1", out.stdout)

    def test_and_for_one_that_has_not_started(self):
        out = run_guard(["Image (api)\tcompleted\tsuccess"], run=full_run())
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_no_such_run_and_the_commit_s_own_is_waited_for(self):
        self.assert_waits(run_guard(self.RUNNING))

    def test_what_does_not_stand_for_it(self):
        for what, run, why in [
            ("another tree", full_run(tree="8" * 40), "no CI full has passed on the tree"),
            ("a red run", full_run(conclusion="failure"), "it is completed/failure"),
            ("a cancelled one", full_run(conclusion="cancelled"), "it is completed/cancelled"),
            ("one still running", full_run(status="in_progress", conclusion="none"), "it is in_progress/none"),
            ("a fork's", full_run(repo="somebody/Mizan"), "it is from somebody/Mizan"),
            ("a pull request's", full_run(event="pull_request"), "its event is pull_request"),
        ]:
            with self.subTest(what):
                self.assert_waits(run_guard(self.RUNNING, run=run), why)

    def test_nor_one_compared_with_an_older_master(self):
        # The migrations' history and the structure list are judged against the master of the moment.
        for how in ("diverged", "behind", ""):
            with self.subTest(how):
                self.assert_waits(run_guard(self.RUNNING, run=full_run(), compare=how), "its commit doesn't hold " + PARENT)

    def test_nor_a_green_run_whose_jobs_are_not_all_green(self):
        passed = [FAST + green(n) for n in REQUIRED]
        for what, jobs, why in [
            ("a red job", [*passed, "Browser flows (#80)\tcompleted\tfailure"], "Browser flows (#80) is completed/failure"),
            ("one being run again", [*passed, "Browser flows (#80)\tin_progress\tnone"], "Browser flows (#80) is in_progress/none"),
            ("no job", [], "it has no jobs"),
            ("no answer", "unreadable", "its jobs couldn't be read"),
        ]:
            with self.subTest(what):
                self.assert_waits(run_guard(self.RUNNING, run=full_run(), jobs=jobs), why)

    def test_a_skipped_job_is_no_obstacle_unless_it_is_a_required_one(self):
        jobs = [FAST + green(n) for n in REQUIRED] + [green("E2E (live API)"), "advisory\tcompleted\tskipped"]
        self.assertEqual(run_guard(self.RUNNING, run=full_run(), jobs=jobs).returncode, 0)
        jobs[0] = f"{FAST}Backend CI\tcompleted\tskipped"
        out = run_guard(self.RUNNING, run=full_run(), jobs=jobs)
        self.assertEqual(out.returncode, 1)
        self.assertIn("required check 'Backend CI' is completed/skipped", out.stderr)

    def test_a_required_check_neither_run_has_is_still_missing(self):
        out = run_guard([], run=full_run(), jobs=[FAST + green(n) for n in REQUIRED[1:]])
        self.assertEqual(out.returncode, 1)
        self.assertIn("required check 'Backend CI' has not run", out.stderr)

    def test_the_commit_s_own_red_check_refuses_whatever_passed_elsewhere(self):
        for ending in ("failure", "cancelled", "timed_out"):
            with self.subTest(ending):
                own = [f"{FAST}Backend CI\tcompleted\t{ending}", *self.RUNNING[1:]]
                out = run_guard(own, run=full_run())
                self.assertEqual(out.returncode, 1)
                self.assertIn(f"required check 'Backend CI' is completed/{ending}", out.stderr)

    def test_a_check_the_other_run_does_not_have_is_waited_for(self):
        out = run_guard([*self.RUNNING, "Build · windows\tin_progress\t"], run=full_run())
        self.assertEqual(out.returncode, 1)
        self.assertIn("check Build · windows is in_progress/none", out.stderr)


if __name__ == "__main__":
    unittest.main()

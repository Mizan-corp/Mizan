"""mizan-cron.sh: a job that didn't answer 200 is emailed to the owner, and the unit fails. The API's side, that a
failed job never answers 200, is system/erp/backend/tests/test_job_runs.py."""
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "mizan-cron.sh"


@pytest.fixture()
def api():
    """The API, answering each job with the code its name ends in."""
    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(int(self.path.rsplit("_", 1)[1]))
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _run(tmp_path: Path, api: str, *jobs: str) -> tuple[int, list[str]]:
    """The script's exit code, and the emails it asked for: python3 is stood in for, so none is sent."""
    (tmp_path / "bin").mkdir(exist_ok=True)
    for name, body in (("python3", f'echo "$3" >> {tmp_path}/emails'), ("logger", "exit 0")):
        (tmp_path / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "mizan.env").write_text("CRON_SECRET=x\n")
    env = {"PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "ENV_FILE": str(tmp_path / "mizan.env"), "API": api, "STATE": str(tmp_path / "state")}
    code = subprocess.run(["bash", str(SCRIPT), *jobs], env=env, timeout=60).returncode
    emails = tmp_path / "emails"
    return code, emails.read_text().split("\n")[:-1] if emails.exists() else []


def test_a_failed_job_is_emailed_and_the_rest_still_run(tmp_path, api):
    assert _run(tmp_path, api, "one_200", "two_500", "three_200", "four_503") == (1, [" two_500(500) four_503(503)"])
    assert _run(tmp_path, api, "one_200", "two_500") == (1, [" two_500(500) four_503(503)"]), "again within six hours: no second email"


def test_jobs_that_finished_send_nothing(tmp_path, api):
    assert _run(tmp_path, api, "one_200", "two_200") == (0, [])

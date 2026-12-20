"""Exercise both services with a guard against non-loopback Python sockets."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from health import get


@unittest.skipUnless(os.getenv("CHECK_OFFLINE") == "1", "needs free ports 8501 and 9108")
class IsolationTest(unittest.TestCase):
    def test_services(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "sitecustomize.py").write_text("""
import sys, os
def guard(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
        address = args[0] if event == 'socket.getaddrinfo' else args[-1]
        host = address[0] if isinstance(address, tuple) else address
        if host not in ('127.0.0.1', 'localhost', '::1'):
            with open(os.environ['BLOCK_LOG'], 'a') as log:
                print(event, host, file=log)
            raise PermissionError("External connection forbidden")
sys.addaudithook(guard)
""")
            log = root / "blocked"
            env = dict(os.environ, PYTHONPATH=str(root), BLOCK_LOG=str(log),
                       CAPACITY_DB=str(root/"samples.sqlite"), CAPACITY_PATHS='{"test":"/"}',
                       METRICS_HOST="127.0.0.1", STREAMLIT_SERVER_ADDRESS="127.0.0.1")
            proc = subprocess.Popen([sys.executable, "run.py"], env=env)
            try:
                for _ in range(60):
                    self.assertIsNone(proc.poll())
                    try:
                        get(8501, "/_stcore/health")
                        get(9108, "/healthz")
                        break
                    except (OSError, RuntimeError):
                        time.sleep(.25)
                self.assertIn(b"disk_capacity_available_bytes", get(9108, "/metrics"))
                self.assertIn(b"html", get(8501, "/"))
                self.assertTrue((root/"samples.sqlite").exists())
                self.assertFalse(log.exists(), log.read_text() if log.exists() else "")
            finally:
                proc.terminate()
                proc.wait(timeout=15)

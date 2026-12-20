"""Run both local services and fail fast if either exits."""
import signal
import subprocess
import sys
import time

children = []


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        for args in [["agent.py"], ["-m", "streamlit", "run", "app.py"]]:
            children.append(subprocess.Popen([sys.executable, *args]))
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise SystemExit(1)
    finally:
        for child in children:
            child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

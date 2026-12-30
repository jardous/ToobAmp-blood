"""Run the editor tests on an isolated display without touching the desktop."""
import os
import subprocess

with subprocess.Popen(["Xvfb", "-displayfd", "1", "-nolisten", "tcp"],
                      stdout=subprocess.PIPE, text=True) as server:
    try:
        display = int(server.stdout.readline())
        subprocess.run(["build/editor_test"], check=True, env=dict(os.environ, DISPLAY=f":{display}"))
    finally:
        server.terminate()

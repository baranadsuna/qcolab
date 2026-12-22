"""Check QColab's own Colab CLI install, as the panel does it, into a throw-away profile folder.

    python-qgis-ltr.bat tests/cli_install_check.py <empty folder>

Uses QGIS's Python for the venv and starts colab.exe with the QGIS environment, like the panel.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from qcolab.core import colab_cli  # noqa: E402

profile = sys.argv[1]
t = time.perf_counter()
exe = colab_cli.install_cli(profile, log=print)
print(f"install: {time.perf_counter() - t:.0f} s -> {exe}")
print("found:", colab_cli.find_cli(profile))
signed, text = colab_cli.ColabCli(exe).usage()
print("signed in:", signed, "| balance:", colab_cli.ColabCli(exe).balance(text))

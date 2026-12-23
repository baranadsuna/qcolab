"""Google's official Colab CLI (``google-colab-cli``) as QColab's way to Colab.

Why the CLI: it signs in with Google's own, already verified sign-in client, so every user can sign in
with their own Google account; nobody has to create a Google Cloud project or be added as a test user.
The consent page names "Google Cloud SDK" and asks for Colab, Google Cloud (cloud-platform), Drive
files opened by the app, and the e-mail address. The sign-in is kept by the CLI in the Windows
Credential Manager (or the OS keyring elsewhere) and is shared by every program that uses the CLI.

Where the CLI comes from, in this order:
1. the path saved in the QColab settings,
2. a private copy installed on first use in <QGIS profile>/colab-cli (a Python venv made with QGIS's
   own Python 3.12, then ``pip install google-colab-cli``); QColab and SiteScan 3D share this copy,
3. a ``colab`` command on PATH.

Google lists Linux and macOS as supported; on Windows it is not officially supported. QColab was
tested with google-colab-cli 0.8.1 on Windows 11.

Starting programs (for reviewers): this module is the only place where the plugin starts another program,
always through the class Program below. It uses Qt's QProcess with an argument list and no shell. (Bandit has
no rule for QProcess, so these starts are not in its report; that is why they are written down here.) The
program is either QGIS's own Python (private venv + pip with a pinned package) or a file that checked_exe()
accepts: a full path to a file named colab / colab.exe.
"""

import codecs
import io
import os
import re
import sys
import time

from qgis.PyQt.QtCore import QProcess, QProcessEnvironment

from .net import Cancelled, QColabError

CLI_PACKAGE = "google-colab-cli==0.8.1"
_URL = re.compile(r"https://accounts\.google\.com/\S+")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def private_dir(profile):
    return os.path.join(profile, "colab-cli")


def private_exe(profile):
    sub = "Scripts" if os.name == "nt" else "bin"
    name = "colab.exe" if os.name == "nt" else "colab"
    return os.path.join(private_dir(profile), sub, name)


def _on_path():
    """``colab`` from the PATH folders only (shutil.which would also look in the current folder)."""
    name = "colab.exe" if os.name == "nt" else "colab"
    for folder in os.get_exec_path():
        if os.path.isabs(folder) and os.path.isfile(os.path.join(folder, name)):
            return os.path.join(folder, name)
    return ""


def find_cli(profile, saved=""):
    for cand in (saved, private_exe(profile), _on_path()):
        if cand and os.path.isfile(cand):
            return cand
    return ""


def qgis_python():
    """The python.exe that belongs to the running QGIS (inside QGIS sys.executable is qgis-bin.exe)."""
    for base in (sys.base_prefix, sys.prefix, os.path.dirname(sys.executable)):
        for name in ("python.exe", "python3", "python"):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                return path
        for name in (f"python{sys.version_info.major}.{sys.version_info.minor}", "python3"):   # QGIS's version first
            path = os.path.join(base, "bin", name)
            if os.path.isfile(path):
                return path
    return sys.executable


def _dll_dirs(py):
    """Folders with the DLLs the Python at ``py`` needs but does not find by itself. QGIS / OSGeo4W
    keep sqlite3.dll and friends in <root>/bin and start Python from there; a venv made from
    <root>/apps/Python3xx/python.exe would not find them (sqlite3, which filelock needs, fails)."""
    found, folder = [], os.path.dirname(os.path.abspath(py))
    for _ in range(4):
        cand = os.path.join(folder, "bin")
        if os.path.isfile(os.path.join(cand, "sqlite3.dll")) and cand not in found:
            found.append(cand)
        folder = os.path.dirname(folder)
    return found


def _write_dll_pth(target, py):
    """A .pth file inside the private venv only: Python runs its import line at start-up."""
    site = os.path.join(target, "Lib", "site-packages")
    dirs = _dll_dirs(py) if os.name == "nt" else []
    if not dirs or not os.path.isdir(site):
        return
    line = ("import os; [os.add_dll_directory(d) for d in " + repr(dirs)
            + " if hasattr(os, 'add_dll_directory') and os.path.isdir(d)]\n")
    with open(os.path.join(site, "qgis_dlls.pth"), "w", encoding="utf-8") as f:
        f.write(line)


def _env(clean_python=True):
    """Environment for the CLI. QGIS sets PYTHONHOME / PYTHONPATH for its own Python; a program started
    from QGIS inherits them, and then the CLI's own Python cannot find its packages. They are removed."""
    env = dict(os.environ)
    if clean_python:
        for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__", "PYTHONSTARTUP",
                    "PYTHONUSERBASE", "VIRTUAL_ENV"):
            env.pop(key, None)
    if clean_python:
        env.update({"PYTHONNOUSERSITE": "1", "PIP_USER": "0"})   # never touch the user's own site-packages
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "NO_COLOR": "1", "TERM": "dumb",
                "COLUMNS": "200"})
    return env


def install_cli(profile, log=print, cancelled=lambda: False):
    """Make the private venv and pip-install the CLI into it. Returns the path of colab.exe.

    The pip step runs only inside the venv (``--require-virtualenv``, user site switched off), and the
    result is checked: the CLI package must be in the venv's own folder."""
    target = private_dir(profile)
    py = qgis_python()
    venv_py = os.path.join(target, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))
    log(f"Making a private Python environment for the Colab CLI with {py}")
    steps = [[py, "-m", "venv", target],
             [venv_py, "-m", "pip", "install", "--require-virtualenv", "--disable-pip-version-check", "-q",
              CLI_PACKAGE]]
    for i, cmd in enumerate(steps):
        if i == 1:
            log(f"Installing {CLI_PACKAGE} from PyPI (about 1-3 minutes)...")
        proc = Program(cmd[0], cmd[1:], _env(clean_python=i == 1))
        out = proc.wait(900, cancelled)
        if proc.returncode != 0:
            hint = "\nOn Debian or Ubuntu install the package python3-venv first." if "ensurepip" in out else ""
            raise QColabError("Installing the Colab CLI failed:\n" + out[-1500:] + hint)
        if i == 0:
            _write_dll_pth(target, py)
    # colab_cli is a namespace package (no __file__): ask the install record where it lives
    check = Program(venv_py, ["-c", "import sqlite3, importlib.metadata as m; "
                              "print(m.distribution('google-colab-cli').locate_file(''))"], _env())
    said = check.wait(120, cancelled)
    where = said.strip().splitlines()
    inside = (check.returncode == 0 and len(where) == 1
              and os.path.normcase(os.path.realpath(where[0])).startswith(os.path.normcase(os.path.realpath(target))))
    exe = private_exe(profile)
    if not inside or not os.path.isfile(exe):
        raise QColabError("The Colab CLI did not end up in its own folder:\n"
                          + said.strip()[-600:])
    log("Colab CLI installed.")
    return exe


class Program:
    """One running program: argument list, no shell, no console window, output and errors read as one text.
    Make it, use it and wait for it in the same (background) thread; no Qt event loop is needed."""

    def __init__(self, program, args, env, keep_stdin=False):
        self.lines = []
        self._part = ""
        self._decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")("replace"), translate=True)
        qenv = QProcessEnvironment()
        for key, value in env.items():
            if key and not key.startswith("="):
                qenv.insert(key, value)
        self.proc = QProcess()
        self.proc.setProcessEnvironment(qenv)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        if not keep_stdin:
            self.proc.setStandardInputFile(QProcess.nullDevice())
        self.proc.start(program, [str(a) for a in args])
        if not self.proc.waitForStarted(30000):
            raise QColabError(f"{os.path.basename(program)} did not start: {self.proc.errorString()}")

    @property
    def running(self):
        return self.proc.state() != QProcess.ProcessState.NotRunning

    @property
    def returncode(self):
        return self.proc.exitCode() if self.proc.exitStatus() == QProcess.ExitStatus.NormalExit else -1

    def _take(self, final=False):
        """The complete lines that arrived since the last call (with ``final`` also an unfinished one)."""
        *new, self._part = (self._part + self._decoder.decode(bytes(self.proc.readAll()), final)).split("\n")
        new = [ln + "\n" for ln in new]
        if final and self._part:
            new.append(self._part)
            self._part = ""
        self.lines += new
        return new

    def wait(self, timeout, cancelled=lambda: False, on_line=None, until=None):
        """Wait for the end, or for a line that ``until`` accepts, while watching Cancel. Returns the output."""
        deadline = time.monotonic() + timeout if timeout else None
        while True:
            running = self.running
            new = self._take(final=not running)
            for line in new:
                clean = _ANSI.sub("", line).rstrip()
                if on_line is not None and clean:
                    on_line(clean)
            if not running or (until is not None and any(until(ln) for ln in new)):
                return _ANSI.sub("", "".join(self.lines))
            if cancelled():
                self.kill()
                raise Cancelled("Cancelled.")
            if deadline and time.monotonic() > deadline:
                self.kill()
                raise QColabError("The Colab CLI did not answer in time.")
            if not self.proc.waitForReadyRead(200) and self.running:
                self.proc.waitForFinished(50)

    def write_line(self, text):
        self.proc.write((text + "\n").encode("utf-8"))
        self.proc.waitForBytesWritten(5000)
        self.proc.closeWriteChannel()

    def kill(self):
        if self.running:
            self.proc.kill()
            self.proc.waitForFinished(5000)


def checked_exe(path):
    """The program QColab may start: an existing file with a full path that is named colab / colab.exe.
    (A .bat or .cmd is refused: Windows would run it through the command shell.)"""
    if not path or not os.path.isfile(path):
        raise QColabError("The Colab CLI is not installed.")
    if not os.path.isabs(path) or os.path.basename(path).lower() not in ("colab", "colab.exe"):
        raise QColabError("This file is not the Colab CLI (colab.exe).")
    return path


class ColabCli:
    """Runs ``colab`` commands. Every method blocks: call it from a background task."""

    def __init__(self, exe, cancelled=lambda: False):
        self.exe = exe
        self.cancelled = cancelled

    def run(self, *args, timeout=600, check=True, on_line=None):
        proc = Program(checked_exe(self.exe), args, _env())
        out = proc.wait(timeout, self.cancelled, on_line=on_line)
        if check and proc.returncode != 0:
            if "authorization code" in out or "To authorize colab-cli" in out:
                raise QColabError("Not signed in to the Colab CLI. Press 'Sign in with Google' first.")
            raise QColabError(f"colab {args[0]} failed:\n{out.strip()[-1500:]}")
        return proc.returncode, out

    # -- account
    def usage(self):
        """(signed_in, text): `colab usage` succeeds only with a stored sign-in."""
        code, out = self.run("usage", timeout=90, check=False)
        if code != 0 and "To authorize colab-cli" not in out:
            raise QColabError("The Colab CLI did not start:\n" + out.strip()[-800:])
        return code == 0, out.strip()

    def balance(self, usage_text):
        m = re.search(r"balance:\s*([\d.,]+)\s*compute units", usage_text)
        return m.group(1) if m else ""

    def sign_in(self, open_url, ask_code, timeout=600):
        """Run the CLI's copy-paste sign-in: open Google's page, ask the user for the code, pass it on.

        ``ask_code(url)`` must return the code the user pasted, or '' to stop."""
        proc = Program(checked_exe(self.exe), ["usage"], _env(), keep_stdin=True)
        try:
            out = proc.wait(150, self.cancelled, until=_URL.search)
            found = _URL.search(out)
            if not found:
                if proc.returncode == 0:
                    return                               # already signed in
                raise QColabError("The Colab CLI did not show a sign-in address:\n" + out[-1500:])
            url = found.group(0)
            open_url(url)
            code = ask_code(url)
            if not code:
                raise Cancelled("Sign-in cancelled.")
            shown = len(proc.lines)
            proc.write_line(code.strip())
            proc.wait(120, self.cancelled)
            if proc.returncode != 0:
                raise QColabError("Google did not accept the code. Copy the whole code and try again.\n"
                                  + _ANSI.sub("", "".join(proc.lines[shown:]))[-600:])
        finally:
            proc.kill()

    def sign_out(self):
        self.run("logout", timeout=60, check=False)

    # -- machines and files
    def new(self, session, gpu=""):
        args = ["new", "-s", session] + (["--gpu", gpu] if gpu else [])
        return self.run(*args, timeout=600)[1]

    def stop(self, session):
        return self.run("stop", "-s", session, timeout=120, check=False)

    def upload(self, session, local, remote):
        return self.run("upload", "-s", session, local, remote, timeout=1800)[1]

    def download(self, session, remote, local):
        return self.run("download", "-s", session, remote, local, timeout=1800)[1]

    def exec_file(self, session, path, hours=2, on_line=None):
        """Run a .py file on the machine; returns (ok, output). Streams lines via ``on_line``."""
        code, out = self.run("exec", "-s", session, "-f", path, "--timeout", "0",
                             timeout=int(hours * 3600), check=False, on_line=on_line)
        return code == 0, out

"""Background tasks, so QGIS stays usable while Google and Colab answer.

Only network work runs in these threads (standard library: urllib, json, zipfile). Layers are
packed before the task starts and opened after it ends, both on the main thread.
"""

import os
import re
import threading
import time

from qgis.core import QgsTask
from qgis.PyQt.QtCore import pyqtSignal

from . import colab_cli, prompt_builder
from .colab_api import ColabClient, NoMachine, ScriptError
from .job import REMOTE_ROOT, remote_run_code, remote_setup_code
from .net import Cancelled, QColabError

STEPS = (
    ("account", "Google account"),
    ("machine", "Start a Colab machine"),
    ("send", "Send the layers and script"),
    ("install", "Prepare Python packages"),
    ("run", "Run the script"),
    ("results", "Bring the results back"),
)
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def clean(text):
    return _ANSI.sub("", text or "")


class SignInTask(QgsTask):
    open_url = pyqtSignal(str)

    def __init__(self, auth):
        super().__init__("QColab: Google sign-in", QgsTask.Flag.CanCancel)
        self.auth = auth
        self.error = ""

    def run(self):
        try:
            self.auth.sign_in(self.open_url.emit, timeout=300, cancelled=self.isCanceled)
            return True
        except Cancelled:
            self.error = "Sign-in cancelled."
        except QColabError as err:
            self.error = str(err)
        except Exception as err:  # noqa: BLE001 (show any surprise to the user instead of a crash)
            self.error = f"{type(err).__name__}: {err}"
        return False


class RunTask(QgsTask):
    """Start a machine, send the job, run it, bring the result back, stop the machine."""

    stage = pyqtSignal(str, str, str)     # step key, state (active/done/failed/skipped), note
    log = pyqtSignal(str)

    def __init__(self, auth, job_id, job_zip, run_dir, want, keep_machine=False):
        super().__init__("QColab: run on Google Colab", QgsTask.Flag.CanCancel)
        self.auth = auth
        self.job_id = job_id
        self.job_zip = job_zip
        self.run_dir = run_dir
        self.want = want                  # 'gpu', 'cpu' or 'gpu-then-cpu'
        self.keep_machine = keep_machine
        self.result_zip = ""
        self.error = ""
        self.error_detail = ""
        self.machine = ""
        self.seconds = {}
        self._step = None
        self._t = 0.0

    # -- step bookkeeping
    def _go(self, key, note=""):
        self._end("done")
        self._step, self._t = key, time.perf_counter()
        self.stage.emit(key, "active", note)

    def _end(self, state, note=""):
        if self._step:
            secs = round(time.perf_counter() - self._t, 1)
            self.seconds[self._step] = secs
            self.stage.emit(self._step, state, f"{note} · {secs:.0f} s" if note else f"{secs:.0f} s")
            self._step = None

    def run(self):
        colab = ColabClient(self.auth, cancelled=self.isCanceled)
        name = None
        try:
            self._go("account")
            self.auth.access_token()
            self.setProgress(5)

            self._go("machine")
            tier = colab.subscription_tier()
            choices = colab.machine_choices(self.want)
            if not choices:
                raise NoMachine("This Google account cannot get a "
                                f"{'GPU' if self.want == 'gpu' else 'Colab'} machine right now.")
            last = None
            for spec in choices:
                label = colab.label(spec)
                self.log.emit(f"Asking Colab for a {label} machine ({tier} plan)...")
                try:
                    name = colab.start_machine(spec)["name"]
                    self.machine = label
                    break
                except NoMachine as err:
                    last = err
                    self.log.emit(f"No {label} available now.")
            if name is None:
                if self.want == "gpu":
                    raise NoMachine("Colab has no free GPU for this account right now (Google limits free GPU "
                                    "time per day). Choose 'CPU' as the machine, or try again later.")
                raise NoMachine(f"Colab has no machine for this account right now: {last}")
            self.log.emit(f"Colab machine ready: {self.machine}")
            self._end("done", self.machine)
            self.setProgress(25)

            self._go("send")
            conn = colab.connection(name)
            colab.make_folder(conn, REMOTE_ROOT)
            remote_zip = f"{REMOTE_ROOT}/{self.job_id}.zip"
            colab.upload(conn, self.job_zip, remote_zip,
                         progress=lambda d, t: self.setProgress(25 + 15 * d / max(t, 1)))
            self.setProgress(40)

            session = f"{name}/sessions/qcolab"
            self._go("install")
            out = colab.run_code(session, remote_setup_code(self.job_id))
            for line in clean(out.get("stdout")).splitlines():
                self.log.emit("Colab: " + line)
            self.setProgress(50)

            self._go("run")
            out = colab.run_code(session, remote_run_code(self.job_id))
            remote_result = ""
            for line in clean(out.get("stdout")).splitlines():
                if line.startswith("QCOLAB_RESULT="):
                    remote_result = line.split("=", 1)[1].strip()
                else:
                    self.log.emit("Colab: " + line)
            if not remote_result:
                raise QColabError("The script ended but Colab did not report a result file.")
            self.setProgress(85)

            self._go("results")
            self.result_zip = os.path.join(self.run_dir, f"{self.job_id}_result.zip")
            colab.download(
                colab.connection(name),
                remote_result.lstrip("/"),
                self.result_zip,
                progress=lambda d, t: self.setProgress(85 + 15 * d / max(t, 1)) if t else None,
            )
            self._end("done")
            self.setProgress(100)
            return True
        except Cancelled:
            self.error = "Cancelled."
            self._end("failed", "cancelled")
        except ScriptError as err:
            self.error = f"Your script stopped with an error: {err}"
            self.error_detail = (clean(err.stdout).strip() + "\n" + clean(err.traceback_text)).strip()
            self._end("failed")
        except QColabError as err:
            self.error = str(err)
            self._end("failed")
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
            self._end("failed")
        finally:
            if name and not self.keep_machine:
                try:
                    colab.cancelled = lambda: False      # always stop the machine, even after Cancel
                    colab.stop_machine(name)
                    self.log.emit("Colab machine stopped (no quota is used any more).")
                except QColabError as err:
                    self.log.emit(f"Could not stop the Colab machine ({err}); Colab stops idle machines by itself.")
        return False


# ---------------------------------------------------------------------------------- Colab CLI route
class CliSignInTask(QgsTask):
    """Sign in through the Colab CLI's copy-paste flow; the panel asks the user for the code."""

    open_url = pyqtSignal(str)
    need_code = pyqtSignal(str)

    def __init__(self, cli):
        super().__init__("QColab: Google sign-in (Colab CLI)", QgsTask.Flag.CanCancel)
        self.cli = cli
        self.error = ""
        self.code = None
        self._got = threading.Event()

    def give_code(self, code):
        """Called by the panel (main thread) with the pasted code, or '' to stop."""
        self.code = code or ""
        self._got.set()

    def _ask(self, url):
        self.need_code.emit(url)
        while not self._got.wait(0.3):
            if self.isCanceled():
                return ""
        return self.code

    def run(self):
        try:
            self.cli.sign_in(self.open_url.emit, self._ask)
            ok, _ = self.cli.usage()
            if not ok:
                self.error = "The Colab CLI is still not signed in. Try again."
            return ok
        except Cancelled:
            self.error = "Sign-in cancelled."
        except QColabError as err:
            self.error = str(err)
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
        return False


class CliInstallTask(QgsTask):
    log = pyqtSignal(str)

    def __init__(self, profile):
        super().__init__("QColab: install the Colab CLI", QgsTask.Flag.CanCancel)
        self.profile = profile
        self.exe = ""
        self.error = ""

    def run(self):
        try:
            self.exe = colab_cli.install_cli(self.profile, self.log.emit, self.isCanceled)
            return True
        except QColabError as err:
            self.error = str(err)
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
        return False


class CliStatusTask(QgsTask):
    """Ask the CLI whether it is signed in (and the compute-unit balance) without blocking QGIS."""

    def __init__(self, cli):
        super().__init__("QColab: check the Colab CLI sign-in", QgsTask.Flag.Silent)
        self.cli = cli
        self.signed_in = False
        self.balance = ""
        self.error = ""

    def run(self):
        try:
            self.signed_in, text = self.cli.usage()
            self.balance = self.cli.balance(text) if self.signed_in else ""
        except Exception as err:  # noqa: BLE001
            self.signed_in = False
            self.error = str(err)
        return True


class SignOutTask(QgsTask):
    """Sign out of Colab CLI or OAuth without blocking the QGIS main thread."""

    def __init__(self, mode, cli=None, auth=None):
        super().__init__("QColab: Google sign-out", QgsTask.Flag.Silent)
        self.mode = mode
        self.cli = cli
        self.auth = auth
        self.error = ""

    def run(self):
        try:
            if self.mode == "cli" and self.cli is not None:
                self.cli.sign_out()
            elif self.auth is not None:
                self.auth.sign_out()
            return True
        except Exception as err:  # noqa: BLE001
            self.error = str(err)
            return False


class VerifyGeminiTask(QgsTask):
    """Validate a Gemini API key and auto-select the newest working model in the background."""

    def __init__(self, api_key, preferred=prompt_builder.DEFAULT_GEMINI_MODEL):
        super().__init__("QColab: checking Gemini API key", QgsTask.Flag.Silent)
        self.api_key = api_key
        self.preferred = preferred
        self.model = ""
        self.available = []
        self.error = ""

    def run(self):
        try:
            self.model, self.available = prompt_builder.verify_gemini_key(self.api_key, preferred=self.preferred)
            return True
        except QColabError as err:
            self.error = str(err)
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
        return False


class PromptCodeTask(QgsTask):
    """Generate a QColab Python script from a natural-language prompt via Gemini API."""

    log = pyqtSignal(str)

    def __init__(self, prompt, layer_schemas, api_key, model=prompt_builder.DEFAULT_GEMINI_MODEL):
        super().__init__("QColab: generating Python script with Gemini", QgsTask.Flag.CanCancel)
        self.prompt = prompt
        self.layer_schemas = layer_schemas
        self.api_key = api_key
        self.model = model
        self.used_model = model
        self.script = None
        self.transient_busy = False
        self.error = ""

    def run(self):
        try:
            self.script = prompt_builder.generate_with_gemini(
                self.prompt, self.layer_schemas, self.api_key, model=self.model,
                cancelled=self.isCanceled, log=self.log.emit,
            )
            self.used_model = getattr(self.script, "used_model", self.model)
            return True
        except Cancelled:
            self.error = "Cancelled."
        except prompt_builder.GeminiBusyError as err:
            self.transient_busy = True
            self.error = str(err)
        except QColabError as err:
            self.error = str(err)
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
        return False


class CliRunTask(QgsTask):
    """Same job as RunTask, through the Colab CLI: new -> upload -> exec -> download -> stop."""

    stage = pyqtSignal(str, str, str)
    log = pyqtSignal(str)

    def __init__(self, cli, job_id, job_zip, run_dir, want, gpu_type="T4"):
        super().__init__("QColab: run on Google Colab (CLI)", QgsTask.Flag.CanCancel)
        self.cli = cli
        self.job_id = job_id
        self.job_zip = job_zip
        self.run_dir = run_dir
        self.want = want
        self.gpu_type = gpu_type or "T4"
        self.result_zip = ""
        self.error = ""
        self.error_detail = ""
        self.machine = ""
        self.seconds = {}
        self._step = None
        self._t = 0.0

    _go = RunTask._go
    _end = RunTask._end

    def _exec(self, session, name, code, stream_filter=True):
        path = os.path.join(self.run_dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(code)
        streamed = []

        def _on_line(line):
            if not line.strip() or line.startswith("[colab]"):
                return
            streamed.append(line)
            if stream_filter and line.startswith("QCOLAB_RESULT="):
                return
            self.log.emit("Colab: " + line)

        ok, out = self.cli.exec_file(session, path, on_line=_on_line)
        lines = streamed or [ln for ln in clean(out).splitlines() if ln.strip() and not ln.startswith("[colab]")]
        if not ok:
            raise ScriptError("the code on Colab stopped with an error", "\n".join(lines[-25:]), "")
        return lines

    def run(self):
        self.cli.cancelled = self.isCanceled
        session = "qcolab-" + self.job_id.replace("_", "-")
        started = False
        try:
            self._go("account")
            ok, text = self.cli.usage()
            if not ok:
                raise QColabError("Not signed in to the Colab CLI. Press 'Sign in with Google' first.")
            bal = self.cli.balance(text)
            if bal:
                self.log.emit(f"Colab compute units left: {bal}")
            self.setProgress(5)

            self._go("machine")
            g = self.gpu_type
            tries = {"gpu": [g], "cpu": [""], "gpu-then-cpu": [g, ""]}[self.want]
            last = None
            for gpu in tries:
                label = f"GPU {gpu}" if gpu else "CPU"
                self.log.emit(f"Asking Colab for a {label} machine...")
                try:
                    self.cli.new(session, gpu)
                    started, self.machine = True, label
                    break
                except QColabError as err:
                    last = err
                    self.log.emit(f"No {label} machine now: {str(err).splitlines()[-1][:200]}")
            if not started:
                raise NoMachine(f"Colab gave no machine: {last}")
            self.log.emit(f"Colab machine ready: {self.machine}")
            self._end("done", self.machine)
            self.setProgress(25)

            self._go("send")
            self.cli.upload(session, self.job_zip, f"content/{self.job_id}.zip")   # /content exists already
            self.setProgress(40)

            self._go("install")
            move = (f"import os, shutil\nos.makedirs('/{REMOTE_ROOT}', exist_ok=True)\n"
                    f"shutil.move('/content/{self.job_id}.zip', '/{REMOTE_ROOT}/{self.job_id}.zip')\n")
            self._exec(session, "colab_setup.py", move + remote_setup_code(self.job_id))
            self.setProgress(50)

            self._go("run")
            remote_result = ""
            for line in self._exec(session, "colab_run.py", remote_run_code(self.job_id)):
                if line.startswith("QCOLAB_RESULT="):
                    remote_result = line.split("=", 1)[1].strip()
            if not remote_result:
                raise QColabError("The script ended but Colab did not report a result file.")
            self.setProgress(85)

            self._go("results")
            self.result_zip = os.path.join(self.run_dir, f"{self.job_id}_result.zip")
            self.cli.download(session, remote_result, self.result_zip)
            if not os.path.isfile(self.result_zip):
                raise QColabError("The result file did not arrive.")
            self._end("done")
            self.setProgress(100)
            return True
        except Cancelled:
            self.error = "Cancelled."
            self._end("failed", "cancelled")
        except ScriptError as err:
            self.error = "Your script stopped with an error."
            self.error_detail = err.traceback_text
            self._end("failed")
        except QColabError as err:
            self.error = str(err)
            self._end("failed")
        except Exception as err:  # noqa: BLE001
            self.error = f"{type(err).__name__}: {err}"
            self._end("failed")
        finally:
            if started:
                self.cli.cancelled = lambda: False
                code, out = self.cli.stop(session)
                self.log.emit("Colab machine stopped (no compute units are used any more)." if code == 0
                              else f"Could not stop the Colab machine: {clean(out).strip()[-200:]}")
        return False

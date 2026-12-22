"""Talking to Google Colab through Google's Colab API (``colaboratory.googleapis.com``).

Three kinds of calls are used:

* **Machines** ("runtimes") and **code** go through the Colab MCP endpoint, a JSON-RPC service over
  HTTPS: ``list_runtime_specs``, ``create_runtime``, ``get_runtime``, ``execute_code``,
  ``delete_runtime``.
* **Files** go straight to the machine's Jupyter server (``connectionInfo.url`` plus the header
  ``X-Colab-Runtime-Proxy-Token``): ``PUT api/contents/...`` uploads, ``GET files/...`` downloads.

Every call is made with the user's own Google sign-in, so the machine belongs to the user's own
Colab account and uses that account's free (or paid) quota.
"""

import base64
import json
import os
import time
import uuid

from .net import Cancelled, QColabError, http, http_download

MCP_URL = "https://colaboratory.googleapis.com/mcp"
GPU_ORDER = ("T4", "L4", "A100", "H100")   # cheapest first


class NoMachine(QColabError):
    """Colab has no machine of the wanted kind for this account right now."""


class ColabClient:
    def __init__(self, auth, cancelled=lambda: False):
        self.auth = auth
        self.cancelled = cancelled
        self._rpc_id = 0

    def _check(self):
        if self.cancelled():
            raise Cancelled("Cancelled.")

    # -- one MCP call
    def call(self, tool, args, timeout=660):
        self._rpc_id += 1
        msg = {"jsonrpc": "2.0", "id": self._rpc_id, "method": "tools/call",
               "params": {"name": tool, "arguments": args}}
        status, hdrs, body = http(MCP_URL, json.dumps(msg).encode(), {
            "Authorization": "Bearer " + self.auth.access_token(),
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"}, method="POST", timeout=timeout)
        text = body.decode("utf-8", "replace")
        if status == 403 and "SERVICE_DISABLED" in text:
            raise QColabError("The Colab API is not enabled for QColab's Google Cloud project.")
        if status != 200:
            raise QColabError(f"Colab API {tool}: HTTP {status}: {text[:300]}")
        ctype = hdrs.get("Content-Type", hdrs.get("content-type", ""))
        reply = None
        if "text/event-stream" in ctype:
            for line in text.splitlines():
                if line.startswith("data:"):
                    try:
                        m = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if m.get("id") == self._rpc_id:
                        reply = m
        else:
            reply = json.loads(text)
        if reply is None:
            raise QColabError(f"Colab API {tool}: empty answer")
        if "error" in reply:
            raise QColabError(f"Colab API {tool}: {reply['error'].get('message', reply['error'])}")
        result = reply.get("result", {})
        if result.get("isError"):
            txt = " ".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
            raise QColabError(f"Colab API {tool}: {txt[:500]}")
        if "structuredContent" in result:
            return result["structuredContent"]
        for c in result.get("content", []):
            if c.get("type") == "text":
                try:
                    return json.loads(c["text"])
                except ValueError:
                    return {"text": c["text"]}
        return {}

    # -- machines
    def subscription_tier(self):
        tier = self.call("get_subscription", {}).get("tier", "")
        return tier.replace("SUBSCRIPTION_TIER_", "").lower() or "unknown"

    def machine_choices(self, want):
        """Machine specs to try, in order. ``want`` is 'gpu', 'cpu' or 'gpu-then-cpu'."""
        specs = [s for s in self.call("list_runtime_specs", {}).get("runtimeSpecs", []) if s.get("eligible")]

        def kind(s):
            return s.get("key", {}).get("variant")

        def gpu_rank(s):
            k = s.get("key", {})
            acc = k.get("accelerator", "")
            return (GPU_ORDER.index(acc) if acc in GPU_ORDER else len(GPU_ORDER), k.get("shape") != "SHAPE_STANDARD")

        gpus = sorted([s for s in specs if kind(s) == "VARIANT_GPU"], key=gpu_rank)
        cpus = sorted([s for s in specs if kind(s) == "VARIANT_CPU"],
                      key=lambda s: s.get("key", {}).get("shape") != "SHAPE_STANDARD")
        if want == "gpu":
            return gpus
        if want == "cpu":
            return cpus
        return gpus + cpus

    @staticmethod
    def label(spec):
        k = spec.get("key", {})
        return f"GPU {k.get('accelerator')}" if k.get("variant") == "VARIANT_GPU" else "CPU"

    def start_machine(self, spec):
        """Create a runtime; the same requestId is retried so a slow start is not created twice."""
        req = str(uuid.uuid4())
        for attempt in range(6):
            self._check()
            try:
                return self.call("create_runtime", {"runtime": {"runtimeSpec": spec.get("key", spec)},
                                                    "requestId": req})
            except QColabError as err:
                msg = str(err)
                if "DEADLINE_EXCEEDED" in msg or "UNAVAILABLE" in msg:
                    continue
                if "RESOURCE_EXHAUSTED" in msg and attempt < 5:
                    time.sleep(2 ** attempt)
                    continue
                if "precondition" in msg.lower():
                    raise NoMachine(msg) from err
                raise
        raise QColabError("The Colab machine did not start in time.")

    def stop_machine(self, name):
        self.call("delete_runtime", {"name": name, "allowMissing": True}, timeout=120)

    def connection(self, name):
        info = self.call("get_runtime", {"name": name}).get("connectionInfo") or {}
        if not info.get("url"):
            raise QColabError("The Colab machine has no address yet.")
        return info["url"].rstrip("/"), info["token"]

    # -- files
    def make_folder(self, conn, path):
        url, tok = conn
        part = ""
        for seg in path.strip("/").split("/"):
            part = f"{part}/{seg}" if part else seg
            http(f"{url}/api/contents/{part}", json.dumps({"type": "directory"}).encode(),
                 {"X-Colab-Runtime-Proxy-Token": tok, "Content-Type": "application/json"}, method="PUT")

    def upload(self, conn, local, remote, chunk=32 << 20, progress=lambda done, total: None):
        """Upload a local file in pieces of ``chunk`` bytes (Jupyter's chunked contents API)."""
        url, tok = conn
        size = os.path.getsize(local)
        with open(local, "rb") as fh:
            n = 0
            while True:
                self._check()
                piece = fh.read(chunk)
                n += 1
                last = fh.tell() >= size
                body = {"type": "file", "format": "base64", "content": base64.b64encode(piece).decode()}
                if size > chunk:
                    body["chunk"] = -1 if last else n
                status, _, txt = http(f"{url}/api/contents/{remote}", json.dumps(body).encode(),
                                      {"X-Colab-Runtime-Proxy-Token": tok, "Content-Type": "application/json"},
                                      method="PUT", timeout=300)
                if status not in (200, 201):
                    raise QColabError(f"Sending {os.path.basename(local)} failed: HTTP {status} {txt[:200]!r}")
                progress(fh.tell(), size)
                if last:
                    break

    def download(self, conn, remote, local, progress=None):
        url, tok = conn
        status, _ = http_download(
            f"{url}/files/{remote}", local,
            headers={"X-Colab-Runtime-Proxy-Token": tok},
            timeout=600, progress=progress, cancelled=self.cancelled,
        )
        if status != 200:
            if os.path.exists(local):
                try:
                    os.remove(local)
                except OSError:
                    pass
            raise QColabError(f"Getting {remote} back failed: HTTP {status}")

    # -- code
    def run_code(self, session, code, max_hours=2):
        """Run Python code on the machine and return {'stdout': ..., ...}.

        One call waits at most ~10 minutes; for longer code the same executionId is asked again,
        which waits for the same run instead of starting a new one."""
        exe = str(uuid.uuid4())
        for _ in range(int(max_hours * 6) + 1):
            self._check()
            try:
                res = self.call("execute_code", {"session": session, "code": code, "executionId": exe})
            except QColabError as err:
                if "DEADLINE_EXCEEDED" in str(err) or "UNAVAILABLE" in str(err):
                    continue
                raise
            err = res.get("executionError")
            if err:
                tb = "\n".join(err.get("traceback", [])[-8:])
                raise ScriptError(f"{err.get('name')}: {err.get('value')}", tb, res.get("stdout") or "")
            return res
        raise QColabError("The code on Colab did not finish in time.")


class ScriptError(QColabError):
    """The Python code on Colab raised an error."""

    def __init__(self, message, traceback_text="", stdout=""):
        super().__init__(message)
        self.traceback_text = traceback_text
        self.stdout = stdout

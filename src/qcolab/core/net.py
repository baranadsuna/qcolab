"""Small HTTP helper shared by the sign-in and the Colab client.

Only the Python standard library is used, so QColab needs nothing extra installed in QGIS.
``ssl`` is imported here on purpose: importing it once on the main thread loads its native DLL
before any worker thread needs it.
"""

import ssl  # noqa: F401  (load the native module on the main thread)
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "QColab-QGIS-plugin"


class QColabError(RuntimeError):
    """Any problem the user should read about (sign-in, network, Colab, the script)."""


class Cancelled(QColabError):
    """The user pressed Cancel."""


SECRET_HEADERS = ("Authorization", "X-goog-api-key", "X-colab-runtime-proxy-token")   # as urllib spells them


def _check_url(url):
    """Only encrypted addresses; plain http is allowed for this computer itself (used by the tests)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")):
        raise QColabError(f"Refused an address that is not https: {parts.scheme}://{parts.hostname}")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follows redirects to https only and never hands a key or token to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            for name in SECRET_HEADERS:
                new.remove_header(name)
        return new


_OPENER = urllib.request.build_opener(_SafeRedirect)


def http(url, data=None, headers=None, method=None, timeout=60, tries=3):
    """Return (status, headers dict, body bytes).

    HTTP error answers are returned like normal answers; network problems (timeouts, resets,
    SSL handshakes) are tried again and raise :class:`QColabError` in the end."""
    _check_url(url)
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    for attempt in range(tries):
        try:
            with _OPENER.open(req, timeout=timeout) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers or {}), err.read()
        except OSError as err:
            if attempt == tries - 1:
                raise QColabError(f"Network error: {err}") from err
            time.sleep(2.0 * (attempt + 1))
    raise QColabError("Network error")


def http_download(url, local_path, headers=None, timeout=600, tries=3, chunk_size=1 << 20,
                  progress=None, cancelled=lambda: False):
    """Stream an HTTP GET response straight to ``local_path`` without holding large files in RAM."""
    _check_url(url)
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, method="GET")
    for attempt in range(tries):
        try:
            with _OPENER.open(req, timeout=timeout) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                with open(local_path, "wb") as fh:
                    while True:
                        if cancelled():
                            raise Cancelled("Cancelled.")
                        buf = resp.read(chunk_size)
                        if not buf:
                            break
                        fh.write(buf)
                        done += len(buf)
                        if progress is not None:
                            progress(done, total)
                return resp.status, dict(resp.headers)
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers or {})
        except Cancelled:
            raise
        except OSError as err:
            if attempt == tries - 1:
                raise QColabError(f"Network error: {err}") from err
            time.sleep(2.0 * (attempt + 1))
    raise QColabError("Network error")

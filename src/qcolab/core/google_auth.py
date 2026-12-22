"""Google sign-in for QColab (OAuth 2.0 for installed apps, loopback redirect + PKCE).

How it works, in plain words:

1. QColab opens Google's sign-in page in the user's own browser.
2. The user picks their Google account and allows "Google Colab" access.
3. Google sends the browser back to a tiny web server QColab runs on 127.0.0.1 (this computer only),
   with a one-time code in the address.
4. QColab trades that code for a *refresh token* and keeps only that token, protected (see
   secret_store.py), in the QGIS profile folder. QColab never sees the Google password.

The only permission asked for is ``https://www.googleapis.com/auth/colaboratory``.
"""

import base64
import hashlib
import http.server
import json
import os
import secrets
import time
import urllib.parse

from . import secret_store
from .net import Cancelled, QColabError, http

COLAB_SCOPE = "https://www.googleapis.com/auth/colaboratory"
BUNDLED_CLIENT = os.path.join(os.path.dirname(__file__), "oauth_client.json")


def load_client(path=None):
    """Read an OAuth "Desktop app" client file.

    Accepts the file exactly as Google Cloud Console downloads it (``{"installed": {...}}``) or a flat
    dict. Returns None when no client file exists."""
    path = path or BUNDLED_CLIENT
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data = data.get("installed") or data.get("web") or data
    for key in ("client_id", "client_secret"):
        if not data.get(key):
            raise QColabError(f"The OAuth client file has no '{key}': {path}")
    return {
        "client_id": data["client_id"],
        "client_secret": data["client_secret"],
        "auth_uri": data.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
        "token_uri": data.get("token_uri", "https://oauth2.googleapis.com/token"),
        "scopes": data.get("scopes") or [COLAB_SCOPE],
    }


_DONE_PAGE = """<!doctype html><meta charset="utf-8"><title>QColab</title>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;line-height:1.5">
<h2>{title}</h2><p>{text}</p></body>"""


class GoogleAuth:
    """Keeps the user's Google sign-in for Colab: refresh token on disk, access token in memory."""

    def __init__(self, token_path, client):
        self.token_path = token_path
        self.client = client
        self._access = None
        self._expiry = 0.0

    # -- state
    def _stored(self):
        try:
            return json.loads(secret_store.load(self.token_path) or "{}")
        except ValueError:
            return {}

    def signed_in(self):
        return bool(self._stored().get("refresh_token"))

    def account(self):
        """The e-mail address of the signed-in account if Google told us, else ''."""
        return self._stored().get("email", "")

    # -- sign in / out
    def sign_in(self, open_url, timeout=300, cancelled=lambda: False):
        """Open Google's page with ``open_url(url)`` and wait (at most ``timeout`` s) for the answer."""
        if not self.client:
            raise QColabError("No Google OAuth client is set up for QColab.")
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(24)
        answer = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (name given by http.server)
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if query.get("state", [""])[0] == state:      # anything else is not Google's answer: ignored
                    answer.update({k: v[0] for k, v in query.items()})
                ok = "code" in query and query.get("state", [""])[0] == state
                page = _DONE_PAGE.format(
                    title="QColab is connected to Google Colab." if ok else "Sign-in was not completed.",
                    text="You can close this tab and go back to QGIS." if ok else "Go back to QGIS and try again.")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page.encode("utf-8"))

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_address[1]}"
        url = self.client["auth_uri"] + "?" + urllib.parse.urlencode({
            "client_id": self.client["client_id"], "redirect_uri": redirect, "response_type": "code",
            "scope": " ".join(self.client["scopes"] + ["openid", "email"]),
            "access_type": "offline", "prompt": "consent select_account",
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
        try:
            open_url(url)
            deadline = time.time() + timeout
            while not answer and time.time() < deadline:
                if cancelled():
                    raise Cancelled("Sign-in cancelled.")
                server.handle_request()
        finally:
            server.server_close()
        if not answer:
            raise QColabError("Google's sign-in page gave no answer in time. Try again.")
        if "error" in answer:
            raise QColabError(f"Google sign-in was refused: {answer['error']}")
        if answer.get("state") != state:
            raise QColabError("Google sign-in answer did not match (state). Try again.")
        tok = self._token_request({"code": answer["code"], "code_verifier": verifier,
                                   "redirect_uri": redirect, "grant_type": "authorization_code"})
        if "refresh_token" not in tok:
            raise QColabError("Google did not return a refresh token. Try again.")
        granted = tok.get("scope", "")
        if COLAB_SCOPE not in granted.split():
            raise QColabError("Google Colab access was not allowed on the consent page. "
                              "Sign in again and tick the Colab permission.")
        secret_store.save(self.token_path, json.dumps({
            "refresh_token": tok["refresh_token"], "scope": granted,
            "email": _email_from_id_token(tok.get("id_token", "")),
            "created": time.strftime("%Y-%m-%dT%H:%M:%S")}))
        self._keep(tok)

    def sign_out(self):
        """Revoke the token at Google (best effort) and forget it here."""
        tok = self._stored().get("refresh_token")
        if tok:
            try:
                http("https://oauth2.googleapis.com/revoke", urllib.parse.urlencode({"token": tok}).encode(),
                     {"Content-Type": "application/x-www-form-urlencoded"}, timeout=20, tries=1)
            except QColabError:
                pass
        if os.path.exists(self.token_path):
            os.remove(self.token_path)
        self._access, self._expiry = None, 0.0

    # -- tokens
    def _token_request(self, fields):
        fields = dict(fields, client_id=self.client["client_id"], client_secret=self.client["client_secret"])
        status, _, body = http(self.client["token_uri"], urllib.parse.urlencode(fields).encode(),
                               {"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            data = {}
        if status != 200:
            reason = data.get("error_description") or data.get("error") or f"HTTP {status}"
            raise QColabError(f"Google token request failed: {reason}")
        return data

    def _keep(self, tok):
        self._access = tok["access_token"]
        self._expiry = time.time() + float(tok.get("expires_in", 3600)) - 120

    def access_token(self):
        if self._access and time.time() < self._expiry:
            return self._access
        refresh = self._stored().get("refresh_token")
        if not refresh:
            raise QColabError("Not signed in to Google. Press 'Sign in with Google' first.")
        try:
            self._keep(self._token_request({"refresh_token": refresh, "grant_type": "refresh_token"}))
        except QColabError as err:
            if "invalid_grant" in str(err) or "expired or revoked" in str(err):
                if os.path.exists(self.token_path):
                    os.remove(self.token_path)
                raise QColabError("The Google sign-in has expired. Sign in again.") from err
            raise
        return self._access


def _email_from_id_token(id_token):
    """Read the e-mail claim from Google's ID token (received straight from Google over HTTPS)."""
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload)).get("email", "")
    except (IndexError, ValueError):
        return ""

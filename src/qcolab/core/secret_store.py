"""Keeps the user's own secrets (Gemini key, Google refresh token) on their own computer.

Windows: the value is encrypted with the Windows Data Protection API (DPAPI). Only the same Windows user on
the same computer can read it again; a copied file is useless elsewhere.
Linux / macOS: the value goes to a file only the user may read (mode 0600), like Google's own tools do.

Nothing here is ever sent anywhere, logged or packaged.
"""

import base64
import os

MARK = "qcolab-dpapi-1:"


def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    func = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    func.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                     wintypes.DWORD, ctypes.POINTER(Blob)]
    func.restype = wintypes.BOOL
    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    if not func(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out)):    # 0x1 = never show a window
        raise OSError(ctypes.get_last_error(), "Windows could not protect or open the stored secret.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def save(path, text):
    """Store ``text`` at ``path``. The file is created private and replaced in one step."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.name == "nt":
        text = MARK + base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")
    part = path + ".part"
    if os.path.exists(part):
        os.remove(part)
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(part, path)


def load(path):
    """The stored text, or '' when there is none or this user cannot open it.

    A file written unprotected by an older version is read once more and protected right away."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, ValueError):
        return ""
    if text.startswith(MARK):
        try:
            return _dpapi(base64.b64decode(text[len(MARK):]), False).decode("utf-8")
        except (OSError, ValueError, AttributeError):
            return ""
    if text and os.name == "nt":
        try:
            save(path, text)
        except OSError:
            pass
    return text


def delete(path):
    if os.path.exists(path):
        os.remove(path)

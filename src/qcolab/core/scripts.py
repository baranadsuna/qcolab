"""QColab scripts: ordinary Python files with a few ``# @`` header lines.

Header lines (all optional)::

    # @name   Buffer features
    # @about  One or two sentences shown in the panel.
    # @inputs vector            (none, vector, raster, any; add "+" for one or more: vector+)
                              (raster&vector: exactly one of each; the raster is INPUTS[0])
    # @gpu    no                (yes: the script profits from a GPU; no: a CPU machine is enough)
    # @pip    geopandas rasterio
    # @param  distance 50 | Buffer distance (metres)
    # @result What comes back, in one sentence.

Turkish texts for the panel's TR language (optional): ``@name_tr``, ``@about_tr``, ``@result_tr`` and
``@param_tr distance | Tampon mesafesi (metre)``.

A ``@param`` default decides the field type: whole number, decimal number, true/false or text.

When the script runs on Colab these names already exist:

* ``INPUTS``      list of file paths, one per layer sent (vector: .gpkg, raster: .tif)
* ``INPUT``       the first of them (or None)
* ``INPUT_NAMES`` the QGIS layer names, in the same order
* ``PARAMS``      dict of the parameter values typed in the panel
* ``OUTPUT_DIR``  folder; every file written here comes back to QGIS, map files open as layers
* ``CRS``         the CRS the layers were sent in, e.g. "EPSG:5253"
"""

import os
import re

SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts")
_TAG = re.compile(r"^#\s*@(\w+)\s*(.*)$")
_PIP_OK = re.compile(r"^[A-Za-z0-9_.\-\[\],<>=!~]+$")


class Param:
    def __init__(self, key, default, label):
        self.key = key
        self.label = label or key
        self.label_tr = ""
        self.default = default
        low = default.lower()
        if low in ("true", "false", "yes", "no"):
            self.kind = "bool"
        elif re.fullmatch(r"-?\d+", default):
            self.kind = "int"
        elif re.fullmatch(r"-?(\d+\.\d*|\.\d+|\d+)([eE]-?\d+)?", default):
            self.kind = "float"
        else:
            self.kind = "text"

    def text(self, lang="en"):
        return self.label_tr if lang == "tr" and self.label_tr else self.label

    def convert(self, text):
        """The value typed in the panel as the right Python type; ValueError if it does not fit."""
        text = str(text).strip()
        if self.kind == "bool":
            return text.lower() in ("true", "yes", "1")
        if self.kind == "int":
            return int(text)
        if self.kind == "float":
            return float(text.replace(",", "."))
        return text


class Script:
    def __init__(self, code, path=""):
        self.path = path
        self.code = code
        self.name = os.path.splitext(os.path.basename(path))[0] if path else "Custom script"
        self.about = ""
        self.result = ""
        self.tr = {"name": "", "about": "", "result": ""}
        self.inputs = "any+"
        self.gpu = False
        self.pip = []
        self.params = []
        for line in code.splitlines():
            m = _TAG.match(line.strip())
            if not m:
                continue
            tag, value = m.group(1).lower(), m.group(2).strip()
            if tag == "name":
                self.name = value
            elif tag == "about":
                self.about = (self.about + " " + value).strip()
            elif tag == "result":
                self.result = (self.result + " " + value).strip()
            elif tag in ("name_tr", "about_tr", "result_tr"):
                key = tag[:-3]
                self.tr[key] = value if key == "name" else (self.tr[key] + " " + value).strip()
            elif tag == "param_tr":
                key, _, label = value.partition("|")
                for p in self.params:
                    if p.key == key.strip():
                        p.label_tr = label.strip()
            elif tag == "inputs":
                self.inputs = value.lower() or "any+"
            elif tag == "gpu":
                self.gpu = value.lower() in ("yes", "true", "1")
            elif tag == "pip":
                self.pip += [p for p in value.split() if p]
            elif tag == "param":
                left, _, label = value.partition("|")
                parts = left.split(None, 1)
                if parts:
                    self.params.append(Param(parts[0], parts[1].strip() if len(parts) > 1 else "", label.strip()))

    # -- texts in the panel language
    def text(self, what, lang="en"):
        """'name', 'about' or 'result' in ``lang`` (falls back to English)."""
        if lang == "tr" and self.tr.get(what):
            return self.tr[what]
        return getattr(self, what)

    # -- input rules
    @property
    def input_kind(self):
        return "pair" if self.inputs in ("raster&vector", "vector&raster") else self.inputs.rstrip("+")

    @property
    def many_inputs(self):
        return self.inputs.endswith("+")

    def check_inputs(self, kinds):
        """``kinds`` = list of 'vector'/'raster' for the layers ticked. Returns an error text or ''."""
        kind = self.input_kind
        if kind == "none":
            return ""
        if kind == "pair":
            return "" if sorted(kinds) == ["raster", "vector"] else \
                "This script needs exactly one raster layer and one vector layer."
        if not kinds:
            return f"This script needs a {kind if kind != 'any' else 'map'} layer. Tick one in 'Layers to send'."
        if not self.many_inputs and len(kinds) > 1:
            return "This script uses only one layer. Tick just one."
        if kind in ("vector", "raster") and any(k != kind for k in kinds):
            return f"This script works with {kind} layers only."
        return ""

    def check_pip(self):
        bad = [p for p in self.pip if not _PIP_OK.match(p)]
        return f"Not a valid package name in @pip: {', '.join(bad)}" if bad else ""


def bundled():
    """The example scripts shipped with QColab, sorted by file name."""
    out = []
    if os.path.isdir(SCRIPTS_DIR):
        for fn in sorted(os.listdir(SCRIPTS_DIR)):
            if fn.endswith(".py") and not fn.startswith("_"):
                path = os.path.join(SCRIPTS_DIR, fn)
                with open(path, encoding="utf-8") as fh:
                    out.append(Script(fh.read(), path))
    return out

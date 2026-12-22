"""Offline tests for QColab (no Google account needed). Run with the QGIS Python:

    python-qgis-ltr.bat tests/test_offline.py

Checks: script headers, prompt translator (EN/TR) + layer name matching + Gemini output parser,
layer packing (vector + raster, EPSG:5253, resampling), Colab setup/run execution, result unpacking,
Zip Slip protection, runs cleanup, streaming HTTP download, and the simplified panel UI (EN/TR).
"""

import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from osgeo import gdal, osr  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry,  # noqa: E402
                       QgsPointXY, QgsProject, QgsRasterLayer, QgsVectorLayer)

app = QgsApplication([], True)
app.initQgis()

from qcolab.core import job, net, prompt_builder, scripts  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


# 1. bundled scripts parse
bundled = scripts.bundled()
check("five bundled scripts", len(bundled) == 5, ", ".join(s.name for s in bundled))
by = {os.path.basename(s.path): s for s in bundled}
buf = by["01_buffer_geopandas.py"]
check("buffer header", buf.input_kind == "vector" and not buf.many_inputs and not buf.gpu
      and [p.key for p in buf.params] == ["distance", "segments", "dissolve"]
      and [p.kind for p in buf.params] == ["int", "int", "bool"])
ndvi = by["02_ndvi_rasterio.py"]
check("ndvi header", ndvi.pip == ["rasterio"] and ndvi.input_kind == "raster")
check("check_inputs", buf.check_inputs([]) and buf.check_inputs(["raster"]) and not buf.check_inputs(["vector"])
      and buf.check_inputs(["vector", "vector"]) and not by["09_check_machine.py"].check_inputs([]))
check("Turkish texts and result lines", buf.text("name", "tr").startswith("Nesnelerin")
      and buf.text("name", "en") == "Draw buffers around features" and buf.params[0].text("tr").startswith("Tampon")
      and all(s.result and s.tr["result"] for s in bundled) and bundled[0] is buf, buf.text("result", "tr"))
check("bad pip name refused", scripts.Script("# @pip numpy;rm\n").check_pip() != "")
p = scripts.Param("x", "2.5", "")
check("float param", p.kind == "float" and p.convert("3,5") == 3.5)

# 2. layers (real PyQGIS memory/GeoTIFF fixtures)
tmp = tempfile.mkdtemp(prefix="qcolab_test_")
vl = QgsVectorLayer("Point?crs=EPSG:4326&field=name:string", "Tire buildings", "memory")
feats = []
for i, (x, y) in enumerate([(27.735, 38.089), (27.74, 38.09), (27.73, 38.085)]):
    f = QgsFeature(vl.fields())
    f.setAttributes([f"p{i}"])
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    feats.append(f)
vl.dataProvider().addFeatures(feats)
QgsProject.instance().addMapLayer(vl)

tif = os.path.join(tmp, "src.tif")
ds = gdal.GetDriverByName("GTiff").Create(tif, 20, 10, 4, gdal.GDT_UInt16)
ds.SetGeoTransform((27.73, 0.0005, 0, 38.09, 0, -0.0005))
srs = osr.SpatialReference()
srs.ImportFromEPSG(4326)
ds.SetProjection(srs.ExportToWkt())
for b in range(1, 5):
    ds.GetRasterBand(b).Fill(1000 * b)
ds = None
rl = QgsRasterLayer(tif, "image", "gdal")
check("test raster valid", rl.isValid())
QgsProject.instance().addMapLayer(rl)

# 2b. natural-language prompt translator + layer matching + Gemini code validator
tr_prompt = "binalar katmanlarını görüyosun hepsinin etrafına 10m lik buffer çiz"
s_tr = prompt_builder.translate_locally(tr_prompt, [vl])
check("TR buffer prompt translates to 10m script", s_tr is not None and "10 m" in s_tr.name
      and "buffer(10.0" in s_tr.code and s_tr.input_kind == "vector", s_tr.name if s_tr else "None")
matched = prompt_builder.match_layers_in_prompt(tr_prompt, [vl, rl])
check("TR prompt auto-matches 'Tire buildings' layer", [m.name() for m in matched] == ["Tire buildings"],
      [m.name() for m in matched])
s_area = prompt_builder.translate_locally("alan ve uzunluk hesapla", [vl])
check("TR area prompt translates", s_area is not None and "area_m2" in s_area.code)
s_ndvi = prompt_builder.translate_locally("compute NDVI red 3 nir 4 sentinel 2022", [rl])
check("EN NDVI prompt translates with offset", s_ndvi is not None and "- 1000" in s_ndvi.code)
s_km = prompt_builder.translate_locally("8 sınıflı k-means arazi örtüsü", [rl])
check("TR k-means prompt translates", s_km is not None and "n_clusters=8" in s_km.code)
s_free = prompt_builder.translate_locally("train a custom transformer on roof textures", [rl])
check("unmatched complex prompt asks for Gemini AI", s_free is None)
schemas = prompt_builder.describe_layers([vl, rl])
check("describe_layers captures real schema", len(schemas) == 2 and schemas[0]["features"] == 3
      and schemas[1]["bands"] == 4, schemas)
fenced = "```python\n# @name Custom\n# @inputs vector\nprint('ok')\n```"
validated = prompt_builder.validate_generated_script(prompt_builder.extract_python_code(fenced))
check("Gemini fenced code extraction & AST check", validated.name == "Custom" and validated.input_kind == "vector")
try:
    prompt_builder.validate_generated_script("def broken(:\n")
    check("invalid Python syntax rejected", False)
except Exception as err:  # noqa: BLE001
    check("invalid Python syntax rejected", "syntax error" in str(err).lower())

# 2c. Gemini model ranking + HTTP 404 automatic recovery (loopback mock)
ranked = prompt_builder.rank_gemini_models([
    "models/gemini-2.5-flash",
    "models/gemini-3.5-flash-lite",
    "models/gemini-3.5-flash-image",
    "models/text-embedding-004",
    "models/gemini-2.5-pro",
])
check("rank_gemini_models picks gemini-3.5-flash-lite first", ranked[:2] == ["gemini-3.5-flash-lite", "gemini-2.5-pro"],
      ranked)

class _GeminiHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps({"models": [
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
        ]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        _ = self.rfile.read(length)
        if "gemini-old-removed" in self.path:
            err = json.dumps({"error": {"message": (
                "This model models/gemini-old-removed is no longer available to new users. "
                "Please update your code to use models/gemini-3.5-flash-lite for the latest features."
            )}}).encode()
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(err)
            return
        if "gemini-overloaded" in self.path:
            err = json.dumps({"error": {"message": (
                "This model is currently experiencing high demand. Spikes in demand are usually temporary."
            )}}).encode()
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(err)
            return
        ok_body = json.dumps({"candidates": [{"content": {"parts": [{
            "text": "```python\n# @name Auto recovered\n# @inputs vector\nprint('recovered')\n```"
        }]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(ok_body)

    def log_message(self, *args):
        pass

gsrv = http.server.HTTPServer(("127.0.0.1", 0), _GeminiHandler)
gth = threading.Thread(target=gsrv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
gth.start()
gbase = f"http://127.0.0.1:{gsrv.server_address[1]}/v1beta/models"
best_m, avail = prompt_builder.verify_gemini_key("test-key", api_base=gbase)
check("verify_gemini_key discovers gemini-3.5-flash-lite", best_m == "gemini-3.5-flash-lite" and len(avail) == 2, best_m)
recovered = prompt_builder.generate_with_gemini("buffer 10m", schemas, "test-key", model="gemini-old-removed",
                                                api_base=gbase)
check("generate_with_gemini auto-recovers from HTTP 404",
      recovered.name == "Auto recovered" and getattr(recovered, "used_model", "") == "gemini-3.5-flash-lite",
      getattr(recovered, "used_model", ""))
recovered_503 = prompt_builder.generate_with_gemini("5m tampon", schemas, "test-key", model="gemini-overloaded",
                                                    api_base=gbase)
check("generate_with_gemini auto-recovers from HTTP 503",
      recovered_503.name == "Auto recovered" and getattr(recovered_503, "used_model", "") == "gemini-3.5-flash-lite",
      getattr(recovered_503, "used_model", ""))
gsrv.shutdown()
gth.join(2)
gsrv.server_close()

# Verify user's exact Turkish 5m buffer prompt also matches local fallback
s_5m = prompt_builder.translate_locally("binalar katmanını görüyosun etrafına 5m tampon çiz", [vl])
check("local fallback handles exact 5m buffer prompt", s_5m is not None and "buffer(5.0" in s_5m.code,
      s_5m.name if s_5m else "None")

# 3. job packing + resampling + local execution
run_dir = os.path.join(tmp, "run")
code = (
    "import json, os\n"
    "from osgeo import ogr\n"
    "info = {'inputs': [os.path.basename(p) for p in INPUTS], 'names': INPUT_NAMES, 'params': PARAMS, 'crs': CRS}\n"
    "print('inputs:', len(INPUTS))\n"
    "src = ogr.Open(INPUT)\n"
    "lyr = src.GetLayer(0)\n"
    "info['count'] = lyr.GetFeatureCount()\n"
    "info['epsg'] = lyr.GetSpatialRef().GetAuthorityCode(None)\n"
    "json.dump(info, open(os.path.join(OUTPUT_DIR, 'info.json'), 'w'))\n"
    "drv = ogr.GetDriverByName('GeoJSON')\n"
    "out = drv.CopyDataSource(src, os.path.join(OUTPUT_DIR, 'copy.geojson'))\n"
    "out = None\n"
)
s = scripts.Script("# @name Test\n# @inputs any+\n" + code)
job_id, job_zip = job.build_job(run_dir, s, s.code, {"k": 1}, [vl, rl],
                                QgsCoordinateReferenceSystem("EPSG:5253"), False, log=print,
                                resample_alg="bilinear")
with zipfile.ZipFile(job_zip) as z:
    names = sorted(z.namelist())
check("job zip contents", names == ["in_1_Tire_buildings.gpkg", "in_2_image.tif", "job.json", "script.py"], names)
warped = gdal.Open(os.path.join(run_dir, "job", "in_2_image.tif"))
check("raster reprojected to 5253 (bilinear)", "TUREF / TM27" in warped.GetProjection())
warped = None

fake_root = os.path.join(tmp, "fake_colab").replace("\\", "/")
os.makedirs(fake_root)
shutil.copy(job_zip, os.path.join(fake_root, job_id + ".zip"))
remote = (job.remote_setup_code(job_id) + job.remote_run_code(job_id)).replace(f"'/{job.REMOTE_ROOT}/", f"'{fake_root}/")
proc = subprocess.run([sys.executable, "-c", remote], capture_output=True, text=True, cwd=tmp)
print(proc.stdout.strip())
if proc.returncode:
    print(proc.stderr[-2000:])
result_line = [ln for ln in proc.stdout.splitlines() if ln.startswith("QCOLAB_RESULT=")]
check("remote code ran and reported a result", proc.returncode == 0 and result_line)

out_dir, files = job.unpack_result(result_line[0].split("=", 1)[1], run_dir)
info = json.load(open(os.path.join(out_dir, "info.json")))
check("script saw inputs, names, params, CRS", info["names"] == ["Tire buildings", "image"] and info["params"] == {"k": 1}
      and info["crs"] == "EPSG:5253" and info["count"] == 3 and info["epsg"] == "5253", info)
n = job.add_result_layers(files, "QColab test", log=print)
check("result opened as a layer", n == 1)

bad = os.path.join(tmp, "bad.zip")
with zipfile.ZipFile(bad, "w") as z:
    z.writestr("../evil.txt", "x")
try:
    job.unpack_result(bad, os.path.join(tmp, "bad_run"))
    check("unsafe zip refused", False)
except Exception as err:  # noqa: BLE001
    check("unsafe zip refused", "Unsafe" in str(err))

# 3b. runs cleanup & streaming HTTP download
runs_tmp = os.path.join(tmp, "runs_clean")
for i in range(5):
    d = os.path.join(runs_tmp, f"run_{i}")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "a.bin"), "wb") as fh:
        fh.write(b"x" * 1024)
    os.utime(d, (1000 + i, 1000 + i))
removed, freed = job.cleanup_runs(runs_tmp, keep=3)
check("cleanup_runs removes older runs", removed == 2 and freed == 2048, f"{removed} / {freed}")

class _BlobHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        blob = b"QColab-stream-test" * 100
        self.send_response(200)
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def log_message(self, *args):
        pass

srv = http.server.HTTPServer(("127.0.0.1", 0), _BlobHandler)
th = threading.Thread(target=srv.handle_request, daemon=True)
th.start()
dl_path = os.path.join(tmp, "streamed.bin")
seen = []
st, _ = net.http_download(f"http://127.0.0.1:{srv.server_address[1]}/blob", dl_path,
                          chunk_size=128, progress=lambda d, t: seen.append((d, t)))
th.join(5)
srv.server_close()
check("streaming http_download writes file in chunks", st == 200 and os.path.getsize(dl_path) == 1800 and len(seen) > 1,
      f"status={st}, chunks={len(seen)}")

# 4. simplified panel builds with Qt5/Qt6 (both Write & Ready-made modes, EN & TR)
from qcolab.dock import QColabDock  # noqa: E402

dock = QColabDock(iface=None)
dock.set_job_mode("prompt")
dock.prompt_edit.setPlainText("binalar katmanının etrafına 10m lik buffer çiz")
ticked = [lyr.name() for lyr in dock.chosen_layers()]
check("prompt mode auto-ticks matched layer", "Tire buildings" in ticked, ticked)
check("prompt mode shows local recognition", "10 m" in dock.lbl_prompt_info.text(), dock.lbl_prompt_info.text())

dock.set_job_mode("preset")
names = [dock.layer_list.item(i).text() for i in range(dock.layer_list.count())]
check("preset mode lists vector layers only for buffer", dock.script_combo.count() == 5
      and dock.current_script() is not None and dock.current_script().path.endswith("01_buffer_geopandas.py")
      and "image" not in names and len(names) == 2, f"{dock.script_combo.count()} scripts, layers: {names}")
check("param fields for buffer", sorted(dock.param_edits) == ["dissolve", "distance", "segments"])
check("run waits for step 1 (not signed in here)", not dock.btn_run.isEnabled() and dock.readiness()[0] != "")
dock.script_combo.setCurrentIndex(1)
names = [dock.layer_list.item(i).text() for i in range(dock.layer_list.count())]
ticked = [lyr.name() for lyr in dock.chosen_layers()]
check("NDVI lists raster only and ticks it", names == ["image"] and ticked == ["image"], f"{names} {ticked}")
dock.script_combo.setCurrentIndex(3)
dock.connection, dock.cli_exe = "cli", "C:/fake/colab.exe"
dock.cli_state.update(checked=True, signed=True)
dock.refresh_layers()
ticked = [lyr.name() for lyr in dock.chosen_layers()]
check("sample job: only image ticked, asks for a vector layer", ticked == ["image"] and not dock.btn_sample.isHidden()
      and dock.readiness() == ("r_layer", dock.t("k_vector")), f"{ticked} {dock.readiness()}")
sample = job.create_sample_layer(os.path.join(tmp, "my samples"))
check("sample layer: EPSG:5253 polygons with a class column", sample.crs().authid() == "EPSG:5253"
      and "class" in sample.fields().names() and sample.geometryType() == 2, sample.source())
try:
    job.create_sample_layer(os.path.join(tmp, "my samples.gpkg"))
    refused = False
except net.QColabError:
    refused = True
check("sample layer never overwrites a file", refused)
QgsProject.instance().addMapLayer(sample)
for i in range(dock.layer_list.count()):
    if dock.layer_list.item(i).text() == "my samples":
        dock.layer_list.item(i).setCheckState(Qt.CheckState.Checked)
check("sample job: ready with one image and one vector layer", dock.readiness() == ("", "")
      and dock.btn_run.isEnabled(), dock.readiness())
pair = by["04_landcover_from_samples.py"]
check("pair rule", pair.input_kind == "pair" and not pair.check_inputs(["vector", "raster"])
      and pair.check_inputs(["raster"]) and pair.check_inputs(["raster", "vector", "vector"]))
QgsProject.instance().removeMapLayer(sample.id())
dock.cli_exe = ""
dock.cli_state.update(checked=False, signed=False)
dock.script_combo.setCurrentIndex(4)
check("machine test hides the layer list", dock.layer_list.isHidden())
dock._show_result("ok", {"secs": "29", "machine": "CPU", "group": "g", "names": [], "files": 1,
                         "texts": [("machine_report.txt", "CPU cores: 2")]})
check("result box shows a text result", not dock.result_card.isHidden() and not dock.res_report.isHidden()
      and "CPU cores: 2" in dock.res_report.toPlainText() and dock.btn_zoom.isHidden())
dock.lang = "tr"
dock.retranslate()
check("Turkish panel", dock.script_combo.itemText(0).startswith("Nesnelerin")
      and dock.lbl_res_head.text().startswith("✓ 29 saniyede"), dock.lbl_res_head.text())
check("default AI model is gemini-3.5-flash-lite", dock._current_ai_model() == "gemini-3.5-flash-lite",
      dock._current_ai_model())
check("setup drawer open while disconnected", not dock.setup_drawer.isHidden())
dock.cli_exe = "C:/fake/colab.exe"
dock.cli_state.update(checked=True, signed=True, balance="599.95")
dock.refresh_account()
check("setup drawer auto-collapses when Colab connected", dock.setup_drawer.isHidden() and "599.95" in dock.lbl_summary.text(),
      dock.lbl_summary.text())
dock.shutdown()

# security: stored secrets, redirects, result styles
from qcolab import dock as dock_module  # noqa: E402
from qcolab.core import colab_cli, google_auth, secret_store  # noqa: E402

FAKE = "not-a-real-key-" + "x" * 12
sfile = os.path.join(tmp, "sec", "k.dat")
secret_store.save(sfile, FAKE)
raw = open(sfile, "rb").read()
check("secret is stored protected and read back", secret_store.load(sfile) == FAKE
      and (os.name != "nt" or FAKE.encode() not in raw))
with open(sfile, "w", encoding="utf-8") as fh:
    fh.write(secret_store.MARK + "AAAA")
check("damaged secret file gives an empty value", secret_store.load(sfile) == "")
with open(sfile, "w", encoding="utf-8") as fh:
    json.dump({"refresh_token": FAKE}, fh)
auth = google_auth.GoogleAuth(sfile, None)
check("old plain sign-in file still works and gets protected", auth.signed_in()
      and (os.name != "nt" or FAKE.encode() not in open(sfile, "rb").read()) and auth.signed_in())
real_dir, dock_module.profile_dir = dock_module.profile_dir, lambda: os.path.join(tmp, "prof")
dock2 = dock_module.QColabDock(iface=None)
before = dock2.settings.value("qcolab/gemini_api_key", None)
dock2.settings.setValue("qcolab/gemini_api_key", FAKE)
dock2._load_initial_ai_key()
check("plain Gemini key moves out of the QGIS settings", dock2.ai_key_edit.text() == FAKE
      and dock2.settings.value("qcolab/gemini_api_key", None) is None
      and secret_store.load(dock2._ai_key_file()) == FAKE)
dock2.on_clear_ai()
check("clearing the key deletes it", not os.path.exists(dock2._ai_key_file()) and not dock2._has_gemini_key())
if before is not None:
    dock2.settings.setValue("qcolab/gemini_api_key", before)
dock2.shutdown()
dock_module.profile_dir = real_dir

seen = {}


class Target(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.startswith("/go"):
            self.send_response(302)
            self.send_header("Location", self.path[4:])
        else:
            seen["headers"] = {k.lower(): v for k, v in self.headers.items()}
            self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


s1, s2 = (http.server.ThreadingHTTPServer(("127.0.0.1", 0), Target) for _ in range(2))
for srv_ in (s1, s2):
    threading.Thread(target=srv_.serve_forever, daemon=True).start()
secret_h = {"Authorization": "Bearer x", "x-goog-api-key": "x", "X-Colab-Runtime-Proxy-Token": "x"}
net.http(f"http://127.0.0.1:{s1.server_address[1]}/go?http://127.0.0.1:{s2.server_address[1]}/end", headers=secret_h)
check("keys are not passed on to another host", "headers" in seen and not set(seen["headers"]) & {k.lower() for k in secret_h})


def refused(url):
    try:
        net.http(url, tries=1, timeout=5)
    except net.QColabError as err:
        return "https" in str(err)
    return False


check("plain http, file and redirects to them are refused", refused("http://example.com/") and refused("file:///C:/x")
      and refused(f"http://127.0.0.1:{s1.server_address[1]}/go?http://example.com/"))
s1.shutdown()
s2.shutdown()

from qgis.core import QgsAction  # noqa: E402

src_l = QgsVectorLayer("Polygon?crs=EPSG:5253&field=a:int", "s", "memory")
res_l = job.create_sample_layer(os.path.join(tmp, "styled.gpkg"))
res_l.actions().addAction(QgsAction(QgsAction.ActionType.GenericPython, "bad", "print(1)"))
res_l.setOpacity(0.5)
res_l.saveNamedStyle(os.path.join(tmp, "styled.qml"))
res_l.saveStyleToDatabase("d", "", True, "")
got = []
job.add_result_layers([os.path.join(tmp, "styled.gpkg")], "g", log=lambda *_: None, added_layers=got)
check("result style keeps its look but not its Python actions", len(got) == 1 and got[0].opacity() == 0.5
      and not got[0].actions().actions(), f"actions {len(got[0].actions().actions())}" if got else "")
def exe_refused(name):
    path = os.path.join(tmp, name)
    open(path, "w").close()
    try:
        return colab_cli.checked_exe(path) != path
    except net.QColabError:
        return True


check("only colab(.exe) can be started as the CLI", exe_refused("colab.bat") and exe_refused("other.exe")
      and not exe_refused("colab.exe"))
here = os.getcwd()
os.chdir(tmp)
open("colab.exe" if os.name == "nt" else "colab", "w").close()
check("colab in the current folder is not picked up", os.path.dirname(colab_cli._on_path()) not in (tmp, "", ".")
      or colab_cli._on_path() == "")
os.chdir(here)

shutil.rmtree(tmp, ignore_errors=True)
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
app.exitQgis()
sys.exit(1 if failed else 0)

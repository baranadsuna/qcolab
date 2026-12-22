"""Real run of the QColab panel through the Colab CLI, with screenshots for the "How it works" page.

    python-qgis-ltr.bat tools/panel_run_shot.py <out folder> <vector .gpkg> <colab.exe>

Loads the GeoPackage, picks "Draw buffers around features", presses Run on a Colab CPU machine and saves:
panel_ready_<lang>.png, panel_running_en.png, panel_result_<lang>.png, map_result.png,
panel_test_tr.png (the machine test, a text result) and run.json
(the real timings). Spends a few Colab compute units' hundredths (CPU machine, about half a minute).
"""
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from qgis.core import (QgsApplication, QgsMapRendererParallelJob, QgsMapSettings, QgsProject,  # noqa: E402
                       QgsVectorLayer)

app = QgsApplication([], True)
app.initQgis()
from qgis.PyQt.QtCore import QSize, Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor  # noqa: E402
from qgis.PyQt.QtWidgets import QScrollArea  # noqa: E402

from qcolab.dock import QColabDock  # noqa: E402

out, gpkg, exe = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
src = QgsVectorLayer(gpkg, "buildings", "ogr")
assert src.isValid(), gpkg
QgsProject.instance().addMapLayer(src)

dock = QColabDock(iface=None)
dock.settings.setValue("qcolab/machine", "cpu")
dock.machine_buttons["cpu"].setChecked(True)
dock.cli_exe = exe
dock.check_cli()
main = dock.widget()
main.setParent(None)
dock.findChildren = main.findChildren         # the detached panel still gets its step badges
inner = main.findChild(QScrollArea).widget()
main.resize(420, 300)
main.show()


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.05)


def shot(name):
    pump(1.0)                                  # let fades finish
    h = inner.heightForWidth(420) if inner.hasHeightForWidth() else inner.sizeHint().height()
    main.resize(420, max(h, inner.sizeHint().height()) + 4)
    app.processEvents()
    main.grab().save(os.path.join(out, name))
    print("saved", name)


t0 = time.time()
while not dock.cli_state["checked"] and time.time() - t0 < 120:
    pump(0.3)
print("signed in:", dock.cli_state)
dock.set_job_mode("preset")
dock.script_combo.setCurrentIndex(0)
pump(0.5)
for lang in ("tr", "en"):
    dock.lang = lang
    dock.retranslate()
    pump(0.3)
    shot(f"panel_ready_{lang}.png")

dock.on_run()
took_running = False
t0 = time.time()
while dock.task is not None and time.time() - t0 < 900:
    pump(0.2)
    if not took_running and dock._step_state["run"][0] == "active":
        shot("panel_running_en.png")
        took_running = True
info = dict(dock._last_result[1]) if dock._last_result else {}
print("result:", dock._last_result and dock._last_result[0], info.get("secs"), info.get("names"))
shot("panel_result_en.png")
dock.lang = "tr"
dock.retranslate()
shot("panel_result_tr.png")

# the map: buildings sent (orange) and the buffers that came back (green)
layers = [lyr for lyr in dock._result_layers if lyr.isValid()]
if layers:
    res = layers[0]
    res.renderer().symbol().setColor(QColor(108, 192, 119, 100))
    src.renderer().symbol().setColor(QColor(255, 138, 30))
    ms = QgsMapSettings()
    ms.setLayers([src, res])
    ms.setDestinationCrs(res.crs())
    ext = res.extent()
    ext.scale(1.05)
    ms.setExtent(ext)
    ms.setOutputSize(QSize(900, 600))
    ms.setBackgroundColor(QColor("#0F0F0F"))
    job = QgsMapRendererParallelJob(ms)
    job.start()
    job.waitForFinished()
    job.renderedImage().save(os.path.join(out, "map_result.png"))
    print("saved map_result.png")
buffer_log = dock.log_edit.toPlainText().splitlines()
buffer_info = info

# the machine test: a text result instead of a layer
dock.script_combo.setCurrentIndex(4)
pump(0.3)
dock.on_run()
t0 = time.time()
while dock.task is not None and time.time() - t0 < 900:
    pump(0.2)
test_info = dict(dock._last_result[1]) if dock._last_result else {}
print("test:", dock._last_result and dock._last_result[0], test_info.get("secs"))
shot("panel_test_tr.png")
info = buffer_info
with open(os.path.join(out, "run.json"), "w", encoding="utf-8") as fh:
    json.dump({"date": time.strftime("%Y-%m-%d %H:%M"), "state": dock._last_result and dock._last_result[0],
               "seconds": info.get("secs"), "machine": info.get("machine"), "layers": info.get("names"),
               "input": os.path.basename(gpkg), "features_in": src.featureCount(),
               "features_out": layers[0].featureCount() if layers else None,
               "log": buffer_log, "test_seconds": test_info.get("secs"), "test_machine": test_info.get("machine"),
               "test_report": test_info.get("texts")}, fh, ensure_ascii=False, indent=1)
main.hide()
dock.shutdown()
app.exitQgis()
_ = Qt

"""Render the QColab panel to a PNG (offscreen) for review and the docs.

    python-qgis-ltr.bat tools/panel_shot.py <out.png> [mode:prompt|preset] [advanced 0/1] [lang] [prompt_text]
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from qgis.core import QgsApplication, QgsProject, QgsVectorLayer  # noqa: E402

app = QgsApplication([], True)
app.initQgis()
from qcolab.dock import QColabDock  # noqa: E402

for name, geom in (("Tire buildings", "Polygon"), ("Bus stops", "Point")):
    QgsProject.instance().addMapLayer(QgsVectorLayer(f"{geom}?crs=EPSG:5253", name, "memory"))
dock = QColabDock(iface=None)
mode = sys.argv[2] if len(sys.argv) > 2 else "prompt"
if mode.isdigit():
    dock.set_job_mode("preset")
    dock.script_combo.setCurrentIndex(int(mode))
else:
    dock.set_job_mode(mode)
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtWidgets import QScrollArea  # noqa: E402
if dock.layer_list.count() and (dock.layer_list.item(0).flags() & Qt.ItemFlag.ItemIsUserCheckable):
    dock.layer_list.item(0).setCheckState(Qt.CheckState.Checked)
if len(sys.argv) > 3 and sys.argv[3] == "1":
    dock.btn_adv.setChecked(True)
if len(sys.argv) > 4:
    dock.lang = sys.argv[4]
    dock.retranslate()
if len(sys.argv) > 5 and sys.argv[5]:
    dock.prompt_edit.setPlainText(sys.argv[5])
main = dock.widget()
main.setParent(None)
inner = main.findChild(QScrollArea).widget()
print("narrowest width", inner.minimumSizeHint().width())
main.resize(410, 300)
main.show()
app.processEvents()
h = inner.heightForWidth(410) if inner.hasHeightForWidth() else inner.sizeHint().height()
main.resize(410, max(h, inner.sizeHint().height()) + 6)
app.processEvents()
print(main.grab().save(sys.argv[1]), main.size())
main.hide()
dock.shutdown()
app.exitQgis()

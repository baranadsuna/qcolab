"""Film-strip check of the panel animations (no Colab, nothing is run).

    python-qgis-ltr.bat tools/motion_shot.py <out folder> [lang]

Opens the panel as a floating window and saves:
  intro_strip.png  - the opening at 0, 90, 180, ... ms (cards fade in one by one, logo grows, light sweeps)
  running_strip.png - header light and the breathing step mark while a step is marked as running
  adv_strip.png    - 'Advanced settings' opening
The running/advanced states are set directly on the widgets; they show the motion, not a real run.
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from qgis.core import QgsApplication  # noqa: E402

app = QgsApplication([], True)
app.initQgis()
from qgis.PyQt.QtCore import QRect, Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor, QPainter, QPixmap  # noqa: E402

from qcolab.dock import QColabDock  # noqa: E402

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
dock = QColabDock(iface=None)
if len(sys.argv) > 2:
    dock.lang = sys.argv[2]
    dock.retranslate()
dock.setFloating(True)
dock.resize(420, 900)


def pump(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def strip(name, frames, crop=None, scale=0.5):
    shots = [f.copy(crop) if crop else f for f in frames]
    shots = [s.scaledToWidth(int(s.width() * scale), Qt.TransformationMode.SmoothTransformation) for s in shots]
    w = sum(s.width() for s in shots) + 6 * (len(shots) - 1)
    h = max(s.height() for s in shots)
    img = QPixmap(w, h)
    img.fill(QColor("#111110"))
    p = QPainter(img)
    x = 0
    for s in shots:
        p.drawPixmap(x, 0, s)
        x += s.width() + 6
    p.end()
    img.save(os.path.join(out, name))
    print("saved", name, len(frames), "frames")


dock.show()
frames = []
if "logo" in sys.argv[3:]:                     # logo only: 12 frames of its opening, enlarged
    dock.motion.enabled = False
    pump(300)
    logo = dock.logo
    for i in range(12):
        logo._moved(i / 11)
        app.processEvents()
        frames.append(logo.window().grab(QRect(logo.mapTo(logo.window(), logo.rect().topLeft()), logo.size())))
    strip("logo_strip.png", frames[:6], scale=2.2)
    strip("logo_strip2.png", frames[6:], scale=2.2)
    dock.shutdown()
    dock.close()
    app.exitQgis()
    sys.exit(0)
for _ in range(9):
    app.processEvents()
    frames.append(dock.grab())
    pump(90)
strip("intro_strip.png", frames, QRect(0, 0, 420, 620))
pump(600)

dock.progress_card.setVisible(True)
dock._set_running(True)
dock.on_stage("account", "done", "1 s")
dock.on_stage("machine", "active", "")
frames = []
for _ in range(6):
    pump(250)
    frames.append(dock.grab())
strip("running_strip.png", frames, QRect(0, 0, 420, 300), scale=0.7)
dock._set_running(False)
dock.progress_card.setVisible(False)
dock._reset_steps()

dock.btn_adv.setChecked(True)
frames = []
for _ in range(6):
    app.processEvents()
    frames.append(dock.grab())
    pump(60)
strip("adv_strip.png", frames, scale=0.4)
print("pulses running:", len(dock.motion._pulses))
dock.shutdown()
dock.close()
app.exitQgis()

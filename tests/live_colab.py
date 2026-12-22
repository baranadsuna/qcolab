"""Live test on a real Colab machine (uses Colab quota). Run with the QGIS Python:

    python-qgis-ltr.bat tests/live_colab.py --client <oauth client json> --token <token json> [--machine cpu|gpu]

Runs two bundled scripts through the same RunTask the panel uses (called directly, no task
manager): 'Check the Colab machine' (no layer) and 'Buffer features' on three points in Tire.
Results are written to tests/results/live_<date>.json.
"""

import argparse
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry,  # noqa: E402
                       QgsPointXY, QgsVectorLayer)

ap = argparse.ArgumentParser()
ap.add_argument("--client", required=True)
ap.add_argument("--token", required=True)
ap.add_argument("--machine", default="cpu", choices=["cpu", "gpu", "gpu-then-cpu"])
args = ap.parse_args()

app = QgsApplication([], True)
app.initQgis()

from qcolab.core import google_auth, job, scripts  # noqa: E402
from qcolab.core.tasks import RunTask  # noqa: E402

auth = google_auth.GoogleAuth(args.token, google_auth.load_client(args.client))
print("signed in:", auth.signed_in())
by = {os.path.basename(s.path): s for s in scripts.bundled()}

pts = QgsVectorLayer("Point?crs=EPSG:4326", "Tire points", "memory")
feats = []
for x, y in [(27.735, 38.089), (27.74, 38.09), (27.73, 38.085)]:
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    feats.append(f)
pts.dataProvider().addFeatures(feats)

cases = [("09_check_machine.py", [], {"matrix_size": 3000}),
         ("01_buffer_geopandas.py", [pts], {"distance": 50, "segments": 8, "dissolve": False})]
report = []
for fn, layers, params in cases:
    s = by[fn]
    run_dir = tempfile.mkdtemp(prefix="qcolab_live_")
    job_id, zpath = job.build_job(run_dir, s, s.code, params, layers,
                                  QgsCoordinateReferenceSystem("EPSG:5253"), False, log=print)
    task = RunTask(auth, job_id, zpath, run_dir, args.machine)
    task.stage.connect(lambda k, st, note: print(f"  [{st}] {k} {note}"))
    task.log.connect(lambda t: print("  " + t))
    t0 = time.perf_counter()
    ok = task.run()
    total = round(time.perf_counter() - t0, 1)
    files = []
    if ok:
        out_dir, paths = job.unpack_result(task.result_zip, run_dir)
        files = [os.path.relpath(p, out_dir) for p in paths]
    print(f"{fn}: ok={ok} machine={task.machine} total={total}s files={files} error={task.error}")
    if task.error_detail:
        print(task.error_detail)
    report.append({"script": fn, "ok": ok, "machine": task.machine, "total_s": total, "steps_s": task.seconds,
                   "files": files, "error": task.error})

os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
out = os.path.join(HERE, "results", f"live_{time.strftime('%Y%m%d_%H%M')}.json")
with open(out, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=1)
print("report:", out)
app.exitQgis()
sys.exit(0 if all(r["ok"] for r in report) else 1)

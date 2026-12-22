"""Real-data test of '04_landcover_from_samples.py'. Run with the QGIS Python:

    python-qgis-ltr.bat tests/landcover_check.py <folder with the rasters> <work folder> [colab.exe]

The folder must hold real rasters on one grid: Sentinel-2 summer 2024 (07 CIR, 06 RGB), 08 NDVI, 09 MNDWI,
10 NDBI and 16 ESA WorldCover 2021. They are only read. Sample areas are 5 x 5 pixel squares placed where
WorldCover shows one single class, so the 'truth' here is WorldCover, not field work. The finished map is
compared with WorldCover on all pixels outside the sample areas.
Without colab.exe only the job is packed; with it, the job runs on a Colab CPU machine.
"""
import json
import os
import sys
import time

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from osgeo import gdal  # noqa: E402
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry,  # noqa: E402
                       QgsProject, QgsRasterLayer, QgsRectangle, QgsVectorLayer)

gdal.UseExceptions()
app = QgsApplication([], True)
app.initQgis()
from qcolab.core import colab_cli, job, scripts  # noqa: E402
from qcolab.core.tasks import CliRunTask  # noqa: E402

src, work = sys.argv[1], sys.argv[2]
exe = sys.argv[3] if len(sys.argv) > 3 else ""
run_dir = os.path.join(work, "landcover_" + time.strftime("%H%M%S"))
os.makedirs(run_dir)
NAMES = {10: "forest", 20: "shrub", 30: "grass", 40: "crop", 50: "built-up", 60: "bare", 80: "water"}
SIDE, PER_CLASS = 5, 15

wc_path = os.path.join(src, "16_esa_worldcover_2021.tif")
parts = [os.path.join(src, f) for f in ("07_s2_cir_falsecolor.tif", "06_s2_rgb_truecolor.tif",
                                        "08_ndvi_summer2024.tif", "09_mndwi_summer2024.tif",
                                        "10_ndbi_summer2024.tif")]
ref = gdal.Open(parts[0])
gt, W, H = ref.GetGeoTransform(), ref.RasterXSize, ref.RasterYSize
bands = []
for p in parts:
    ds = gdal.Open(p)
    assert (ds.RasterXSize, ds.RasterYSize) == (W, H) and np.allclose(ds.GetGeoTransform(), gt), p
    bands += [ds.GetRasterBand(b).ReadAsArray().astype("float32") for b in range(1, ds.RasterCount + 1)]
stack = os.path.join(run_dir, "s2_stack.tif")
out = gdal.GetDriverByName("GTiff").Create(stack, W, H, len(bands), gdal.GDT_Float32, ["TILED=YES"])
out.SetGeoTransform(gt)
out.SetProjection(ref.GetProjection())
for i, b in enumerate(bands, 1):
    out.GetRasterBand(i).WriteArray(b)
out = None
bounds = (gt[0], gt[3] + H * gt[5], gt[0] + W * gt[1], gt[3])
wc = gdal.Warp("", wc_path, format="MEM", dstSRS=ref.GetProjection(), outputBounds=bounds, width=W, height=H,
               resampleAlg="mode").ReadAsArray()

image = QgsRasterLayer(stack, "S2 stack")
samples = QgsVectorLayer("Polygon?field=class:string(80)", "samples", "memory")
samples.setCrs(image.crs())
rng = np.random.default_rng(42)
blocks = wc[:H // SIDE * SIDE, :W // SIDE * SIDE].reshape(H // SIDE, SIDE, W // SIDE, SIDE)
pure = (blocks.min(axis=(1, 3)) == blocks.max(axis=(1, 3)))
full = np.any(bands, axis=0)[:H // SIDE * SIDE, :W // SIDE * SIDE].reshape(H // SIDE, SIDE, W // SIDE, SIDE)
pure &= full.all(axis=(1, 3))        # the image is empty outside the district border
code = blocks[:, 0, :, 0]
used, feats, n_areas = np.zeros((H, W), bool), [], {}
for value, name in NAMES.items():
    cells = np.argwhere(pure & (code == value))
    if len(cells) < 5:
        print(f"skipped {name}: only {len(cells)} pure squares inside the image data")
        continue
    n_areas[name] = min(PER_CLASS, len(cells))
    for r, c in cells[rng.permutation(len(cells))[:PER_CLASS]]:
        r, c = r * SIDE, c * SIDE
        used[r:r + SIDE, c:c + SIDE] = True
        f = QgsFeature(samples.fields())
        f.setAttributes([name])
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(gt[0] + c * gt[1], gt[3] + (r + SIDE) * gt[5],
                                                        gt[0] + (c + SIDE) * gt[1], gt[3] + r * gt[5])))
        feats.append(f)
samples.dataProvider().addFeatures(feats)
print("sample areas:", n_areas)

s = next(s for s in scripts.bundled() if s.path.endswith("04_landcover_from_samples.py"))
params = {p.key: p.convert(p.default) for p in s.params}
params["confidence"] = True
job_id, zpath = job.build_job(run_dir, s, s.code, params, [image, samples], QgsCoordinateReferenceSystem("EPSG:5253"))
if not exe:
    print("packed only:", zpath)
    app.exitQgis()
    sys.exit(0)

task = CliRunTask(colab_cli.ColabCli(exe), job_id, zpath, run_dir, "cpu")
task.log.connect(lambda t: print("  " + t))
t0 = time.time()
ok = task.run()
total = round(time.time() - t0, 1)
print(f"ok={ok} total={total}s steps={task.seconds} error={task.error}\n{task.error_detail}")
if not ok:
    app.exitQgis()
    sys.exit(1)
_, files = job.unpack_result(task.result_zip, run_dir)
added = []
job.add_result_layers(files, "test", added_layers=added)
lc = next(lyr for lyr in added if lyr.name() == "landcover")
labels = [c.label for c in lc.renderer().classes()]
print("layers:", [lyr.name() for lyr in added], "| renderer:", lc.renderer().type(), labels)

back = gdal.Warp("", lc.source(), format="MEM", dstSRS=ref.GetProjection(), outputBounds=bounds, width=W, height=H,
                 resampleAlg="near", dstNodata=0).ReadAsArray()
code_of = {v: k for k, v in NAMES.items()}
truth = np.zeros_like(back)
for i, name in enumerate(labels, 1):
    truth[wc == code_of[name]] = i
cmp_ = (truth > 0) & (back > 0) & ~used
agree = float((truth[cmp_] == back[cmp_]).mean())
print(f"whole map vs WorldCover outside the samples: {100 * agree:.1f} % of {int(cmp_.sum()):,} pixels")
report = next(open(f, encoding="utf-8").read() for f in files if f.endswith("accuracy_report.txt"))
print(report)
with open(os.path.join(HERE, "results", f"landcover_{time.strftime('%Y%m%d_%H%M')}.json"), "w",
          encoding="utf-8") as fh:
    json.dump({"date": time.strftime("%Y-%m-%d %H:%M"), "image_px": [W, H], "bands": len(bands),
               "sample_areas": n_areas, "total_s": total, "steps_s": task.seconds, "machine": task.machine,
               "agreement_with_worldcover_outside_samples": round(agree, 4), "report": report.splitlines()},
              fh, ensure_ascii=False, indent=1)
QgsProject.instance().clear()
app.exitQgis()

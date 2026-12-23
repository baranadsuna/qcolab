"""Packing a job for Colab and unpacking its result. Runs on the QGIS main thread.

A job is one zip file::

    job.json      what to run: script file, layer files, parameters, packages, CRS
    script.py     the user's script, exactly as shown in the panel
    in_1_<name>.gpkg / in_2_<name>.tif ...   the layers that were ticked

On Colab the zip is unpacked to /content/qcolab/<job id>/, the script runs there and everything it
writes to OUTPUT_DIR is zipped as <job id>_result.zip and brought back.
"""

import json
import os
import re
import shutil
import time
import zipfile

from osgeo import gdal, ogr  # noqa: F401  (load GDAL/OGR on the main thread)
from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsEditorWidgetSetup, QgsMapLayer, QgsProject,
                       QgsRasterLayer, QgsVectorFileWriter, QgsVectorLayer)
from qgis.PyQt.QtXml import QDomDocument

from .net import QColabError

REMOTE_ROOT = "content/qcolab"          # /content/qcolab on the Colab machine
JOB_FORMAT = "qcolab-job-1"
MAP_VECTOR = (".gpkg", ".geojson", ".json", ".shp", ".kml", ".fgb", ".csv")
MAP_RASTER = (".tif", ".tiff", ".vrt", ".jp2", ".asc", ".img", ".nc")


def safe_name(text, limit=40):
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    return (text or "layer")[:limit]


def layer_kind(layer):
    if isinstance(layer, QgsVectorLayer):
        return "vector"
    if isinstance(layer, QgsRasterLayer):
        return "raster"
    return ""


def create_sample_layer(path):
    """An empty polygon GeoPackage (EPSG:5253) with a text column 'class'. Never overwrites a file."""
    if not path.lower().endswith(".gpkg"):
        path += ".gpkg"
    if os.path.exists(path):
        raise QColabError(f"{os.path.basename(path)} already exists. Choose a new name.")
    empty = QgsVectorLayer("Polygon?field=class:string(80)", "samples", "memory")
    empty.setCrs(QgsCoordinateReferenceSystem("EPSG:5253"))
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "samples"
    res = QgsVectorFileWriter.writeAsVectorFormatV3(empty, path, QgsProject.instance().transformContext(), opts)
    if res[0] != QgsVectorFileWriter.WriterError.NoError:
        raise QColabError(res[1])
    layer = QgsVectorLayer(f"{path}|layername=samples", os.path.splitext(os.path.basename(path))[0], "ogr")
    if not layer.isValid():
        raise QColabError("The new file could not be opened.")
    # the form suggests class names already used, so the same class is not spelled in two ways
    layer.setEditorWidgetSetup(layer.fields().indexOf("class"),
                               QgsEditorWidgetSetup("UniqueValues", {"Editable": True}))
    return layer


RESAMPLE_MODES = ("near", "bilinear", "cubic")


def export_layer(layer, folder, index, target_crs=None, only_selected=False, log=print, resample_alg="near"):
    """Write one QGIS layer to a file Colab can read; returns the file name (inside ``folder``)."""
    base = f"in_{index}_{safe_name(layer.name())}"
    kind = layer_kind(layer)
    crs = target_crs if target_crs and target_crs.isValid() else layer.crs()
    if kind == "vector":
        name = base + ".gpkg"
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.layerName = safe_name(layer.name())
        opts.fileEncoding = "UTF-8"
        opts.onlySelectedFeatures = bool(only_selected and layer.selectedFeatureCount())
        if crs != layer.crs():
            opts.ct = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance())
        res = QgsVectorFileWriter.writeAsVectorFormatV3(layer, os.path.join(folder, name),
                                                        QgsProject.instance().transformContext(), opts)
        if res[0] != QgsVectorFileWriter.WriterError.NoError:
            raise QColabError(f"Could not save layer '{layer.name()}': {res[1]}")
        count = layer.selectedFeatureCount() if opts.onlySelectedFeatures else layer.featureCount()
        log(f"Packed '{layer.name()}': {count} features, {crs.authid() or 'custom CRS'}")
        return name
    if kind == "raster":
        if layer.providerType() != "gdal":
            raise QColabError(f"'{layer.name()}' is a web/online raster. Only raster files can be sent; "
                              "save it as a GeoTIFF first (right click > Export > Save As).")
        src = layer.source().split("|")[0]
        name = base + ".tif"
        out = os.path.join(folder, name)
        co = ["COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER"]
        alg = resample_alg if resample_alg in RESAMPLE_MODES else "near"
        if crs != layer.crs():
            ds = gdal.Warp(out, src, dstSRS=crs.toWkt(), format="GTiff", creationOptions=co, resampleAlg=alg)
        else:
            ds = gdal.Translate(out, src, format="GTiff", creationOptions=co)
        if ds is None:
            raise QColabError(f"Could not save raster '{layer.name()}': {gdal.GetLastErrorMsg()}")
        w, h, b = ds.RasterXSize, ds.RasterYSize, ds.RasterCount
        ds = None
        log(f"Packed '{layer.name()}': {w} x {h} px, {b} band(s), {crs.authid() or 'custom CRS'}")
        return name
    raise QColabError(f"'{layer.name()}' is not a vector or raster layer.")


def build_job(run_dir, script, code, params, layers, target_crs=None, only_selected=False, log=print,
              resample_alg="near"):
    """Write <run_dir>/job/... and zip it; returns (job id, job zip path)."""
    job_id = "job_" + time.strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(run_dir, "job")
    os.makedirs(folder, exist_ok=True)
    files, names = [], []
    for i, layer in enumerate(layers, 1):
        files.append(export_layer(layer, folder, i, target_crs, only_selected, log, resample_alg=resample_alg))
        names.append(layer.name())
    with open(os.path.join(folder, "script.py"), "w", encoding="utf-8") as fh:
        fh.write(code)
    crs_out = (target_crs.authid() if target_crs and target_crs.isValid()
               else (layers[0].crs().authid() if layers else ""))
    job = {"format": JOB_FORMAT, "job_id": job_id, "script": "script.py", "script_name": script.name,
           "inputs": files, "input_names": names, "params": params, "pip": script.pip, "crs": crs_out,
           "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(os.path.join(folder, "job.json"), "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=1, ensure_ascii=False)
    zpath = os.path.join(run_dir, job_id + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in ["job.json", "script.py"] + files:
            z.write(os.path.join(folder, fn), fn)
    log(f"Job packed: {os.path.getsize(zpath) / 1e6:.2f} MB")
    return job_id, zpath


# ------------------------------------------------------------------ code that runs on Colab
# Step 1: unpack the job and install packages. Step 2: run the script and zip OUTPUT_DIR.
# Names start with _qc so a user script does not overwrite them by chance.

def remote_setup_code(job_id):
    return f"""
import json, os, subprocess, sys, zipfile, shutil
_qc_dir = '/{REMOTE_ROOT}/{job_id}'
shutil.rmtree(_qc_dir, ignore_errors=True)
with zipfile.ZipFile(_qc_dir + '.zip') as _z:
    _z.extractall(_qc_dir)
with open(os.path.join(_qc_dir, 'job.json'), encoding='utf-8') as _fh:
    _qc_job = json.load(_fh)
assert _qc_job.get('format') == '{JOB_FORMAT}', 'This is not a QColab job.'
if _qc_job['pip']:
    print('Installing:', ' '.join(_qc_job['pip']))
    _r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q'] + _qc_job['pip'],
                        capture_output=True, text=True)
    if _r.returncode != 0:
        raise RuntimeError('pip install failed:\\n' + (_r.stderr or _r.stdout)[-2000:])
    print('Packages ready.')
else:
    print('No extra packages needed.')
"""


def remote_run_code(job_id):
    return f"""
import json, os, shutil, sys, time, traceback, types
_qc_dir = '/{REMOTE_ROOT}/{job_id}'
with open(os.path.join(_qc_dir, 'job.json'), encoding='utf-8') as _fh:
    _qc_job = json.load(_fh)
_qc_out = os.path.join(_qc_dir, 'output')
os.makedirs(_qc_out, exist_ok=True)
_qc_inputs = [os.path.join(_qc_dir, f) for f in _qc_job['inputs']]
_qc_ns = {{'__name__': '__main__', 'INPUTS': _qc_inputs, 'INPUT': _qc_inputs[0] if _qc_inputs else None,
          'INPUT_NAMES': _qc_job['input_names'], 'PARAMS': _qc_job['params'], 'OUTPUT_DIR': _qc_out,
          'CRS': _qc_job['crs']}}
# the same names can be imported: from qcolab_job import INPUT, PARAMS, OUTPUT_DIR
_qc_mod = types.ModuleType('qcolab_job')
_qc_mod.__dict__.update({{k: v for k, v in _qc_ns.items() if k.isupper()}})
sys.modules['qcolab_job'] = _qc_mod
os.chdir(_qc_dir)
with open(os.path.join(_qc_dir, _qc_job['script']), encoding='utf-8') as _fh:
    _qc_code = _fh.read()
_qc_t = time.time()
exec(compile(_qc_code, 'script.py', 'exec'), _qc_ns)
print(f'Script finished in {{time.time() - _qc_t:.1f}} s.')
shutil.make_archive(_qc_dir + '_result', 'zip', _qc_out)
print('QCOLAB_RESULT=' + _qc_dir + '_result.zip')
"""


# ------------------------------------------------------------------ results
def unpack_result(result_zip, run_dir):
    out = os.path.join(run_dir, "output")
    os.makedirs(out, exist_ok=True)
    with zipfile.ZipFile(result_zip) as z:
        for member in z.namelist():
            target = os.path.realpath(os.path.join(out, member))
            if not target.startswith(os.path.realpath(out) + os.sep):
                raise QColabError(f"Unsafe file name in the result: {member}")
        z.extractall(out)
    files = []
    for root, _, names in os.walk(out):
        for fn in sorted(names):
            files.append(os.path.join(root, fn))
    return out, files


def _load_look(layer, qml):
    """Take colours, labels and legend from a result's .qml, but not actions or form code: those could
    carry Python that runs inside QGIS, and result files come from a script."""
    cat = QgsMapLayer.StyleCategory
    doc = QDomDocument()
    with open(qml, encoding="utf-8") as fh:
        doc.setContent(fh.read())
    # not loadNamedStyle: for a GeoPackage it also applies the complete style stored inside the file
    layer.importNamedStyle(doc, cat.Symbology | cat.Labeling | cat.Rendering | cat.Legend)


def add_result_layers(files, group_name, log=print, added_layers=None):
    """Open every map file of the result as a layer in a new group; returns the number of layers.

    ``added_layers``, if given, is a list that receives the new layers."""
    project = QgsProject.instance()
    group = None
    added = 0
    vec_opts, ras_opts = QgsVectorLayer.LayerOptions(), QgsRasterLayer.LayerOptions()
    vec_opts.loadDefaultStyle = ras_opts.loadDefaultStyle = False      # see _load_look
    skip_parts = {".shx", ".dbf", ".prj", ".cpg", ".aux.xml", ".ovr"}
    for path in files:
        low = path.lower()
        if any(low.endswith(s) for s in skip_parts):
            continue
        layers = []
        base = os.path.splitext(os.path.basename(path))[0]
        if low.endswith(MAP_VECTOR):
            if low.endswith(".csv"):
                continue          # tables come back as files; not opened automatically
            ds = ogr.Open(path)
            names = [ds.GetLayerByIndex(i).GetName() for i in range(ds.GetLayerCount())] if ds else []
            ds = None
            names = [n for n in names if n != "layer_styles"]      # QGIS's own style table, not a map layer
            for lname in names:
                uri = f"{path}|layername={lname}" if len(names) > 1 or low.endswith(".gpkg") else path
                layers.append(QgsVectorLayer(uri, lname if len(names) > 1 else base, "ogr", vec_opts))
        elif low.endswith(MAP_RASTER):
            layers.append(QgsRasterLayer(path, base, "gdal", ras_opts))
        for lyr in layers:
            if not lyr.isValid():
                log(f"Could not open {os.path.basename(path)} as a layer.")
                continue
            if group is None:
                group = project.layerTreeRoot().insertGroup(0, group_name)
            qml = os.path.splitext(path)[0] + ".qml"
            if os.path.isfile(qml):
                _load_look(lyr, qml)
            project.addMapLayer(lyr, False)
            group.addLayer(lyr)
            added += 1
            if added_layers is not None:
                added_layers.append(lyr)
            log(f"Added layer: {lyr.name()}")
    return added


def runs_disk_usage(runs_root):
    """Return (folder_count, total_bytes) under ``runs_root``."""
    if not os.path.isdir(runs_root):
        return 0, 0
    folders = [os.path.join(runs_root, d) for d in os.listdir(runs_root)
               if os.path.isdir(os.path.join(runs_root, d))]
    total = 0
    for root, _, names in os.walk(runs_root):
        for fn in names:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return len(folders), total


def cleanup_runs(runs_root, keep=3):
    """Remove older run directories under ``runs_root``, keeping the newest ``keep`` runs."""
    if not os.path.isdir(runs_root):
        return 0, 0
    entries = []
    for name in os.listdir(runs_root):
        full = os.path.join(runs_root, name)
        if os.path.isdir(full):
            try:
                mtime = os.path.getmtime(full)
            except OSError:
                mtime = 0
            entries.append((mtime, full))
    entries.sort(reverse=True)
    removed, freed = 0, 0
    for _, full in entries[max(0, keep):]:
        size = 0
        for root, _, names in os.walk(full):
            for fn in names:
                try:
                    size += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
        shutil.rmtree(full, ignore_errors=True)
        if not os.path.exists(full):
            removed += 1
            freed += size
    return removed, freed

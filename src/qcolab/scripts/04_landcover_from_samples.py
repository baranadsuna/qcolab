# @name   Land-cover map from my own sample areas (random forest)
# @name_tr  Kendi örnek alanlarımdan arazi örtüsü haritası (random forest)
# @about  You draw a few sample areas per class (for example forest, water, built-up); the model learns
# @about  from them, classifies the whole image and measures how accurate it is.
# @about_tr  Her sınıf için birkaç örnek alan çizersin (örneğin orman, su, yapılaşmış); model onlardan
# @about_tr  öğrenir, bütün görüntüyü sınıflandırır ve ne kadar doğru olduğunu ölçer.
# @result  A coloured class map with your class names, plus an accuracy report with areas in hectares.
# @result_tr  Senin sınıf adlarınla renkli bir harita ve hektar alanlarıyla bir doğruluk raporu gelir.
# @inputs raster&vector
# @gpu    no
# @pip    rasterio geopandas
# @param  field class | Column with the class name
# @param  trees 200 | Number of trees
# @param  max_pixels 5000 | Most sample pixels used per class
# @param  seed 42 | Random seed (same seed = same result)
# @param  confidence false | Also return a confidence map (%)
# @param_tr  field | Sınıf adının yazdığı sütun
# @param_tr  trees | Ağaç sayısı
# @param_tr  max_pixels | Sınıf başına en çok kullanılacak örnek piksel
# @param_tr  seed | Rastgelelik tohumu (aynı tohum = aynı sonuç)
# @param_tr  confidence | Güven haritasını da getir (%)

import html
import os

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import cohen_kappa_score, confusion_matrix
from qcolab_job import INPUTS, OUTPUT_DIR, PARAMS  # given by QColab when the job runs

field, seed = str(PARAMS["field"]).strip(), int(PARAMS["seed"])
trees, max_pixels = int(PARAMS["trees"]), int(PARAMS["max_pixels"])
if trees < 1 or max_pixels < 10:
    raise ValueError("Use at least 1 tree and at least 10 sample pixels per class.")
image, samples = INPUTS[0], INPUTS[1]          # QColab sends the image first, then the sample areas
rng = np.random.default_rng(seed)

# ---------------------------------------------------------------- 1. sample areas
gdf = gpd.read_file(samples)
match = [c for c in gdf.columns if c.lower() == field.lower() and c != gdf.geometry.name]
if not match:
    cols = ", ".join(c for c in gdf.columns if c != gdf.geometry.name) or "none"
    raise ValueError(f"The sample layer has no column '{field}'. Its columns are: {cols}. "
                     "Type the right one in 'Column with the class name'.")
gdf["_cls"] = gdf[match[0]].map(lambda v: "" if v is None or v != v else
                                str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip())
gdf = gdf[(gdf["_cls"] != "") & gdf.geometry.notna() & ~gdf.geometry.is_empty].reset_index(drop=True)
classes = sorted(gdf["_cls"].unique())
if len(classes) < 2:
    raise ValueError(f"At least 2 different classes are needed in '{match[0]}' (found {len(classes)}).")
if len(classes) > 254:
    raise ValueError(f"'{match[0]}' has {len(classes)} different values. That is not a class column.")


def valid_mask(src, data, window=None):
    """Pixels with real data. Images without a nodata value get empty (all-zero) edges when reprojected."""
    ok = (src.dataset_mask(window=window) > 0) & np.isfinite(data).all(axis=0)
    if src.nodata is None:
        ok &= (data != 0).any(axis=0)
    return ok


with rasterio.open(image) as src:
    if gdf.crs is not None and src.crs is not None and gdf.crs != src.crs:
        gdf = gdf.to_crs(src.crs)
    # every area gets its own number, so all pixels of one area can be kept together later
    size, form = (src.height, src.width), src.transform
    area_id = rasterize(((g, i + 1) for i, g in enumerate(gdf.geometry)), out_shape=size, transform=form,
                        fill=0, dtype="int32")
    small = sorted(set(range(1, len(gdf) + 1)) - set(np.unique(area_id).tolist()))
    if small:                                  # areas smaller than a pixel: take the pixels they touch
        extra = rasterize(((gdf.geometry[i - 1], i) for i in small), out_shape=size, transform=form,
                          fill=0, dtype="int32", all_touched=True)
        area_id = np.where(area_id == 0, extra, area_id)
    xs, ids = [], []
    for _, win in src.block_windows(1):
        part = area_id[win.row_off:win.row_off + win.height, win.col_off:win.col_off + win.width]
        if part.any():
            data = src.read(window=win).astype("float32")
            use = (part > 0) & valid_mask(src, data, win)
            xs.append(data[:, use].T)
            ids.append(part[use])
    bands, pixel_area = src.count, abs(form.a * form.e - form.b * form.d)
    metric = bool(src.crs and src.crs.is_projected and src.crs.linear_units_factor[1] == 1)
if not xs or not sum(len(i) for i in ids):
    raise ValueError("The sample areas do not lie on the image. Check that both cover the same place.")
x, ids = np.concatenate(xs), np.concatenate(ids)
y = np.array([classes.index(c) for c in gdf["_cls"]])[ids - 1]

keep = []
for k, name in enumerate(classes):
    idx = np.flatnonzero(y == k)
    areas = len(np.unique(ids[idx]))
    if areas < 2:
        raise ValueError(f"Class '{name}' has {areas} sample area(s) on image data. Draw at least 2 separate "
                         "areas per class: one to learn from and one to test with (5 or more is better).")
    if idx.size > max_pixels:                  # take evenly from all areas, so a small one is not lost
        idx = rng.permutation(idx)
        order = np.argsort(ids[idx], kind="stable")
        _, first, n = np.unique(ids[idx][order], return_index=True, return_counts=True)
        rank = np.empty(idx.size, dtype="int64")
        rank[order] = np.arange(idx.size) - np.repeat(first, n)
        idx = idx[np.argsort(rank, kind="stable")[:max_pixels]]
    keep.append(np.sort(idx))
    print(f"{name}: {areas} areas, {keep[-1].size:,} pixels used")
keep = np.concatenate(keep)
x, y, ids = x[keep], y[keep], ids[keep]


def forest():
    return RandomForestClassifier(n_estimators=trees, class_weight="balanced_subsample", n_jobs=-1,
                                  random_state=seed)


# ---------------------------------------------------------------- 2. accuracy
# Neighbouring pixels are nearly identical. If pixels of one area were in both the learning and the test
# part, the accuracy would look far too good. So whole areas are held out: each area is predicted by a
# model that never saw any of its pixels.
fold = np.zeros(len(gdf) + 1, dtype=int)
n_folds = 5
for k in range(len(classes)):
    areas = rng.permutation(np.unique(ids[y == k]))
    fold[areas] = np.arange(areas.size) % n_folds
pred = np.full(y.size, -1)
for f in range(n_folds):
    test = fold[ids] == f
    if test.any():
        pred[test] = forest().fit(x[~test], y[~test]).predict(x[test])
cm = confusion_matrix(y, pred, labels=range(len(classes)))
overall, kappa = np.trace(cm) / cm.sum(), cohen_kappa_score(y, pred)
print(f"Overall accuracy on held-out areas: {100 * overall:.1f} %")

# ---------------------------------------------------------------- 3. map of the whole image
model = forest().fit(x, y)
counts = np.zeros(len(classes), dtype="int64")
want_conf = bool(PARAMS["confidence"])
with rasterio.open(image) as src:
    opts = {"driver": "GTiff", "height": src.height, "width": src.width, "count": 1, "dtype": "uint8",
            "crs": src.crs, "transform": src.transform, "compress": "deflate", "tiled": True}
    out = rasterio.open(os.path.join(OUTPUT_DIR, "landcover.tif"), "w", nodata=0, **opts)
    conf = rasterio.open(os.path.join(OUTPUT_DIR, "landcover_confidence.tif"), "w", nodata=255,
                         **opts) if want_conf else None
    step = 512
    for row in range(0, src.height, step):
        for col in range(0, src.width, step):
            win = rasterio.windows.Window(col, row, min(step, src.width - col), min(step, src.height - row))
            data = src.read(window=win).astype("float32")
            ok = valid_mask(src, data, win)
            lab, sure = np.zeros(ok.shape, "uint8"), np.full(ok.shape, 255, "uint8")
            if ok.any():
                prob = model.predict_proba(data[:, ok].T)
                best = prob.argmax(axis=1)
                lab[ok] = best + 1
                sure[ok] = np.round(100 * prob.max(axis=1))
                counts += np.bincount(best, minlength=len(classes))
            out.write(lab, 1, window=win)
            if conf is not None:
                conf.write(sure, 1, window=win)
    out.close()
    if conf is not None:
        conf.close()

# ---------------------------------------------------------------- 4. colours and report
KNOWN = [(("water", "su", "lake", "göl", "river", "nehir", "deniz", "sea"), "#3B7DD8"),
         (("forest", "tree", "orman", "ağaç"), "#2E7D32"),
         (("grass", "çayır", "mera", "park", "green", "yeşil"), "#9CCC65"),
         (("shrub", "maki", "çalı"), "#B08D3C"),
         (("crop", "farm", "agri", "tarım", "tarla"), "#F2D16B"),
         (("built", "urban", "building", "yapı", "kent", "bina"), "#D9534F"),
         (("road", "yol", "asphalt", "asfalt"), "#6D6D6D"),
         (("bare", "soil", "çıplak", "toprak"), "#C9A98A")]
SPARE = ["#8E63CE", "#E68A2E", "#2BB3A3", "#E07BB0", "#5C6BC0", "#A1887F", "#7CB342", "#EC407A"]
colours, spare = [], 0
for name in classes:
    words = name.lower().replace("-", " ").replace("_", " ").split()
    hit = next((c for keys, c in KNOWN if c not in colours and any(
        w == key or (len(key) > 3 and w.startswith(key)) for w in words for key in keys)), None)
    if hit is None:
        hit, spare = SPARE[spare % len(SPARE)], spare + 1
    colours.append(hit)
entries = "".join(f'<paletteEntry value="{i}" color="{c}" alpha="255" label="{html.escape(n)}"/>'
                  for i, (n, c) in enumerate(zip(classes, colours), 1))
with open(os.path.join(OUTPUT_DIR, "landcover.qml"), "w", encoding="utf-8") as fh:
    fh.write('<!DOCTYPE qgis PUBLIC "http://mrcc.com/qgis.dtd" "SYSTEM"><qgis version="3.22"><pipe>'
             '<rasterrenderer type="paletted" band="1" opacity="1" alphaBand="-1" nodataColor="">'
             f'<colorPalette>{entries}</colorPalette></rasterrenderer></pipe></qgis>')

lines = [f"Overall accuracy: {100 * overall:.1f} %   (kappa {kappa:.2f})",
         "Measured on sample areas the model had not seen.",
         f"{len(np.unique(ids))} areas, {y.size:,} pixels, {bands} band(s), {trees} trees", "",
         "Class: found = share of the real class that was found;",
         "       right = share of the mapped class that is right", ""]
for k, name in enumerate(classes):
    found = 100 * cm[k, k] / cm[k].sum()
    right = f"{100 * cm[k, k] / cm[:, k].sum():.0f} %" if cm[:, k].sum() else "-"
    share = 100 * counts[k] / max(counts.sum(), 1)
    area = f"{counts[k] * pixel_area / 10000:,.1f} ha" if metric else f"{counts[k]:,} px"
    lines.append(f"{k + 1}. {name}: found {found:.0f} %, right {right}, map {area} ({share:.1f} %)")
    wrong = cm[k].copy()
    wrong[k] = 0
    if wrong.max() > 0.1 * cm[k].sum():
        lines.append(f"   often confused with: {classes[int(wrong.argmax())]}")
lines += ["", "Areas are counted from map pixels and are not corrected for classification errors."]
fewest = min(len(np.unique(ids[y == k])) for k in range(len(classes)))
if fewest < 5:
    lines.append(f"Few areas in some class (only {fewest}): the accuracy is a rough guess. Draw 5 or more.")
with open(os.path.join(OUTPUT_DIR, "accuracy_report.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
with open(os.path.join(OUTPUT_DIR, "confusion_matrix.csv"), "w", encoding="utf-8-sig") as fh:
    def cell(t):
        return '"' + str(t).replace('"', '""') + '"'
    fh.write(",".join([cell("real \\ mapped")] + [cell(c) for c in classes]) + "\n")
    for name, row in zip(classes, cm):
        fh.write(",".join([cell(name)] + [str(int(v)) for v in row]) + "\n")
print("\n".join(lines))

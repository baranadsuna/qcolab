# @name   Land-cover classes from a satellite image (k-means)
# @name_tr  Uydu görüntüsünden arazi örtüsü sınıfları (k-means)
# @about  Groups the pixels of one multiband raster into k spectral clusters (unsupervised) and returns
# @about  a class raster (1..k). The clusters are not named: you decide what each one is by looking.
# @about_tr  Çok bantlı bir rasterin piksellerini k spektral kümeye ayırır (denetimsiz) ve sınıf rasteri
# @about_tr  (1..k) döndürür. Kümelerin adı yoktur: hangisinin ne olduğuna haritaya bakıp sen karar verirsin.
# @result  A new raster layer with class numbers 1..k, added to the map.
# @result_tr  Haritaya 1..k sınıf numaralı yeni bir raster eklenir.
# @inputs raster
# @gpu    no
# @pip    rasterio
# @param  clusters 6 | Number of clusters (k)
# @param  sample 200000 | Pixels used to learn the clusters
# @param  seed 42 | Random seed (same seed = same result)
# @param_tr  clusters | Küme sayısı (k)
# @param_tr  sample | Kümeleri öğrenmek için kullanılan piksel sayısı
# @param_tr  seed | Rastgelelik tohumu (aynı tohum = aynı sonuç)

import os

import numpy as np
import rasterio
from sklearn.cluster import MiniBatchKMeans
from qcolab_job import INPUT, OUTPUT_DIR, PARAMS  # given by QColab when the job runs

k, n_sample, seed = int(PARAMS["clusters"]), int(PARAMS["sample"]), int(PARAMS["seed"])
if not (2 <= k <= 65535):
    raise ValueError(f"Number of clusters (k) must be between 2 and 65535 (got {k}).")
with rasterio.open(INPUT) as src:
    data = src.read().astype("float32")
    valid = src.dataset_mask() > 0
    profile = src.profile.copy()

bands, h, w = data.shape
x = data.reshape(bands, -1).T
ok = valid.ravel() & np.isfinite(x).all(axis=1)
xv = x[ok]
if xv.shape[0] < k:
    raise ValueError(f"Only {xv.shape[0]} valid pixels found; need at least {k} pixels for {k} clusters.")
mean, std = xv.mean(axis=0), xv.std(axis=0)
std[std == 0] = 1
xv = (xv - mean) / std
print(f"{bands} band(s), {xv.shape[0]:,} valid pixels")

rng = np.random.default_rng(seed)
pick = rng.choice(xv.shape[0], size=min(n_sample, xv.shape[0]), replace=False)
model = MiniBatchKMeans(n_clusters=k, random_state=seed, n_init=3, batch_size=4096).fit(xv[pick])

out_dtype = "uint8" if k <= 255 else "uint16"
labels = np.zeros(h * w, dtype=out_dtype)
idx = np.flatnonzero(ok)
for start in range(0, idx.size, 1_000_000):
    part = idx[start:start + 1_000_000]
    labels[part] = model.predict(xv[start:start + part.size]) + 1

profile.update(count=1, dtype=out_dtype, nodata=0, compress="deflate")
profile.pop("photometric", None)
with rasterio.open(os.path.join(OUTPUT_DIR, "clusters.tif"), "w", **profile) as dst:
    dst.write(labels.reshape(h, w), 1)

counts = np.bincount(labels[ok], minlength=k + 1)[1:]
for c, n in enumerate(counts, 1):
    print(f"cluster {c}: {n:,} px ({100 * n / max(counts.sum(), 1):.1f} %)")

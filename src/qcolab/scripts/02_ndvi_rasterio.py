# @name   Vegetation map (NDVI) from a satellite image
# @name_tr  Uydu görüntüsünden bitki örtüsü haritası (NDVI)
# @about  Computes NDVI = (NIR - Red) / (NIR + Red) for one multiband raster and returns it as a GeoTIFF.
# @about  Set the band numbers of your image (Sentinel-2 10 m stack B2,B3,B4,B8: red 3, NIR 4).
# @about_tr  Çok bantlı bir raster için NDVI = (NIR - Kırmızı) / (NIR + Kırmızı) hesaplar. Görüntünün bant
# @about_tr  numaralarını yaz (Sentinel-2 10 m yığını B2,B3,B4,B8 ise: kırmızı 3, NIR 4).
# @result  A new raster layer with NDVI from -1 to 1 (high = green vegetation), added to the map.
# @result_tr  Haritaya -1 ile 1 arası NDVI değerli yeni bir raster eklenir (yüksek = yeşil bitki örtüsü).
# @inputs raster
# @gpu    no
# @pip    rasterio
# @param  red_band 3 | Red band number
# @param  nir_band 4 | Near-infrared band number
# @param  offset 0 | Subtract from both bands first (Sentinel-2 L2A since 25 Jan 2022: 1000)
# @param_tr  red_band | Kırmızı bant numarası
# @param_tr  nir_band | Yakın kızılötesi (NIR) bant numarası
# @param_tr  offset | Önce iki banttan da çıkar (Sentinel-2 L2A, 25 Ocak 2022'den beri: 1000)

import os

import numpy as np
import rasterio
from qcolab_job import INPUT, OUTPUT_DIR, PARAMS  # given by QColab when the job runs

red_b, nir_b = int(PARAMS["red_band"]), int(PARAMS["nir_band"])
offset = float(PARAMS["offset"])
with rasterio.open(INPUT) as src:
    if max(red_b, nir_b) > src.count:
        raise ValueError(f"The image has {src.count} band(s); band {max(red_b, nir_b)} does not exist.")
    red = src.read(red_b).astype("float32") - offset
    nir = src.read(nir_b).astype("float32") - offset
    valid = (src.read_masks(red_b) > 0) & (src.read_masks(nir_b) > 0)
    profile = src.profile.copy()

den = nir + red
ok = valid & (den != 0)
ndvi = np.full(red.shape, -9999, dtype="float32")
ndvi[ok] = (nir[ok] - red[ok]) / den[ok]

profile.update(count=1, dtype="float32", nodata=-9999, compress="deflate", predictor=3)
profile.pop("photometric", None)
with rasterio.open(os.path.join(OUTPUT_DIR, "ndvi.tif"), "w", **profile) as dst:
    dst.write(ndvi, 1)

v = ndvi[ok]
print(f"NDVI for {v.size:,} pixels: min {v.min():.3f}, mean {v.mean():.3f}, max {v.max():.3f}")

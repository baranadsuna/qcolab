"""Turn plain-language requests (EN/TR) into real, inspectable QColab Python scripts.

A fixed set of rules on this computer (offline, no AI service, no account) turns short sentences such as
"Draw a 10 m buffer around buildings and merge them" into runnable scripts for common vector and raster jobs:
buffer, dissolve, centroid, convex hull, simplify, area/length, clip, NDVI, k-means land cover, machine check.
"""

import re
import unicodedata

from . import scripts


_TR_MAP = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
_STOP_WORDS = {
    "katman", "katmani", "katmanini", "katmanlari", "katmanlarinin", "katmanlar",
    "layer", "layers", "icin", "ile", "ve", "bir", "olan", "hepsi", "hepsinin",
    "etrafina", "cevresi", "cevresine", "goruyorsun", "goruyosun", "ciz", "yap",
    "draw", "make", "create", "around", "all", "the", "for", "and", "with", "from",
    "of", "in", "on", "to", "bu", "su", "o", "mi", "mu", "lik", "luk", "metre", "meter", "meters",
}

_SYNONYM_GROUPS = (
    {"bina", "binalar", "building", "buildings", "yapi", "yapilar", "structure"},
    {"yol", "yollar", "road", "roads", "street", "streets", "sokak", "cadde"},
    {"durak", "duraklar", "stop", "stops", "bus", "otobus"},
    {"parsel", "parseller", "parcel", "parcels", "ada", "lot"},
    {"park", "parklar", "yesil", "green", "tree", "trees", "agac", "agaclar"},
    {"su", "nehir", "dere", "water", "river", "stream", "lake", "gol"},
    {"uydu", "goruntu", "raster", "image", "satellite", "sentinel", "landsat", "dem"},
    {"nokta", "noktalar", "point", "points"},
    {"cizgi", "cizgiler", "line", "lines"},
    {"alan", "alanlar", "poligon", "polygon", "polygons"},
)


def _norm(text):
    text = (text or "").translate(_TR_MAP).lower()
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", _norm(text)) if len(t) >= 2]


def _expand_synonyms(words):
    out = set(words)
    for grp in _SYNONYM_GROUPS:
        for w in list(words):
            if w in grp or any(len(g) >= 3 and (w.startswith(g) or g.startswith(w)) for g in grp):
                out.update(grp)
    return out


def match_layers_in_prompt(prompt, layers):
    """Return layers whose name is clearly referenced in ``prompt`` (handles EN/TR stems)."""
    p_norm = _norm(prompt)
    p_toks = [t for t in _tokens(prompt) if t not in _STOP_WORDS]
    if not p_toks:
        return []
    p_expanded = _expand_synonyms(p_toks)
    scored = []
    for lyr in layers:
        l_norm = _norm(lyr.name())
        if l_norm and len(l_norm) >= 3 and l_norm in p_norm:
            scored.append((3, lyr))
            continue
        l_toks = [t for t in _tokens(lyr.name()) if t not in _STOP_WORDS and len(t) >= 3]
        if not l_toks:
            continue
        exact_stem = any(
            pt == lt or (len(lt) >= 4 and pt.startswith(lt[:4])) or (len(pt) >= 4 and lt.startswith(pt[:4]))
            for pt in p_toks for lt in l_toks
        )
        if exact_stem:
            scored.append((2, lyr))
            continue
        l_expanded = _expand_synonyms(l_toks)
        if l_expanded & p_expanded:
            scored.append((1, lyr))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    return [lyr for s, lyr in scored if s == best]


def _extract_distance_m(prompt, default=50.0):
    """Extract a metric distance such as '10m', '10 m', '25.5 metre', '0.5 km' -> metres."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|kilometre|kilometer|m|metre|meter|metrelik|mlik|m'lik)\b",
                  _norm(prompt))
    if m:
        val = float(m.group(1).replace(",", "."))
        return val * 1000.0 if m.group(2).startswith("k") else val
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m|metre|meter)", _norm(prompt))
    if m:
        return float(m.group(1).replace(",", "."))
    return default


def _extract_int(prompt, patterns, default):
    text = _norm(prompt)
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            try:
                return int(m.group(1))
            except (TypeError, ValueError):
                pass
    return default


def translate_locally(prompt, layers=()):
    """Deterministically translate common EN/TR GIS requests into a runnable QColab Script.

    Returns a :class:`scripts.Script` if the prompt matches a built-in GIS operation, or ``None``
    when no built-in rule fits the request.
    """
    raw = (prompt or "").strip()
    if not raw:
        return None
    p = _norm(raw)

    # 1. Machine / GPU / Colab test
    if any(k in p for k in ("makine test", "machine test", "check machine", "colab calisiyor",
                            "test colab", "gpu test", "speed test", "hiz testi")):
        for s in scripts.bundled():
            if s.input_kind == "none":
                return s

    # 2. Buffer / Tampon
    if any(k in p for k in ("buffer", "tampon", "etrafina", "cevresine", "cevreleyen alan")):
        dist = _extract_distance_m(raw, 50.0)
        dissolve = any(k in p for k in ("dissolve", "birlestir", "merge", "tek parca", "tek sekil", "birlesik"))
        dist_str = str(int(dist)) if dist == int(dist) else f"{dist:g}"
        code = f"""# @name   Buffer ({dist_str} m)
# @name_tr  Tampon ({dist_str} m)
# @about  Draws a {dist_str} m buffer around every feature{' and merges them into one shape' if dissolve else ''}.
# @about_tr  Her nesnenin etrafina {dist_str} m tampon cizer{' ve tek sekilde birlestirir' if dissolve else ''}.
# @result  A new polygon layer with {dist_str} m buffers, added to the map.
# @result_tr  Haritaya {dist_str} m tamponlardan olusan yeni bir alan katmani eklenir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
print(f"Read {{len(gdf)}} features from '{{INPUT_NAMES[0]}}' ({{gdf.crs}})")
if gdf.crs is not None and gdf.crs.is_geographic:
    raise ValueError("The layer is in degrees. Keep 'Send in EPSG:5253' enabled under Advanced settings.")

try:
    gdf["geometry"] = gdf.geometry.buffer({dist!r}, quad_segs=8)
except TypeError:
    gdf["geometry"] = gdf.geometry.buffer({dist!r}, resolution=8)
{"gdf = gdf[['geometry']].dissolve()" if dissolve else "# Keep separate buffer features"}

out = os.path.join(OUTPUT_DIR, "buffer_{dist_str}m.gpkg")
gdf.to_file(out, layer="buffer_{dist_str}m", driver="GPKG")
print(f"Wrote {{len(gdf)}} buffer feature(s), total area {{gdf.area.sum():,.1f}} m2")
"""
        return scripts.Script(code)

    # 3. NDVI
    if "ndvi" in p or ("bitki" in p and ("ortusu" in p or "indeks" in p or "harita" in p)) or "vegetation index" in p:
        red = _extract_int(raw, [r"(?:red|kirmizi|b4)\s*[:=]?\s*(\d+)", r"(\d+)\s*(?:red|kirmizi)"], 3)
        nir = _extract_int(raw, [r"(?:nir|kizilotesi|b8)\s*[:=]?\s*(\d+)", r"(\d+)\s*(?:nir|kizilotesi)"], 4)
        offset = 1000 if ("sentinel" in p and ("1000" in p or "2022" in p or "l2a" in p)) else 0
        code = f"""# @name   NDVI vegetation map (R={red}, NIR={nir})
# @name_tr  NDVI bitki ortusu haritasi (R={red}, NIR={nir})
# @about  Computes NDVI = (NIR - Red) / (NIR + Red) using band {red} (Red) and band {nir} (NIR).
# @about_tr  Bant {red} (Kirmizi) ve bant {nir} (NIR) ile NDVI hesaplar.
# @result  A new NDVI GeoTIFF raster (-1 to 1), added to the map.
# @result_tr  Haritaya -1 ile 1 arasi yeni bir NDVI raster katmani eklenir.
# @inputs raster
# @gpu    no
# @pip    rasterio

import os
import numpy as np
import rasterio

with rasterio.open(INPUT) as src:
    if max({red}, {nir}) > src.count:
        raise ValueError(f"Image has {{src.count}} band(s); requested Red={red}, NIR={nir}.")
    red = src.read({red}).astype("float32") - {offset}
    nir = src.read({nir}).astype("float32") - {offset}
    valid = (src.read_masks({red}) > 0) & (src.read_masks({nir}) > 0)
    profile = src.profile.copy()

den = nir + red
ok = valid & (den != 0)
ndvi = np.full(red.shape, -9999.0, dtype="float32")
ndvi[ok] = (nir[ok] - red[ok]) / den[ok]

profile.update(count=1, dtype="float32", nodata=-9999.0, compress="deflate", predictor=3)
profile.pop("photometric", None)
with rasterio.open(os.path.join(OUTPUT_DIR, "ndvi.tif"), "w", **profile) as dst:
    dst.write(ndvi, 1)

v = ndvi[ok]
print(f"NDVI for {{v.size:,}} pixels: min {{v.min():.3f}}, mean {{v.mean():.3f}}, max {{v.max():.3f}}")
"""
        return scripts.Script(code)

    # 4. K-Means / Land-cover clustering
    if any(k in p for k in ("kmeans", "k-means", "k means", "kumele", "arazi ortusu", "land cover",
                            "land-cover", "sinifla", "cluster")):
        k = _extract_int(raw, [r"(\d+)\s*(?:sinif|kume|class|classes|cluster|clusters)",
                               r"(?:k|clusters?)\s*[:=]\s*(\d+)"], 6)
        k = max(2, min(k, 250))
        code = f"""# @name   Land-cover clusters ({k} classes)
# @name_tr  Arazi ortusu kumeleme ({k} sinif)
# @about  Groups raster pixels into {k} spectral classes using MiniBatchKMeans.
# @about_tr  Raster piksellerini MiniBatchKMeans ile {k} spektral sinifa ayirir.
# @result  A new raster layer with classes 1..{k}, added to the map.
# @result_tr  Haritaya 1..{k} sinifli yeni bir raster katmani eklenir.
# @inputs raster
# @gpu    no
# @pip    rasterio

import os
import numpy as np
import rasterio
from sklearn.cluster import MiniBatchKMeans

with rasterio.open(INPUT) as src:
    data = src.read().astype("float32")
    valid = src.dataset_mask() > 0
    profile = src.profile.copy()

bands, h, w = data.shape
x = data.reshape(bands, -1).T
ok = valid.ravel() & np.isfinite(x).all(axis=1)
xv = x[ok]
mean, std = xv.mean(axis=0), xv.std(axis=0)
std[std == 0] = 1
xv = (xv - mean) / std

rng = np.random.default_rng(42)
pick = rng.choice(xv.shape[0], size=min(200000, xv.shape[0]), replace=False)
model = MiniBatchKMeans(n_clusters={k}, random_state=42, n_init=3, batch_size=4096).fit(xv[pick])

labels = np.zeros(h * w, dtype="uint8")
idx = np.flatnonzero(ok)
for start in range(0, idx.size, 1_000_000):
    part = idx[start:start + 1_000_000]
    labels[part] = model.predict(xv[start:start + part.size]) + 1

profile.update(count=1, dtype="uint8", nodata=0, compress="deflate")
profile.pop("photometric", None)
with rasterio.open(os.path.join(OUTPUT_DIR, "clusters_{k}.tif"), "w", **profile) as dst:
    dst.write(labels.reshape(h, w), 1)
print(f"Created {k} clusters from {{xv.shape[0]:,}} valid pixels.")
"""
        return scripts.Script(code)

    # 5. Centroids / Merkez nokta
    if any(k in p for k in ("centroid", "merkez nokta", "agirlik merkezi", "orta nokta", "center point")):
        code = """# @name   Feature centroids
# @name_tr  Nesne merkez noktalari
# @about  Creates a point layer at the centroid of every feature.
# @about_tr  Her nesnenin agirlik merkezinde bir nokta katmani olusturur.
# @result  A new point layer with centroids, added to the map.
# @result_tr  Haritaya merkez noktalardan olusan yeni bir nokta katmani eklenir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
if gdf.crs is not None and gdf.crs.is_geographic:
    raise ValueError("Layer is in degrees. Enable 'Send in EPSG:5253' under Advanced settings.")
gdf["geometry"] = gdf.geometry.centroid
out = os.path.join(OUTPUT_DIR, "centroids.gpkg")
gdf.to_file(out, layer="centroids", driver="GPKG")
print(f"Created {len(gdf)} centroid points.")
"""
        return scripts.Script(code)

    # 6. Convex hull / Dış kabuk
    if any(k in p for k in ("convex hull", "dis kabuk", "dis sinir", "zarf")):
        per_feat = any(k in p for k in ("her bir", "each", "ayri", "separate"))
        code = f"""# @name   Convex hull
# @name_tr  Dis kabuk (Convex hull)
# @about  Creates the convex hull polygon around {'each feature' if per_feat else 'the whole layer'}.
# @about_tr  {'Her nesne' if per_feat else 'Tum katman'} icin dis kabuk poligonu olusturur.
# @result  A new polygon layer with the convex hull, added to the map.
# @result_tr  Haritaya dis kabuk poligon katmani eklenir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
if {per_feat!r}:
    gdf["geometry"] = gdf.geometry.convex_hull
else:
    hull = gdf.geometry.union_all().convex_hull if hasattr(gdf.geometry, "union_all") else gdf.unary_union.convex_hull
    gdf = gpd.GeoDataFrame({{"source": [INPUT_NAMES[0]]}}, geometry=[hull], crs=gdf.crs)
out = os.path.join(OUTPUT_DIR, "convex_hull.gpkg")
gdf.to_file(out, layer="convex_hull", driver="GPKG")
print(f"Wrote {{len(gdf)}} convex hull polygon(s).")
"""
        return scripts.Script(code)

    # 7. Simplify / Basitleştir
    if any(k in p for k in ("simplify", "basitlestir", "sadelestir", "genellestir")):
        tol = _extract_distance_m(raw, 5.0)
        code = f"""# @name   Simplify geometry ({tol:g} m)
# @name_tr  Geometri basitlestirme ({tol:g} m)
# @about  Simplifies vector geometries with {tol:g} m tolerance while preserving topology.
# @about_tr  Vektor geometrileri {tol:g} m toleransla topolojiyi koruyarak basitlestirir.
# @result  A new simplified vector layer, added to the map.
# @result_tr  Haritaya basitlestirilmis yeni vektor katmani eklenir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
if gdf.crs is not None and gdf.crs.is_geographic:
    raise ValueError("Layer is in degrees. Enable 'Send in EPSG:5253' under Advanced settings.")
gdf["geometry"] = gdf.geometry.simplify({tol!r}, preserve_topology=True)
out = os.path.join(OUTPUT_DIR, "simplified.gpkg")
gdf.to_file(out, layer="simplified", driver="GPKG")
print(f"Simplified {{len(gdf)}} features with tolerance {tol:g} m.")
"""
        return scripts.Script(code)

    # 8. Area / Length statistics
    if any(k in p for k in ("alan hesapla", "alanini hesapla", "uzunluk hesapla", "calculate area",
                            "compute area", "area and length", "alan ve uzunluk", "m2 hesapla", "istatistik")):
        code = """# @name   Calculate metric area and length
# @name_tr  Metrik alan ve uzunluk hesapla
# @about  Adds area_m2 and length_m fields in metric coordinates (EPSG:5253) and writes a summary report.
# @about_tr  Metrik koordinatlarda (EPSG:5253) area_m2 ve length_m sutunlari ekler ve ozet rapor yazar.
# @result  A new vector layer with area_m2/length_m fields plus a summary text report.
# @result_tr  area_m2/length_m sutunlu yeni katman ve ozet metin raporu gelir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
if gdf.crs is not None and gdf.crs.is_geographic:
    raise ValueError("Layer is in degrees. Enable 'Send in EPSG:5253' under Advanced settings.")

gdf["area_m2"] = gdf.geometry.area.round(2)
gdf["length_m"] = gdf.geometry.length.round(2)

out = os.path.join(OUTPUT_DIR, "measured.gpkg")
gdf.to_file(out, layer="measured", driver="GPKG")

lines = [
    f"Layer: {INPUT_NAMES[0]}",
    f"CRS: {gdf.crs}",
    f"Features: {len(gdf):,}",
    f"Total area: {gdf['area_m2'].sum():,.2f} m2 ({gdf['area_m2'].sum() / 10000:,.2f} ha)",
    f"Mean area: {gdf['area_m2'].mean():,.2f} m2",
    f"Total length/perimeter: {gdf['length_m'].sum():,.2f} m",
]
with open(os.path.join(OUTPUT_DIR, "summary.txt"), "w", encoding="utf-8") as fh:
    fh.write("\\n".join(lines) + "\\n")
print("\\n".join(lines))
"""
        return scripts.Script(code)

    # 9. Dissolve / Merge all features
    if any(k in p for k in ("dissolve", "birlestir", "tek parca", "merge all", "union")):
        code = """# @name   Dissolve / merge features
# @name_tr  Nesneleri birlestir (Dissolve)
# @about  Merges all features of one vector layer into a single dissolved geometry.
# @about_tr  Vektor katmanindaki tum nesneleri tek bir geometride birlestirir.
# @result  A new dissolved vector layer, added to the map.
# @result_tr  Haritaya birlestirilmis yeni vektor katmani eklenir.
# @inputs vector
# @gpu    no

import os
import geopandas as gpd

gdf = gpd.read_file(INPUT)
out_gdf = gdf[["geometry"]].dissolve()
out = os.path.join(OUTPUT_DIR, "dissolved.gpkg")
out_gdf.to_file(out, layer="dissolved", driver="GPKG")
print(f"Dissolved {len(gdf)} features into {len(out_gdf)} geometry.")
"""
        return scripts.Script(code)

    # 10. Clip (2 vector layers)
    if any(k in p for k in ("clip", "kirp", "kes ")) and len(layers) >= 2:
        code = """# @name   Clip layer 1 by layer 2
# @name_tr  1. katmani 2. katmanla kirp (Clip)
# @about  Clips the first vector layer using the boundary of the second vector layer.
# @about_tr  Ilk vektor katmanini ikinci vektor katmaninin sinirina gore kirpar.
# @result  A new clipped vector layer, added to the map.
# @result_tr  Haritaya kirpilmis yeni vektor katmani eklenir.
# @inputs vector+
# @gpu    no

import os
import geopandas as gpd

if len(INPUTS) < 2:
    raise ValueError("Clip needs 2 ticked vector layers: first the target layer, second the clip mask.")
target = gpd.read_file(INPUTS[0])
mask = gpd.read_file(INPUTS[1])
if mask.crs != target.crs and target.crs is not None:
    mask = mask.to_crs(target.crs)
clipped = gpd.clip(target, mask)
out = os.path.join(OUTPUT_DIR, "clipped.gpkg")
clipped.to_file(out, layer="clipped", driver="GPKG")
print(f"Clipped '{INPUT_NAMES[0]}' by '{INPUT_NAMES[1]}': {len(clipped)} features kept.")
"""
        return scripts.Script(code)

    return None

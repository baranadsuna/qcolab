# @name   Draw buffers around features
# @name_tr  Nesnelerin çevresine tampon çiz
# @about  Draws a zone of the given distance around every point, line or polygon of one vector layer
# @about  (for example 300 m around bus stops), optionally merged into one shape.
# @about_tr  Bir vektör katmanındaki her noktanın, çizginin veya alanın çevresine verilen mesafede bir
# @about_tr  bölge çizer (örneğin durakların 300 m çevresi); istersen hepsini tek şekilde birleştirir.
# @result  A new polygon layer with the buffers, added to the map.
# @result_tr  Haritaya tamponlardan oluşan yeni bir alan katmanı eklenir.
# @inputs vector
# @gpu    no
# @param  distance 50 | Buffer distance (layer units; metres in EPSG:5253)
# @param  segments 8 | Segments per quarter circle
# @param  dissolve false | Merge all buffers into one shape
# @param_tr  distance | Tampon mesafesi (katman birimi; EPSG:5253'te metre)
# @param_tr  segments | Çeyrek daire başına kenar sayısı
# @param_tr  dissolve | Bütün tamponları tek şekilde birleştir

import os

import geopandas as gpd
from qcolab_job import INPUT, INPUT_NAMES, OUTPUT_DIR, PARAMS  # given by QColab when the job runs

gdf = gpd.read_file(INPUT)
print(f"Read {len(gdf)} features from '{INPUT_NAMES[0]}' ({gdf.crs})")
if gdf.crs is not None and gdf.crs.is_geographic:
    raise ValueError("The layer is in degrees. Turn on 'Send in EPSG:5253' under Advanced settings, "
                     "so the distance is in metres.")

distance, segments = float(PARAMS["distance"]), int(PARAMS["segments"])
try:
    gdf["geometry"] = gdf.geometry.buffer(distance, quad_segs=segments)      # GeoPandas 1.x
except TypeError:
    gdf["geometry"] = gdf.geometry.buffer(distance, resolution=segments)     # older GeoPandas
if PARAMS["dissolve"]:
    gdf = gdf[["geometry"]].dissolve()

out = os.path.join(OUTPUT_DIR, "buffer.gpkg")
gdf.to_file(out, layer="buffer", driver="GPKG")
print(f"Wrote {len(gdf)} buffer feature(s), total area {gdf.area.sum():,.0f} square units")

"""Cut the owner's QCO logo (flat near-black background) into transparent parts for the panel.

    python-qgis-ltr.bat tools/cut_logo.py <logo.png> <preview folder>

Writes to src/qcolab/icons: logo.png (whole), logo_q.png (green ring), logo_co.png (orange-yellow ribbon),
logo_arrow.png (cursor) - all on the same canvas, so drawing them on top of each other gives the logo -
and icon.png (128 px square: the Q with its arrow, readable at toolbar size). Colours are not redrawn.
"""
import colorsys
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as nd

src, preview = sys.argv[1], sys.argv[2]
icons = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "qcolab", "icons")
im = np.asarray(Image.open(src).convert("RGB")).astype(float)
bg = im[3, 3]
alpha = np.clip((im.max(2) - bg.max() - 4) / 70, 0, 1)
alpha[292:] = 0                                              # thin strip under the picture
rgb = np.clip((im - bg * (1 - alpha[..., None])) / np.maximum(alpha[..., None], 0.05), 0, 255)
rgba = np.dstack([rgb, alpha * 255]).astype("uint8")

solid = alpha > 0.5
labels, n = nd.label(solid)
sizes = nd.sum(solid, labels, range(1, n + 1))
for i in range(1, n + 1):
    if sizes[i - 1] > 20:
        ys, xs = np.where(labels == i)
        print("component", i, int(sizes[i - 1]), "x", xs.min(), xs.max(), "y", ys.min(), ys.max())
hue = np.vectorize(lambda r, g, b: colorsys.rgb_to_hsv(r, g, b)[0] * 360)(*(im[..., k] / 255 for k in range(3)))
arrow_id = labels[200, 180]
part = np.zeros(solid.shape, int)
part[solid & (labels == arrow_id)] = 3
part[solid & (part == 0) & (hue > 75) & (hue < 180)] = 1
part[solid & (part == 0)] = 2
idx = nd.distance_transform_edt(part == 0, return_distances=False, return_indices=True)
part = part[idx[0], idx[1]]                                  # soft edge pixels join the nearest part

ys, xs = np.where(solid)
pad = 6
box = (xs.min() - pad, ys.min() - pad, xs.max() + 1 + pad, ys.max() + 1 + pad)
print("crop box", [int(v) for v in box])
Image.fromarray(rgba).crop(box).save(os.path.join(icons, "logo.png"))
for key, name in ((1, "logo_q"), (2, "logo_co"), (3, "logo_arrow")):
    layer = rgba.copy()
    layer[part != key] = 0
    Image.fromarray(layer).crop(box).save(os.path.join(icons, name + ".png"))

q = rgba.copy()
q[part == 2] = 0
q = Image.fromarray(q)
q = q.crop(q.getbbox())
side = max(q.size)
square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
square.paste(q, ((side - q.width) // 2, (side - q.height) // 2))
square.resize((128, 128), Image.LANCZOS).save(os.path.join(icons, "icon.png"))

names = ["logo", "logo_q", "logo_co", "logo_arrow", "icon"]
sheet = Image.new("RGBA", (1140, 800), (255, 255, 255, 255))
sheet.paste((26, 26, 25, 255), (0, 0, 570, 800))
for i, name in enumerate(names):
    pic = Image.open(os.path.join(icons, name + ".png"))
    sheet.alpha_composite(pic, (10 if i % 2 == 0 else 580, 10 + (i // 2) * 262))
sheet.save(os.path.join(preview, "logo_parts.png"))

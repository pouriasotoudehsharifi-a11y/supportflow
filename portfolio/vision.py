"""Bounded local colour analysis for product photos; deliberately not object recognition."""

import base64
import colorsys
import io
from collections import Counter
from PIL import Image, ImageOps

PALETTE = {
    "blue": (42, 92, 196),
    "black": (25, 27, 30),
    "red": (194, 45, 48),
    "green": (48, 146, 76),
    "yellow": (224, 190, 40),
    "white": (235, 235, 235),
    "brown": (130, 82, 45),
    "purple": (130, 65, 170),
    "orange": (235, 126, 30),
    "gray": (135, 135, 135),
}


def inspect(images):
    counts = Counter()
    used = 0
    for data_uri in images:
        raw = base64.b64decode(data_uri.split(",", 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as src:
            # Image.verify is also applied at API boundary. EXIF orientation is interpreted only for analysis.
            im = ImageOps.exif_transpose(src).convert("RGBA")
            im.thumbnail((120, 120))
            # Central crop reduces white/background dominance; transparent and near-white pixels are ignored.
            w, h = im.size
            im = im.crop((w // 6, h // 6, w - w // 6, h - h // 6))
            for r, g, b, a in im.getdata():
                if a < 180 or min(r, g, b) > 235:
                    continue
                hue, sat, value = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
                if value < 0.18:
                    color = "black"
                elif sat < 0.16:
                    color = "gray"
                else:
                    color = min(
                        PALETTE,
                        key=lambda k: sum(
                            (p - q) ** 2 for p, q in zip((r, g, b), PALETTE[k])
                        ),
                    )
                counts[color] += 1
                used += 1
    if not used:
        return {
            "color": None,
            "object_name": None,
            "evidence": "Local colour analysis found no sufficiently visible product pixels. Reviewer confirmation required.",
            "confidence": 0.0,
            "method": "local-colour-analysis",
        }
    color, n = counts.most_common(1)[0]
    confidence = round(n / used, 3)
    # Mixed products/backgrounds require review rather than forced interpretation.
    return {
        "color": color if confidence >= 0.45 else None,
        "object_name": None,
        "evidence": f"Local central-crop colour estimate: {color}, {confidence:.0%} of analysed pixels. Confirm against the actual product; background and lighting can mislead this heuristic.",
        "confidence": confidence,
        "method": "local-colour-analysis",
    }

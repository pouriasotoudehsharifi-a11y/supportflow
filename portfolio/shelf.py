"""Evidence-based catalogue preparation, conflict review and bilingual copy."""

import json
import re
from . import llm, vision

COLORS = {
    "blue": "blue",
    "bleu": "blue",
    "black": "black",
    "noir": "black",
    "red": "red",
    "rouge": "red",
    "green": "green",
    "vert": "green",
    "yellow": "yellow",
    "jaune": "yellow",
    "white": "white",
    "blanc": "white",
    "gray": "gray",
    "grey": "gray",
    "gris": "gray",
    "brown": "brown",
    "brun": "brown",
    "purple": "purple",
    "violet": "purple",
    "orange": "orange",
}


def prepare(notes, images, demo_color=None, live_vision=False):
    facts = {}
    for line in notes.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            facts[key.strip().lower()] = value.strip()
    sku = facts.get("sku", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sku):
        raise ValueError(
            "Supplier notes require SKU: with 1–64 letters, numbers, hyphens or underscores"
        )
    observation = None
    if images and live_vision:
        observation = llm.generate(
            llm.Observation,
            "Inspect product images. Identify visible color using English blue/black/red/green or null. Do not infer material, dimensions or SKU. Describe evidence.",
            [{"type": "input_text", "text": "Describe visible product attributes."}]
            + [{"type": "input_image", "image_url": x} for x in images],
        ).model_dump()
    elif images:
        observation = vision.inspect(images)
    elif demo_color:
        observation = {
            "color": demo_color,
            "object_name": "backpack",
            "evidence": "User-selected synthetic fixture; not image analysis",
        }
    observed = observation.get("color") if observation else None
    supplier_color = COLORS.get(
        facts.get("color", "").lower(), facts.get("color", "").lower()
    )
    blockers = []
    if observed and supplier_color and observed.lower() != supplier_color:
        blockers.append(
            "Color conflict: supplier says "
            + supplier_color
            + "; image evidence says "
            + observed
        )
    for key in ["name", "color", "material", "dimensions"]:
        if not facts.get(key):
            blockers.append("Missing supplier field: " + key)
    if observation and not observation.get("color"):
        blockers.append("Visual colour is uncertain: confirm it during review")
    if not observation:
        blockers.append(
            "Image evidence missing: use live images or explicit demo fixture"
        )
    return {
        "sku": sku,
        "facts": facts,
        "observation": observation,
        "images": images,
        "blockers": blockers,
        "resolution": None,
        "copy": None,
        "engine": (
            "live-vision"
            if images and live_vision
            else "local-colour-analysis" if images else "synthetic-fixture"
        ),
    }


def resolve(payload, facts, reason, live=False):
    if not reason.strip():
        raise ValueError("Reviewer explanation required")
    required = ["sku", "name", "color", "material", "dimensions"]
    if any(not facts.get(k, "").strip() for k in required):
        raise ValueError("All product fields must be supplied by reviewer")
    if any(len(v) > 4000 for v in facts.values()):
        raise ValueError("Product values must be at most 4000 characters")
    if facts["sku"] != payload["sku"]:
        raise ValueError("SKU cannot change during review")
    if live:
        copy = llm.generate(
            llm.Copy,
            "Write concise English and French product titles and descriptions using ONLY supplied facts. Do not invent benefits or certifications.",
            [{"type": "input_text", "text": json.dumps(facts, ensure_ascii=False)}],
        ).model_dump()
    else:
        canonical = COLORS.get(facts["color"].casefold(), facts["color"])
        color_fr = {
            "blue": "bleu",
            "black": "noir",
            "red": "rouge",
            "green": "vert",
            "yellow": "jaune",
            "white": "blanc",
            "gray": "gris",
            "brown": "brun",
            "purple": "violet",
            "orange": "orange",
        }.get(canonical, canonical)
        copy = {
            "title_en": facts["name"] + " — " + facts["color"],
            "title_fr": facts.get("name_fr", facts["name"]) + " — " + color_fr,
            "description_en": f"{facts['name']}. Color: {facts['color']}. Material: {facts['material']}. Dimensions: {facts['dimensions']}.",
            "description_fr": f"{facts.get('name_fr',facts['name'])}. Couleur : {color_fr}. Matériau : {facts.get('material_fr') or {'nylon':'nylon','cotton':'coton','leather':'cuir','polyester':'polyester','steel':'acier'}.get(facts['material'].casefold(),facts['material'])}. Dimensions : {facts['dimensions']}.",
        }
    return {
        **payload,
        "facts": facts,
        "blockers": [],
        "resolution": reason,
        "copy": copy,
        "copy_engine": "live-model" if live else "template-demo",
    }

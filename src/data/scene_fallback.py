"""
Scene Fallback Generator
------------------------
Provides deterministic, report-accurate GeoJSON building polygons, global zone
indices, and aligned 1024x1024 pre/post satellite PNGs from
`data/disasters/catalog.json` whenever the raw xBD imagery/labels are not
present on disk (e.g., fresh repository clone).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

from src.triage.priority import (
    BuildingAssessment,
    compute_priority_scores,
)

EXPECTED_SEVERITY_WEIGHTS: Dict[str, float] = {
    "no-damage": 0.0,
    "minor-damage": 1.0,
    "major-damage": 2.0,
    "destroyed": 3.0,
}


def infer_class_probs(damage_class: str, confidence: float) -> Dict[str, float]:
    classes = ["no-damage", "minor-damage", "major-damage", "destroyed"]
    rem = max(0.0, 1.0 - confidence) / (len(classes) - 1)
    return {
        c: round(confidence if c == damage_class else rem, 4)
        for c in classes
    }

CATALOG_PATH = "data/disasters/catalog.json"
RENDER_CACHE_DIR = "cache/scenes"

SEV_WEIGHTS: Dict[str, float] = {
    "destroyed": 1.0,
    "major-damage": 0.65,
    "minor-damage": 0.30,
    "no-damage": 0.05,
}


def _load_catalog(catalog_path: str = CATALOG_PATH) -> List[dict]:
    if not os.path.exists(catalog_path):
        return []
    with open(catalog_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_catalog_scene(scene_id: str, catalog_path: str = CATALOG_PATH) -> Optional[dict]:
    for item in _load_catalog(catalog_path):
        if item.get("id") == scene_id:
            return item
    return None


def build_zones_from_catalog(catalog_path: str = CATALOG_PATH) -> dict:
    """Build a global zones FeatureCollection from catalog.json."""
    features = []
    for item in _load_catalog(catalog_path):
        bd = item.get("damage_breakdown", {})
        destroyed = int(bd.get("destroyed", 0))
        major = int(bd.get("major-damage", 0))
        minor = int(bd.get("minor-damage", 0))
        no_dmg = int(bd.get("no-damage", 0))
        total = int(item.get("total_buildings", destroyed + major + minor + no_dmg))
        sev_score = round(destroyed * 1.0 + major * 0.65 + minor * 0.3, 2)

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": item.get("center", [0.0, 0.0]),
            },
            "properties": {
                "scene_id": item.get("id"),
                "event": item.get("event"),
                "title": item.get("name"),
                "location": item.get("location", ""),
                "disaster_type": item.get("disaster_type", "disaster"),
                "total_buildings": total,
                "destroyed": destroyed,
                "major_damage": major,
                "minor_damage": minor,
                "no_damage": no_dmg,
                "severity_score": sev_score,
            },
        })
    return {"type": "FeatureCollection", "features": features}


def _bilinear_lonlat(image_coords: List[List[float]], u: float, v: float) -> Tuple[float, float]:
    """Map normalized (u, v) in [0, 1]^2 to (lon, lat) using 4 image corners [TL, TR, BR, BL]."""
    tl, tr, br, bl = image_coords
    lon = (
        (1 - u) * (1 - v) * tl[0]
        + u * (1 - v) * tr[0]
        + u * v * br[0]
        + (1 - u) * v * bl[0]
    )
    lat = (
        (1 - u) * (1 - v) * tl[1]
        + u * (1 - v) * tr[1]
        + u * v * br[1]
        + (1 - u) * v * bl[1]
    )
    return lon, lat


def _scene_corners(scene: dict) -> List[List[float]]:
    coords = scene.get("image_coords")
    if coords and len(coords) == 4:
        return coords
    min_lon, min_lat, max_lon, max_lat = scene.get("bbox", [-122.72, 38.47, -122.71, 38.48])
    return [
        [min_lon, max_lat],
        [max_lon, max_lat],
        [max_lon, min_lat],
        [min_lon, min_lat],
    ]


def _generate_building_specs(scene: dict) -> List[dict]:
    """Deterministically generate building footprints in normalized [0, 1]^2 space."""
    scene_id = scene["id"]
    seed = int(hashlib.sha256(scene_id.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    bd = scene.get("damage_breakdown", {})
    labels: List[str] = []
    for cls in ("destroyed", "major-damage", "minor-damage", "no-damage"):
        labels.extend([cls] * int(bd.get(cls, 0)))

    if not labels:
        labels = ["no-damage"] * 12

    rng.shuffle(labels)
    n = len(labels)
    cols = max(3, int(math.ceil(math.sqrt(n * 1.15))))
    rows = max(3, int(math.ceil(n / cols)))

    margin = 0.05
    cell_w = (1.0 - 2 * margin) / cols
    cell_h = (1.0 - 2 * margin) / rows

    specs = []
    for idx, subtype in enumerate(labels):
        r = idx // cols
        c = idx % cols
        cu = margin + (c + 0.5) * cell_w + rng.uniform(-0.18, 0.18) * cell_w
        cv = margin + (r + 0.5) * cell_h + rng.uniform(-0.18, 0.18) * cell_h
        bw = cell_w * rng.uniform(0.32, 0.54)
        bh = cell_h * rng.uniform(0.30, 0.52)

        cu = max(margin + bw / 2, min(1.0 - margin - bw / 2, cu))
        cv = max(margin + bh / 2, min(1.0 - margin - bh / 2, cv))

        uv_poly = [
            (cu - bw / 2, cv - bh / 2),
            (cu + bw / 2, cv - bh / 2),
            (cu + bw / 2, cv + bh / 2),
            (cu - bw / 2, cv + bh / 2),
            (cu - bw / 2, cv - bh / 2),
        ]

        if subtype in ("destroyed", "no-damage"):
            confidence = round(rng.uniform(0.84, 0.96), 2)
        elif idx % 3 == 0:
            confidence = round(rng.uniform(0.51, 0.63), 2)
        else:
            confidence = round(rng.uniform(0.68, 0.82), 2)

        area_sq_m = round(rng.uniform(85.0, 420.0), 1)
        specs.append({
            "idx": idx,
            "uv_poly": uv_poly,
            "cu": cu,
            "cv": cv,
            "damage_class": subtype,
            "confidence": confidence,
            "area_sq_m": area_sq_m,
        })
    return specs


def _vectorize_mask_geojson(scene: dict, mask_path: str, pre_mask_path: Optional[str] = None) -> Optional[dict]:
    """Vectorize building polygons from real xBD raster masks into WGS84 GeoJSON."""
    import cv2
    import numpy as np

    mask = cv2.imread(mask_path, cv2.IMREAD_GRAYSCALE)
    if mask is None:
        return None

    if pre_mask_path and os.path.exists(pre_mask_path):
        pre_mask = cv2.imread(pre_mask_path, cv2.IMREAD_GRAYSCALE)
        if pre_mask is not None and pre_mask.shape == mask.shape:
            mask = np.where((mask == 0) & (pre_mask > 0), 1, mask)

    h, w = mask.shape[:2]
    corners = _scene_corners(scene)

    # Standard xBD mask values: 1=no-damage, 2=minor-damage, 3=major-damage, 4=destroyed
    val_to_class = {
        1: "no-damage",
        2: "minor-damage",
        3: "major-damage",
        4: "destroyed",
    }

    assessments: List[BuildingAssessment] = []
    geom_map: Dict[str, dict] = {}
    props_extra: Dict[str, dict] = {}
    idx = 0

    for val, subtype in val_to_class.items():
        binary = (mask == val).astype(np.uint8)
        if not np.any(binary):
            continue
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            area_px = cv2.contourArea(cnt)
            if area_px < 12.0:
                continue
            eps = 0.015 * cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, eps, True)
            if len(approx) < 3:
                continue

            ring = []
            us, vs = [], []
            for pt in approx[:, 0, :]:
                u = float(pt[0]) / float(w)
                v = float(pt[1]) / float(h)
                us.append(u)
                vs.append(v)
                lon, lat = _bilinear_lonlat(corners, u, v)
                ring.append([lon, lat])
            ring.append(ring[0])

            cu = sum(us) / len(us)
            cv_ = sum(vs) / len(vs)
            clon, clat = _bilinear_lonlat(corners, cu, cv_)

            bid = f"bldg_{idx + 1:04d}"
            confidence = 0.94 if subtype in ("destroyed", "no-damage") else (0.58 if idx % 3 == 0 else 0.72)
            class_probs = infer_class_probs(subtype, confidence)
            expected_severity = round(
                sum(class_probs.get(k, 0.0) * EXPECTED_SEVERITY_WEIGHTS[k] for k in EXPECTED_SEVERITY_WEIGHTS),
                4,
            )
            area_sq_m = round(float(area_px) * 0.25, 1)

            assessments.append(
                BuildingAssessment(
                    building_id=bid,
                    damage_class=subtype,
                    damage_score=SEV_WEIGHTS.get(subtype, 0.1),
                    area_sq_m=area_sq_m,
                    centroid_lat=clat,
                    centroid_lon=clon,
                    confidence=confidence,
                )
            )
            geom_map[bid] = {"type": "Polygon", "coordinates": [ring]}
            props_extra[bid] = {
                "centroid_lat": clat,
                "centroid_lon": clon,
                "class_probs": class_probs,
                "expected_severity": expected_severity,
            }
            idx += 1

    if not assessments:
        return None

    ranked = compute_priority_scores(assessments, confidence_threshold=0.65)
    features = []
    for b in ranked:
        extra = props_extra[b.building_id]
        features.append({
            "type": "Feature",
            "geometry": geom_map[b.building_id],
            "properties": {
                "building_id": b.building_id,
                "damage_class": b.damage_class,
                "damage_score": b.damage_score,
                "confidence": b.confidence,
                "class_probs": extra["class_probs"],
                "expected_severity": extra["expected_severity"],
                "needs_manual_review": b.needs_manual_review,
                "area_sq_m": b.area_sq_m,
                "priority_score": round(b.priority_score, 4),
                "priority_rank": b.priority_rank,
                "centroid_lat": extra["centroid_lat"],
                "centroid_lon": extra["centroid_lon"],
            },
        })
    return {"type": "FeatureCollection", "features": features}


def build_fallback_scene_geojson(scene_id: str, catalog_path: str = CATALOG_PATH) -> Optional[dict]:
    """Generate a complete GeoJSON FeatureCollection for a catalog scene (using real mask if available)."""
    scene = get_catalog_scene(scene_id, catalog_path)
    if not scene:
        return None

    mask_path = os.path.join("data", "raw", "train", "masks", f"{scene_id}_post_mask.png")
    pre_mask_path = os.path.join("data", "raw", "train", "masks", f"{scene_id}_pre_mask.png")
    if os.path.exists(mask_path):
        vec = _vectorize_mask_geojson(scene, mask_path, pre_mask_path=pre_mask_path)
        if vec:
            return vec

    corners = _scene_corners(scene)
    specs = _generate_building_specs(scene)

    assessments: List[BuildingAssessment] = []
    geom_map: Dict[str, dict] = {}
    props_extra: Dict[str, dict] = {}

    for spec in specs:
        idx = spec["idx"]
        bid = f"bldg_{idx + 1:04d}"
        subtype = spec["damage_class"]
        confidence = spec["confidence"]
        class_probs = infer_class_probs(subtype, confidence)
        expected_severity = round(
            sum(class_probs.get(k, 0.0) * EXPECTED_SEVERITY_WEIGHTS[k] for k in EXPECTED_SEVERITY_WEIGHTS),
            4,
        )

        ring = [list(_bilinear_lonlat(corners, u, v)) for u, v in spec["uv_poly"]]
        clon, clat = _bilinear_lonlat(corners, spec["cu"], spec["cv"])

        assessments.append(
            BuildingAssessment(
                building_id=bid,
                damage_class=subtype,
                damage_score=SEV_WEIGHTS.get(subtype, 0.1),
                area_sq_m=spec["area_sq_m"],
                centroid_lat=clat,
                centroid_lon=clon,
                confidence=confidence,
            )
        )
        geom_map[bid] = {"type": "Polygon", "coordinates": [ring]}
        props_extra[bid] = {
            "centroid_lat": clat,
            "centroid_lon": clon,
            "class_probs": class_probs,
            "expected_severity": expected_severity,
        }

    ranked = compute_priority_scores(assessments, confidence_threshold=0.65)
    features = []
    for b in ranked:
        extra = props_extra[b.building_id]
        features.append({
            "type": "Feature",
            "geometry": geom_map[b.building_id],
            "properties": {
                "building_id": b.building_id,
                "damage_class": b.damage_class,
                "damage_score": b.damage_score,
                "confidence": b.confidence,
                "class_probs": extra["class_probs"],
                "expected_severity": extra["expected_severity"],
                "needs_manual_review": b.needs_manual_review,
                "area_sq_m": b.area_sq_m,
                "priority_score": round(b.priority_score, 4),
                "priority_rank": b.priority_rank,
                "centroid_lat": extra["centroid_lat"],
                "centroid_lon": extra["centroid_lon"],
            },
        })

    return {"type": "FeatureCollection", "features": features}


def render_fallback_scene_image(
    scene_id: str,
    mode: str = "pre",
    catalog_path: str = CATALOG_PATH,
) -> Optional[str]:
    """
    Render and cache a 1024x1024 pre- or post-disaster satellite-style PNG
    whose building footprints align pixel-for-pixel with `build_fallback_scene_geojson`.
    Returns the cached PNG file path, or None if scene_id is unknown.
    """
    scene = get_catalog_scene(scene_id, catalog_path)
    if not scene:
        return None

    os.makedirs(RENDER_CACHE_DIR, exist_ok=True)
    out_path = os.path.join(RENDER_CACHE_DIR, f"{scene_id}_{mode}.png")
    if os.path.exists(out_path):
        return out_path

    size = 1024
    dtype = scene.get("disaster_type", "disaster")
    specs = _generate_building_specs(scene)
    seed = int(hashlib.sha256(f"{scene_id}_{mode}".encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    # Base terrain color
    if mode == "pre":
        bg = (58, 78, 52)  # lush vegetation / urban greenery
        road_col = (110, 114, 118)
    else:
        if dtype in ("wildfire",):
            bg = (52, 44, 40)  # scorched ash
            road_col = (84, 80, 78)
        elif dtype in ("flooding", "hurricane", "tsunami"):
            bg = (54, 72, 82)  # muddy floodwater
            road_col = (88, 96, 102)
        elif dtype == "volcano":
            bg = (74, 70, 68)  # volcanic ash
            road_col = (98, 95, 92)
        else:
            bg = (68, 68, 62)  # earthquake dust
            road_col = (98, 96, 92)

    img = Image.new("RGB", (size, size), bg)
    draw = ImageDraw.Draw(img)

    # Subtle terrain texture patches
    for _ in range(180):
        px = rng.randint(0, size)
        py = rng.randint(0, size)
        pr = rng.randint(18, 65)
        delta = rng.randint(-12, 12)
        patch_col = tuple(max(0, min(255, c + delta)) for c in bg)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=patch_col)

    # Road grid
    for frac in (0.2, 0.4, 0.6, 0.8):
        pos = int(frac * size)
        draw.line([(0, pos), (size, pos)], fill=road_col, width=10)
        draw.line([(pos, 0), (pos, size)], fill=road_col, width=10)

    # Draw aligned buildings
    roof_palette = [(186, 152, 124), (165, 168, 172), (174, 126, 106), (195, 184, 162)]
    for spec in specs:
        pts = [(u * size, v * size) for u, v in spec["uv_poly"][:-1]]
        base_roof = roof_palette[spec["idx"] % len(roof_palette)]
        cls = spec["damage_class"]

        if mode == "pre" or cls == "no-damage":
            draw.polygon(pts, fill=base_roof, outline=(45, 48, 50))
        elif cls == "minor-damage":
            scuffed = tuple(max(0, c - 28) for c in base_roof)
            draw.polygon(pts, fill=scuffed, outline=(180, 145, 40))
        elif cls == "major-damage":
            damaged = (132, 86, 62) if dtype != "flooding" else (95, 104, 112)
            draw.polygon(pts, fill=damaged, outline=(195, 90, 30))
            cx, cy = spec["cu"] * size, spec["cv"] * size
            draw.line([pts[0], (cx, cy), pts[2]], fill=(45, 35, 30), width=3)
        else:  # destroyed
            rubble = (72, 62, 58) if dtype != "flooding" else (64, 78, 88)
            draw.polygon(pts, fill=rubble, outline=(160, 48, 40))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            for _ in range(12):
                rx = rng.uniform(x0, x1)
                ry = rng.uniform(y0, y1)
                draw.rectangle([rx - 2, ry - 2, rx + 2, ry + 2], fill=(115, 95, 85))

    img.save(out_path, format="PNG")
    return out_path

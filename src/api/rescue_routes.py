"""
Rescue Triage & Routing API Routes (/api/rescue/*)
--------------------------------------------------
Endpoints consumed by the DisasterOps React frontend:
  POST /base-location         — Persist rescue command base coordinates
  GET  /priority-list         — Return prioritized buildings for a scene
  POST /generate-route-async  — Start async OSMnx / fallback rescue routing job
  GET  /job/{job_id}          — Poll routing job status and retrieve results
  POST /cache/clear           — Clear cached OSMnx GraphML files
"""

from __future__ import annotations

import glob
import math
import os
import threading
import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.api.routes import get_disaster_geojson

rescue_router = APIRouter()

_BASE_LOCATIONS: Dict[str, dict] = {}
_RESCUE_JOBS: Dict[str, dict] = {}


class BaseLocationRequest(BaseModel):
    scene_id: str
    lat: float
    lon: float
    label: Optional[str] = "Rescue Command Base"


class GenerateRouteRequest(BaseModel):
    scene_id: str
    base_lat: float
    base_lon: float
    max_stops: int = 10
    num_teams: int = 1
    damage_filter: Optional[List[str]] = None
    confidence_threshold: float = 0.65
    refresh_cache: bool = False


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _run_rescue_job(job_id: str, req: GenerateRouteRequest) -> None:
    try:
        _RESCUE_JOBS[job_id]["progress_message"] = "Loading building assessments..."
        fc = get_disaster_geojson(req.scene_id)
        features = fc.get("features", [])

        allowed = set(req.damage_filter or ["destroyed", "major-damage", "minor-damage"])
        candidates = [
            f for f in features
            if f.get("properties", {}).get("damage_class") in allowed
        ]
        candidates.sort(
            key=lambda f: float(f.get("properties", {}).get("priority_score", 0.0)),
            reverse=True,
        )
        targets = candidates[: max(1, req.max_stops)]

        coords: List[tuple] = []
        for f in targets:
            p = f.get("properties", {})
            clat = p.get("centroid_lat")
            clon = p.get("centroid_lon")
            if clat is None or clon is None:
                ring = f.get("geometry", {}).get("coordinates", [[]])[0]
                if ring:
                    clon = sum(pt[0] for pt in ring) / len(ring)
                    clat = sum(pt[1] for pt in ring) / len(ring)
            if clat is not None and clon is not None:
                coords.append((float(clat), float(clon), f))

        _RESCUE_JOBS[job_id]["progress_message"] = "Computing emergency rescue routes..."
        route_features: List[dict] = []
        total_dist_km = 0.0
        total_time_min = 0.0

        # Try OSMnx road network (with fast fallback if offline/slow)
        osm_routes = None
        if coords:
            try:
                from src.triage.routing import RoadNetwork

                cache_dir = "data/osm_cache"
                if req.refresh_cache and os.path.isdir(cache_dir):
                    for gf in glob.glob(os.path.join(cache_dir, "*.graphml")):
                        try:
                            os.remove(gf)
                        except OSError:
                            pass

                net = RoadNetwork.from_point(
                    center_lat=req.base_lat,
                    center_lon=req.base_lon,
                    dist_m=1500,
                    cache_dir=cache_dir,
                )
                raw_routes = net.compute_routes_to_buildings(
                    req.base_lat,
                    req.base_lon,
                    [(c[0], c[1]) for c in coords],
                )
                if raw_routes and any(r is not None for r in raw_routes):
                    osm_routes = raw_routes
            except Exception:
                osm_routes = None

        num_teams = max(1, req.num_teams)
        for idx, (clat, clon, feat) in enumerate(coords):
            team_id = (idx % num_teams) + 1
            visit_order = idx + 1
            props = feat["properties"]

            osm_r = osm_routes[idx] if (osm_routes and idx < len(osm_routes)) else None
            if osm_r and osm_r.get("geometry"):
                rprops = osm_r.get("properties", {})
                dist_km = float(rprops.get("distance_km", _haversine_km(req.base_lat, req.base_lon, clat, clon)))
                travel_min = float(rprops.get("travel_time_minutes", round(dist_km / 25.0 * 60.0, 1)))
                geom = osm_r["geometry"]
            else:
                dist_km = round(_haversine_km(req.base_lat, req.base_lon, clat, clon), 3)
                travel_min = round(max(0.4, dist_km / 25.0 * 60.0), 1)
                geom = {
                    "type": "LineString",
                    "coordinates": [[req.base_lon, req.base_lat], [clon, clat]],
                }

            props["visit_order"] = visit_order
            props["team_id"] = team_id
            props["travel_time_minutes"] = travel_min
            props["reachable"] = True

            total_dist_km += dist_km
            total_time_min += travel_min

            route_features.append({
                "type": "Feature",
                "geometry": geom,
                "properties": {
                    "building_id": props.get("building_id"),
                    "visit_order": visit_order,
                    "team_id": team_id,
                    "distance_km": round(dist_km, 2),
                    "travel_time_minutes": travel_min,
                },
            })

        _RESCUE_JOBS[job_id] = {
            "job_id": job_id,
            "status": "completed",
            "progress_message": "Rescue routes ready",
            "result": {
                "status": "ok",
                "summary": {
                    "rescue_stops_count": len(route_features),
                    "total_route_distance_km": round(total_dist_km, 2),
                    "total_route_travel_time_minutes": round(total_time_min, 1),
                    "num_teams": num_teams,
                },
                "buildings_geojson": fc,
                "route_geojson": {
                    "type": "FeatureCollection",
                    "features": route_features,
                },
            },
        }
    except Exception as exc:
        _RESCUE_JOBS[job_id] = {
            "job_id": job_id,
            "status": "failed",
            "progress_message": str(exc),
            "result": None,
        }


@rescue_router.post("/base-location")
def set_base_location(req: BaseLocationRequest):
    _BASE_LOCATIONS[req.scene_id] = req.model_dump()
    return {"status": "ok", **req.model_dump()}


@rescue_router.get("/priority-list")
def get_priority_list(scene_id: Optional[str] = Query(None)):
    if not scene_id:
        raise HTTPException(status_code=400, detail="scene_id query parameter is required")
    fc = get_disaster_geojson(scene_id)
    rows = [f.get("properties", {}) for f in fc.get("features", [])]
    rows.sort(key=lambda r: float(r.get("priority_score", 0.0)), reverse=True)
    return {"scene_id": scene_id, "total_buildings": len(rows), "buildings": rows}


@rescue_router.post("/generate-route-async")
def generate_route_async(req: GenerateRouteRequest):
    job_id = str(uuid.uuid4())
    _RESCUE_JOBS[job_id] = {
        "job_id": job_id,
        "status": "pending",
        "progress_message": "Downloading road network...",
        "result": None,
    }
    thread = threading.Thread(target=_run_rescue_job, args=(job_id, req), daemon=True)
    thread.start()
    return {
        "job_id": job_id,
        "status": "pending",
        "progress_message": "Downloading road network...",
    }


@rescue_router.get("/job/{job_id}")
def get_rescue_job(job_id: str):
    job = _RESCUE_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Rescue job {job_id} not found")
    return job


@rescue_router.post("/cache/clear")
def clear_osm_cache():
    removed = 0
    for cache_dir in ("data/osm_cache", "data/graphs"):
        if os.path.isdir(cache_dir):
            for path in glob.glob(os.path.join(cache_dir, "*.graphml")):
                try:
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
    return {"status": "ok", "files_removed": removed}

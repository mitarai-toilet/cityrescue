"""Rebuild only the spatial parameter maps for C. Run with --write to refresh."""
import argparse
import csv
import json
from pathlib import Path

from scripts.sipailou_proximity import nearest_roads

DATA = Path(__file__).resolve().parents[1] / "data/campuses/seu_sipailou"
# D exercise eligibility, codex/d-dispatch-provider at 8daa197.
VEHICLE_TYPES = {"primary", "primary_link", "secondary", "tertiary", "unclassified",
                 "residential", "living_street", "service"}


def spatial_parameters(data, spatial):
    with (data / "side_tables/roads_osm_topology_attributes.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    ids = {r["road_id"] for r in spatial["roads"]}
    if len(rows) != len(ids) or {r["road_id"] for r in rows} != ids:
        raise ValueError("Road side table must match spatial IDs exactly once")
    blocked = {r["road_id"] for r in rows if r["access"].strip() or r["highway"].strip() not in VEHICLE_TYPES}
    matches = nearest_roads(spatial, ids - blocked)
    links = {bid: rid for bid, (rid, distance) in sorted(matches.items()) if distance > 0}
    return dict.fromkeys(sorted(blocked), 0), links


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    from backend.campus import load_campus, read_json

    spatial = load_campus(DATA)
    restrictions, links = spatial_parameters(DATA, spatial)
    for hazard in ("flood", "earthquake"):
        path = DATA / f"{hazard}_scenario.json"
        scenario = read_json(path)
        original = scenario["params"].copy()
        scenario["params"]["manual_closed_from_min"] = restrictions
        if hazard == "flood":
            scenario["params"]["building_road"] = links
        if original != scenario["params"]:
            if not args.write:
                raise SystemExit(f"{path.name} differs from the spatial mapping. Review before using --write.")
            path.write_text(json.dumps(scenario, indent=2) + "\n", encoding="utf8")
        print(path.name, len(restrictions), "restricted roads,", len(links) if hazard == "flood" else 0, "flood links")


if __name__ == "__main__":
    main()

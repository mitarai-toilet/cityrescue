"""Load the road access side table and documented exercise exceptions."""

import csv
from dataclasses import dataclass, field
from pathlib import Path

from backend.campus import CampusDataError, read_json

TABLE = Path('side_tables/roads_osm_topology_attributes.csv')
OVERRIDES = 'road_access_overrides.json'
OFFICIAL_CAMPUS = 'SEU-SPL-01'


@dataclass
class RoadAccess:
    restricted: dict = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)


def load_access(directory, spatial):
    side_table = directory / TABLE
    override_file = directory / OVERRIDES
    if spatial['campus']['campus_id'] != OFFICIAL_CAMPUS and not side_table.exists() and not override_file.exists():
        return RoadAccess()
    ids = {road['road_id'] for road in spatial['roads']}
    entries = {}
    counts = {}
    fields = {'road_id', 'access', 'access_review_status', 'access_review_note'}
    try:
        with side_table.open(encoding='utf-8-sig', newline='') as stream:
            rows = csv.DictReader(stream, strict=True)
            headers = rows.fieldnames or []
            if not fields <= set(headers) or len(headers) != len(set(headers)):
                raise ValueError('invalid access table headers')
            for row in rows:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f'incomplete access row at CSV line {rows.line_num}')
                road_id = row['road_id'].strip()
                if road_id not in ids or road_id in entries:
                    raise ValueError(f'unknown or duplicate access road ID: {road_id!r}')
                access = row['access'].strip().casefold()
                entries[road_id] = {key: row[key].strip() for key in ('access_review_status', 'access_review_note')}
                entries[road_id]['access'] = access
                counts[access] = counts.get(access, 0) + 1
        missing = sorted(ids - entries.keys())
        if missing:
            raise ValueError(f'missing access records: {len(missing)} roads, first {missing[0]}')
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        message = str(exc) if isinstance(exc, (csv.Error, ValueError)) else type(exc).__name__
        raise CampusDataError('invalid_road_access_table', f'Cannot load {TABLE.as_posix()}: {message}') from exc
    restricted = {rid: item for rid, item in entries.items() if item['access'] not in ('', 'yes')}
    approved = {}
    if override_file.exists():
        config = read_json(override_file)
        if not isinstance(config, dict):
            raise CampusDataError('invalid_road_access_override', 'Expected an object keyed by road_id')
        for rid, decision in config.items():
            if (rid not in restricted or not isinstance(decision, dict) or set(decision) != {'reason', 'source'}
                    or any(not isinstance(value, str) or not value.strip() for value in decision.values())):
                raise CampusDataError('invalid_road_access_override', f'Invalid access exception for road: {rid!r}')
            approved[rid] = {**restricted.pop(rid), **decision}
    return RoadAccess(restricted, approved, counts)

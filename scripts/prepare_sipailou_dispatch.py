"""Assemble a separate D exercise directory from A's frozen Sipailou package."""

import argparse
import csv
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from backend.campus import CampusDataError, load_campus
from scripts.check_dispatch_package import FORMAL_FILES


EXERCISE_INPUTS = Path(__file__).resolve().parents[1] / 'data' / 'fixtures' / 'seu_sipailou_dispatch'
ROAD_SIDE_TABLE = Path('side_tables/roads_osm_topology_attributes.csv')
CAMPUS_ID = 'SEU-SPL-01'
HAZARD_ROAD = 'SEU-SPL-R00141-T001'
MANUAL_ROAD = 'SEU-SPL-R00141-T005'
VEHICLE_ROAD_TYPES = frozenset({
    'primary', 'primary_link', 'secondary', 'tertiary', 'unclassified',
    'residential', 'living_street', 'service',
})


def exercise_exclusions(side_table, road_ids):
    """Use A's unverified access tags and a conservative vehicle exercise road set."""
    with side_table.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if not {'road_id', 'highway', 'access'}.issubset(reader.fieldnames or []):
            raise ValueError('Missing road_id, highway or access column in the A road side table')
        rows = list(reader)
    by_id = {row['road_id']: row for row in rows}
    if len(by_id) != len(rows) or by_id.keys() != road_ids:
        raise ValueError('The A road side table must match each frozen road ID exactly once')
    if any(None in (row['highway'], row['access']) for row in rows):
        raise ValueError('Incomplete highway or access values in the A road side table')

    restricted = {rid for rid, row in by_id.items() if row['access'].strip()}
    other_types = {rid for rid, row in by_id.items()
                   if row['highway'].strip() not in VEHICLE_ROAD_TYPES}
    return restricted, other_types


def write_scenario(directory, hazard, params):
    scenario = {
        'scenario_id': f'D-EXERCISE-SPL-{hazard}', 'campus_id': CAMPUS_ID,
        'hazard_type': hazard, 'seed': 42, 'duration_min': 60, 'step_min': 10,
        'params': params,
    }
    (directory / f'{hazard}_scenario.json').write_text(
        json.dumps(scenario, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )


def prepare(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if destination == source or source in destination.parents or destination.exists():
        raise ValueError('Choose a new output directory outside A’s package')
    spatial = load_campus(source)
    if spatial['campus']['campus_id'] != CAMPUS_ID:
        raise ValueError(f'Expected the A campus package {CAMPUS_ID}')

    exercise_files = ('vehicles.json', 'events.json')
    node_ids = {node['node_id'] for node in spatial['nodes']}
    for name in exercise_files:
        rows = json.loads((EXERCISE_INPUTS / name).read_text(encoding='utf-8'))
        missing = {row['node_id'] for row in rows} - node_ids
        if missing:
            raise ValueError(f'{name} refers to missing A node IDs: {", ".join(sorted(missing))}')

    road_ids = {road['road_id'] for road in spatial['roads']}
    restricted, other_types = exercise_exclusions(source / ROAD_SIDE_TABLE, road_ids)
    allowed = road_ids - restricted - other_types
    if not {HAZARD_ROAD, MANUAL_ROAD} <= allowed:
        raise ValueError('The exercise closure roads must exist and be eligible before the exercise')
    # Fixed exercise restrictions are part of C's base frames. Removing a
    # runtime manual closure cannot undo an exercise restriction.
    closures = dict.fromkeys(sorted(restricted | other_types), 0)

    with TemporaryDirectory(prefix='sipailou-dispatch-', dir=destination.parent) as staging:
        directory = Path(staging) / 'package'
        directory.mkdir()
        for name in FORMAL_FILES:
            copyfile(source / name, directory / name)
        (directory / ROAD_SIDE_TABLE.parent).mkdir()
        copyfile(source / ROAD_SIDE_TABLE, directory / ROAD_SIDE_TABLE)
        for name in exercise_files:
            copyfile(EXERCISE_INPUTS / name, directory / name)
        write_scenario(directory, 'flood', {
            'rainfall_mm_h': 80, 'closure_depth_m': 0.3,
            'catchment_factor': {HAZARD_ROAD: 5}, 'manual_closed_from_min': closures,
        })
        write_scenario(directory, 'earthquake', {
            'road_status': {HAZARD_ROAD: 'closed'}, 'manual_closed_from_min': closures,
        })
        directory.rename(destination)

    return {
        'campus_id': CAMPUS_ID, 'exercise_directory': str(destination),
        'roads_with_access_tags': len(restricted),
        'roads_outside_vehicle_types': len(other_types),
        'excluded_roads': len(closures), 'eligible_roads_before_hazard': len(allowed),
        'hazard_road': HAZARD_ROAD, 'manual_test_road': MANUAL_ROAD,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help="A's original data/campuses/seu_sipailou directory")
    parser.add_argument('destination', type=Path, help='New exercise directory in an existing parent')
    args = parser.parse_args()
    try:
        report = prepare(args.source, args.destination)
    except (CampusDataError, OSError, ValueError) as exc:
        parser.exit(2, f'{exc}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

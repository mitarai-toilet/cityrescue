"""Check whether a campus data directory is ready for D's integration tests."""

import argparse
import json
from pathlib import Path

import networkx as nx

from backend.campus import CampusDataError, load_campus

FORMAL_FILES = ('campus.json', 'nodes.geojson', 'roads.geojson', 'buildings.geojson')


def check_package(directory, origin=None, destination=None):
    missing = [name for name in FORMAL_FILES if not (directory / name).is_file()]
    if missing:
        return {'backend_load': 'blocked', 'code': 'data_file_missing', 'missing_files': missing}, 2

    try:
        spatial = load_campus(directory)
    except CampusDataError as error:
        return {'backend_load': 'blocked', 'code': error.code, 'message': str(error)}, 2

    graph = nx.DiGraph()
    graph.add_nodes_from(node['node_id'] for node in spatial['nodes'])
    for road in spatial['roads']:
        start, end = road['from_node'], road['to_node']
        graph.add_edge(start, end)
        if not road['one_way']:
            graph.add_edge(end, start)

    report = {
        'backend_load': 'passed',
        'campus_id': spatial['campus']['campus_id'],
        'verified': spatial['campus']['verified'],
        'node_count': len(spatial['nodes']),
        'road_count': len(spatial['roads']),
        'building_count': len(spatial['buildings']),
        'isolated_node_count': nx.number_of_isolates(graph),
        'weak_component_count': nx.number_weakly_connected_components(graph),
    }
    if origin is None:
        return report, 0
    if origin == destination or origin not in graph or destination not in graph:
        report['directed_topology'] = 'invalid_endpoints'
        return report, 2

    path_exists = nx.has_path(graph, origin, destination)
    report['directed_topology'] = {
        'from_node': origin, 'to_node': destination, 'path_exists': path_exists,
        'scope': 'Road topology and direction only, before access and hazard state checks',
    }
    return report, 0 if path_exists else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data_directory', type=Path)
    parser.add_argument('--from-node')
    parser.add_argument('--to-node')
    args = parser.parse_args()
    if (args.from_node is None) != (args.to_node is None):
        parser.error('--from-node and --to-node must be provided together')
    report, exit_code = check_package(args.data_directory, args.from_node, args.to_node)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())

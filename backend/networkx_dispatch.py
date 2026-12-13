"""Deterministic, risk-aware rescue dispatch using the frozen v0.1 entities."""

from math import isfinite

import networkx as nx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from backend.campus import entity_schema
from backend.providers import ProviderError


class DispatchWithReasons(dict):
    """Keep diagnostics outside the frozen DispatchResult keys."""

    def __init__(self, result, unassigned_reasons):
        super().__init__(result)
        self.unassigned_reasons = unassigned_reasons


class NetworkXDispatchProvider:
    name = 'networkx_dispatch_v1'
    supports_current_road_replan = True

    def __init__(self, required_capabilities=None):
        # Event v0.1 has no capability requirement field. E may supply an explicit
        # event-to-capability policy without changing the frozen public entities.
        self.required_capabilities = {
            event_id: frozenset(labels)
            for event_id, labels in (required_capabilities or {}).items()
        }

    @staticmethod
    def build_graph(snapshot, spatial, vehicles, events):
        validators = {
            name: Draft202012Validator(entity_schema(name))
            for name in ('node', 'road', 'road_state', 'vehicle', 'event')
        }
        collections = (
            ('node', spatial['nodes']), ('road', spatial['roads']),
            ('road_state', snapshot['roads']), ('vehicle', vehicles), ('event', events),
        )
        for entity, items in collections:
            ids = set()
            for item in items:
                try:
                    validators[entity].validate(item)
                except ValidationError as exc:
                    raise ProviderError('invalid_dispatch_entity', 400) from exc
                key = 'road_id' if entity == 'road_state' else entity + '_id'
                if item[key] in ids:
                    raise ProviderError('duplicate_dispatch_id', 400)
                ids.add(item[key])

        nodes = {node['node_id'] for node in spatial['nodes']}
        states = {state['road_id']: state for state in snapshot['roads']}
        if set(states) != {road['road_id'] for road in spatial['roads']}:
            raise ProviderError('incomplete_road_snapshot', 400)
        for state in states.values():
            if (state['time_min'] != snapshot['time_min']
                    or state.get('state_version', snapshot['state_version']) != snapshot['state_version']):
                raise ProviderError('inconsistent_road_snapshot', 400)
        if any(item['node_id'] not in nodes for item in [*vehicles, *events]):
            raise ProviderError('invalid_dispatch_node', 400)

        graph = nx.MultiDiGraph()
        graph.add_nodes_from(sorted(nodes))
        for road in sorted(spatial['roads'], key=lambda item: item['road_id']):
            start, end = road['from_node'], road['to_node']
            if start not in nodes or end not in nodes:
                raise ProviderError('invalid_road_endpoint', 400)
            state = states[road['road_id']]
            if state['status'] == 'closed':
                continue
            travel = road['length_m'] / road['speed_kmh'] * 0.06
            cost = travel + state['risk_penalty_min']
            if not isfinite(cost) or travel <= 0:
                raise ProviderError('invalid_road_cost', 400)
            graph.add_edge(start, end, key=road['road_id'], travel=travel, cost=cost)
            if not road['one_way']:
                graph.add_edge(end, start, key=road['road_id'], travel=travel, cost=cost)
        return graph

    @staticmethod
    def _route(graph, origin, destination):
        try:
            cost, node_path = nx.single_source_dijkstra(graph, origin, destination, weight='cost')
        except nx.NetworkXNoPath:
            return None
        road_ids, eta = [], 0.0
        for start, end in zip(node_path, node_path[1:]):
            road_id, edge = min(graph[start][end].items(), key=lambda pair: (pair[1]['cost'], pair[0]))
            road_ids.append(road_id)
            eta += edge['travel']
        if not isfinite(cost) or not isfinite(eta):
            raise ProviderError('invalid_route_cost', 400)
        return cost, road_ids, eta

    @staticmethod
    def _result(snapshot, assignments, unassigned):
        assigned_count = sum(item['outcome'] == 'assigned' for item in assignments)
        outcome = 'complete'
        if unassigned or assigned_count < len(assignments):
            outcome = 'partial' if assigned_count else 'unreachable'
        return {
            'run_id': snapshot['run_id'], 'state_version': snapshot['state_version'],
            'assignments': assignments, 'unassigned_events': unassigned, 'outcome': outcome,
        }

    def dispatch(self, snapshot, spatial, vehicles, events):
        graph = self.build_graph(snapshot, spatial, vehicles, events)
        available = {
            vehicle['vehicle_id']: vehicle for vehicle in vehicles
            if vehicle['available_at_min'] <= snapshot['time_min']
        }
        had_available_vehicles = bool(available)
        assignments, reasons = [], {}
        for event in sorted(events, key=lambda item: (item['priority'], item['event_id'])):
            event_id = event['event_id']
            if event['status'] != 'pending':
                reasons[event_id] = 'event_not_pending'
                continue
            if not available:
                reasons[event_id] = ('vehicles_unavailable' if vehicles and not had_available_vehicles
                                     else 'insufficient_vehicles')
                continue
            required = self.required_capabilities.get(event_id, frozenset())
            candidates = []
            capability_matched = False
            for vehicle_id, vehicle in sorted(available.items()):
                if not required.issubset(vehicle['capability']):
                    continue
                capability_matched = True
                route = self._route(graph, vehicle['node_id'], event['node_id'])
                if route is not None:
                    cost, road_ids, eta = route
                    candidates.append((cost, vehicle_id, road_ids, eta))
            if not candidates:
                reasons[event_id] = 'route_unreachable' if capability_matched else 'capability_mismatch'
                continue
            _, vehicle_id, road_ids, eta = min(candidates)
            assignments.append({
                'event_id': event_id, 'vehicle_id': vehicle_id, 'road_ids': road_ids,
                'eta_min': eta, 'outcome': 'assigned',
            })
            del available[vehicle_id]

        return DispatchWithReasons(self._result(snapshot, assignments, list(reasons)), reasons)

    def replan_active(self, snapshot, spatial, vehicles, events, previous_result, *,
                      current_road_by_vehicle=None):
        """Replan from confirmed nodes; pause vehicles still on a road segment."""
        try:
            Draft202012Validator(entity_schema('dispatch_result')).validate(previous_result)
        except ValidationError as exc:
            raise ProviderError('invalid_previous_dispatch', 400) from exc
        if (previous_result['run_id'] != snapshot['run_id']
                or previous_result['state_version'] >= snapshot['state_version']):
            raise ProviderError('invalid_replan_version', 400)

        graph = self.build_graph(snapshot, spatial, vehicles, events)
        vehicle_nodes = {vehicle['vehicle_id']: vehicle['node_id'] for vehicle in vehicles}
        previous = {item['event_id']: item['vehicle_id'] for item in previous_result['assignments']}
        if (len(previous) != len(previous_result['assignments'])
                or len(set(previous.values())) != len(previous)):
            raise ProviderError('invalid_previous_dispatch', 400)

        if current_road_by_vehicle is None:
            current_road_by_vehicle = {}
        if not isinstance(current_road_by_vehicle, dict):
            raise ProviderError('invalid_replan_current_road', 400)
        road_states = {state['road_id']: state['status'] for state in snapshot['roads']}
        moving_vehicles = {previous.get(event['event_id']) for event in events
                           if event['status'] == 'in_progress'} & vehicle_nodes.keys()
        if not current_road_by_vehicle.keys() <= moving_vehicles or any(
                not isinstance(road_id, str) or road_id not in road_states
                for road_id in current_road_by_vehicle.values()):
            raise ProviderError('invalid_replan_current_road', 400)

        assignments, unassigned = [], []
        for event in sorted(events, key=lambda item: (item['priority'], item['event_id'])):
            event_id = event['event_id']
            if event['status'] not in ('assigned', 'in_progress'):
                unassigned.append(event_id)
                continue
            vehicle_id = previous.get(event_id)
            if vehicle_id not in vehicle_nodes:
                raise ProviderError('missing_replan_vehicle', 400)
            current_road_id = current_road_by_vehicle.get(vehicle_id)
            if current_road_id is None:
                route = self._route(graph, vehicle_nodes[vehicle_id], event['node_id'])
                reason = '当前确认节点至事件节点无可通行路线'
            else:
                route = None
                if road_states[current_road_id] == 'closed':
                    reason = f'车辆仍在已封闭路段 {current_road_id} 上，暂停行驶，等待人工确认安全节点'
                else:
                    reason = f'车辆仍在路段 {current_road_id} 上，等待确认安全节点后重规划'
            assignment = {'event_id': event_id, 'vehicle_id': vehicle_id}
            if route is None:
                assignment.update(road_ids=[], eta_min=None, outcome='unreachable', reason=reason)
            else:
                _, road_ids, eta = route
                assignment.update(road_ids=road_ids, eta_min=eta, outcome='assigned')
            assignments.append(assignment)

        return self._result(snapshot, assignments, unassigned)

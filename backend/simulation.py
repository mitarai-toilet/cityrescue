"""Fixed synthetic replay, not a disaster calculation engine."""

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from backend.campus import CampusDataError, entity_schema, load_campus, read_json
from backend.providers import invoke
from backend.road_access import RoadAccess


@dataclass
class Replay:
    scenario: dict
    time_min: int
    roads: list[dict]
    buildings: list[dict]
    provenance: list[str]
    mode: str = 'fixture_replay'
    data_origin: str = 'synthetic'
    earlier_frames: tuple['Replay', ...] = ()


class SimulationProvider(Protocol):
    """Providers return canonical entities; run IDs and versions belong to the service."""

    def scenarios(self) -> list[dict]: ...

    def replay(self, scenario: dict) -> Replay: ...


def validate(entity: str, records: list[dict]):
    validator = Draft202012Validator(entity_schema(entity))
    for record in records:
        try:
            validator.validate(record)
        except ValidationError as exc:
            raise CampusDataError("invalid_simulation_data", f"Invalid {entity} provider record") from exc


class FixtureSimulationProvider:
    def __init__(self, directory: Path):
        self.directory = directory

    def scenarios(self):
        records = [read_json(self.directory / f"{hazard}_scenario.json") for hazard in ("flood", "earthquake")]
        validate("scenario", records)
        campus = load_campus(self.directory)["campus"]
        if len({s["scenario_id"] for s in records}) != len(records):
            raise CampusDataError("duplicate_id", "Duplicate scenario ID")
        for scenario in records:
            if scenario["campus_id"] != campus["campus_id"]:
                raise CampusDataError("invalid_reference", "Scenario references missing Campus")
        return deepcopy(records)

    def replay(self, scenario):
        spatial = load_campus(self.directory)
        states = read_json(self.directory / "road_states.json")
        if not isinstance(states, list):
            raise CampusDataError("invalid_simulation_data", "Road states must be an array")
        validate("road_state", states)
        ids = {r["road_id"] for r in spatial["roads"]}
        keys = [(s["time_min"], s["road_id"]) for s in states]
        if len(keys) != len(set(keys)) or any(s["road_id"] not in ids for s in states):
            raise CampusDataError("invalid_simulation_data", "Duplicate or unknown road state")
        if any(s["time_min"] > scenario["duration_min"] or s["time_min"] % scenario["step_min"] for s in states):
            raise CampusDataError("invalid_simulation_data", "Invalid fixture time slice")
        if scenario["hazard_type"] == "flood":
            roads = [deepcopy(s) for s in states if s["time_min"] == 20]
            buildings = []
            provenance = ["road_states.json at time_min=20; no flood building fixture"]
        else:
            params = scenario["params"]
            closed = params.get("affected_road_ids")
            if not isinstance(closed, list) or any(not isinstance(r, str) for r in closed) or not set(closed) <= ids:
                raise CampusDataError("invalid_simulation_data", "Invalid fixed earthquake road IDs")
            # Only apply explicit fixed closures; never reuse flood depth or risk values.
            roads = []
            for baseline in states:
                if baseline["time_min"] == 0:
                    rid = baseline["road_id"]
                    roads.append({"road_id": rid, "time_min": 20,
                                  "status": "closed" if rid in closed else "open", "depth_m": None,
                                  "risk_penalty_min": 0, "source": "hazard",
                                  "reason": "Synthetic fixed earthquake closure" if rid in closed else "Synthetic fixed baseline"})
            buildings = read_json(self.directory / "building_states.json")
            if not isinstance(buildings, list):
                raise CampusDataError("invalid_simulation_data", "Building states must be an array")
            provenance = ["road_states.json baseline IDs; earthquake_scenario.json explicit closures", "building_states.json"]
        if {s["road_id"] for s in roads} != ids or len(roads) != len(ids):
            raise CampusDataError("invalid_simulation_data", "Incomplete fixed road snapshot")
        building_ids = {b["building_id"] for b in spatial["buildings"]}
        validate("building_state", buildings)
        if (len({s["building_id"] for s in buildings}) != len(buildings)
                or any(s["building_id"] not in building_ids or s["time_min"] != 20 for s in buildings)):
            raise CampusDataError("invalid_simulation_data", "Invalid fixed building snapshot")
        return Replay(deepcopy(scenario), 20, roads, deepcopy(buildings), provenance)


class RunStore:
    """App-local memory. Atomic publication and defensive copies isolate all readers."""

    def __init__(self, provider: SimulationProvider, spatial_loader=load_campus, access_loader=None):
        self.provider = provider
        self.spatial_loader = spatial_loader
        self.access_loader = access_loader
        self._access = {}
        self._runs = {}
        self._frames = {}
        self._manual_closed = {}
        self._changes = {}
        self._dispatches = {}
        self._evidence = {}
        self._lock = Lock()

    def scenarios(self):
        scenarios = deepcopy(invoke(self.provider.scenarios))
        if not isinstance(scenarios, list):
            raise CampusDataError('invalid_simulation_data', 'Provider scenarios must be an array')
        validate('scenario', scenarios)
        campus_id = self.spatial_loader()['campus']['campus_id']
        if (len({s['scenario_id'] for s in scenarios}) != len(scenarios)
                or any(s['campus_id'] != campus_id for s in scenarios)):
            raise CampusDataError('invalid_simulation_data', 'Invalid scenario IDs or Campus reference')
        return scenarios

    def scenario(self, scenario_id):
        for scenario in self.scenarios():
            if scenario["scenario_id"] == scenario_id:
                return scenario
        raise HTTPException(404, detail={"code": "scenario_not_found"})

    def create(self, scenario_id, params=None):
        scenario = self.scenario(scenario_id)
        if params is not None and params != scenario["params"]:
            raise HTTPException(422, detail={"code": "unsupported_replay_parameters", "message": "Only exact fixture params are supported"})
        spatial = self.spatial_loader()
        access = self.access_loader(spatial) if self.access_loader else RoadAccess()
        replay, frames = self.prepare_frames(scenario, spatial)
        with self._lock:
            run_id = "run-" + uuid4().hex
            while run_id in self._runs:
                run_id = "run-" + uuid4().hex
            snapshot = {"run_id": run_id, "scenario_id": scenario_id, "state_version": 0,
                        "scenario": scenario}
            snapshot = self.effective_snapshot(snapshot, replay, set(), 0, access.restricted)
            self._runs[run_id] = snapshot
            self._access[run_id] = access
            self._frames[run_id] = frames
            self._manual_closed[run_id] = set()
            self._changes[run_id] = []
            self._dispatches[run_id] = []
            self._evidence[run_id] = {}
            return deepcopy(snapshot)

    def prepare_frames(self, scenario, spatial):
        replay = deepcopy(invoke(self.provider.replay, deepcopy(scenario)))
        if not isinstance(replay, Replay) or not isinstance(replay.earlier_frames, tuple):
            raise CampusDataError('invalid_simulation_data', 'Provider must return Replay')
        frames = {}
        for frame in (*replay.earlier_frames, replay):
            self._validate_frame(scenario, spatial, frame)
            if frame.time_min in frames or (frame.mode, frame.data_origin) != (replay.mode, replay.data_origin):
                raise CampusDataError('invalid_simulation_data', 'Duplicate time or inconsistent frame source')
            frames[frame.time_min] = frame
        return replay, frames

    @staticmethod
    def _validate_frame(scenario, spatial, replay):
        if not isinstance(replay, Replay):
            raise CampusDataError('invalid_simulation_data', 'Provider frame must be Replay')
        validate("scenario", [replay.scenario])
        if not isinstance(replay.roads, list) or not isinstance(replay.buildings, list):
            raise CampusDataError('invalid_simulation_data', 'Provider states must be arrays')
        validate("road_state", replay.roads)
        validate("building_state", replay.buildings)
        if replay.scenario != scenario or not isinstance(replay.time_min, int) or replay.time_min < 0:
            raise CampusDataError("invalid_simulation_data", "Provider returned a different scenario or invalid time")
        for kind, records in (("road", replay.roads), ("building", replay.buildings)):
            if (len({record[f"{kind}_id"] for record in records}) != len(records)
                    or any(record["time_min"] != replay.time_min for record in records)):
                raise CampusDataError("invalid_simulation_data", "Provider snapshot is inconsistent")
        if ({r['road_id'] for r in replay.roads} != {r['road_id'] for r in spatial['roads']}
                or not {b['building_id'] for b in replay.buildings} <= {b['building_id'] for b in spatial['buildings']}):
            raise CampusDataError('invalid_simulation_data', 'Provider state references invalid spatial assets')
        if (type(replay.time_min) is not int or replay.time_min > scenario['duration_min']
                or replay.time_min % scenario['step_min']
                or replay.mode not in ('fixture_replay', 'simulation')
                or replay.data_origin not in ('synthetic', 'estimated', 'real')
                or not isinstance(replay.provenance, list)
                or any(not isinstance(p, str) or not p for p in replay.provenance)):
            raise CampusDataError('invalid_simulation_data', 'Invalid provider context')
    @staticmethod
    def effective_snapshot(current, frame, manual, version, restricted):
        roads = []
        for base in frame.roads:
            state = {**base, 'state_version': version}
            if state['status'] != 'closed':
                if state['road_id'] in restricted:
                    state.update(status='closed', source='baseline',
                                 reason='Excluded by conservative exercise access policy')
                elif state['road_id'] in manual:
                    state.update(status='closed', source='manual', reason='Manual closure')
            roads.append(state)
        validate('road_state', roads)
        return {**current, 'time_min': frame.time_min, 'state_version': version,
                'mode': frame.mode, 'data_origin': frame.data_origin, 'provenance': frame.provenance,
                'roads': roads, 'buildings': frame.buildings}

    def get(self, run_id):
        with self._lock:
            return deepcopy(self._run(run_id))

    def _run(self, run_id):
        if run_id not in self._runs:
            raise HTTPException(404, detail={"code": "run_not_found"})
        return self._runs[run_id]

    def _checked(self, run_id, version):
        current = self._run(run_id)
        if version != current["state_version"]:
            raise HTTPException(409, detail={"code": "state_version_conflict",
                                            "current_state_version": current["state_version"]})
        return current

    def checked_snapshot(self, run_id, version):
        with self._lock:
            return deepcopy(self._checked(run_id, version))

    def timeline(self, run_id):
        with self._lock:
            current = self._run(run_id)
            return {'run_id': run_id, 'time_min': current['time_min'],
                    'state_version': current['state_version'], 'times_min': sorted(self._frames[run_id])}

    def _frame(self, run_id, time_min):
        frame = self._frames[run_id].get(time_min)
        if frame is None:
            raise HTTPException(404, detail={'code': 'time_slice_not_found'})
        return frame

    def preview_time(self, run_id, time_min):
        with self._lock:
            self._run(run_id)
            frame = self._frame(run_id, time_min)
            roads = [{k: v for k, v in road.items() if k != 'state_version'} for road in frame.roads]
            return deepcopy({'run_id': run_id, 'scenario': frame.scenario, 'time_min': time_min,
                             'data_origin': frame.data_origin, 'mode': frame.mode,
                             'provenance': frame.provenance, 'roads': roads, 'buildings': frame.buildings})

    def switch_time(self, run_id, time_min, version):
        with self._lock:
            current = self._checked(run_id, version)
            frame = self._frame(run_id, time_min)
            if time_min != current['time_min']:
                current = self.effective_snapshot(current, frame, self._manual_closed[run_id], version + 1,
                                                  self._access[run_id].restricted)
                self._runs[run_id] = current
            return deepcopy(current)

    def set_manual_closure(self, run_id, road_id, version, closed):
        with self._lock:
            current = self._checked(run_id, version)
            frame = self._frame(run_id, current['time_min'])
            if road_id not in {road['road_id'] for road in frame.roads}:
                raise HTTPException(404, detail={"code": "road_not_found"})
            manual = self._manual_closed[run_id]
            changed = (road_id in manual) != closed
            if changed:
                next_manual = set(manual)
                if closed:
                    next_manual.add(road_id)
                else:
                    next_manual.discard(road_id)
                new_version = version + 1
                next_snapshot = self.effective_snapshot(current, frame, next_manual, new_version,
                                                        self._access[run_id].restricted)
                self._runs[run_id] = next_snapshot
                self._manual_closed[run_id] = next_manual
                self._changes[run_id].append({
                    'road_id': road_id, 'action': 'close' if closed else 'open',
                    'previous_state_version': version, 'state_version': new_version,
                    'effective_status': next(r['status'] for r in next_snapshot['roads'] if r['road_id'] == road_id),
                })
                current = next_snapshot
            return {'run_id': run_id, 'state_version': current['state_version'], 'changed': changed,
                    'manual_closed': road_id in self._manual_closed[run_id],
                    'road': deepcopy(next(r for r in current['roads'] if r['road_id'] == road_id))}

    def history(self, run_id):
        with self._lock:
            current = self._run(run_id)
            return deepcopy({'run_id': run_id, 'state_version': current['state_version'],
                             'changes': self._changes[run_id],
                             'dispatches': self._dispatches[run_id]})

    def dispatch_at(self, run_id, version, index):
        """Read one prior assignment under the same version check as the snapshot."""
        with self._lock:
            self._checked(run_id, version)
            records = self._dispatches[run_id]
            if not 0 <= index < len(records):
                raise HTTPException(404, detail={'code': 'dispatch_history_not_found'})
            record = records[index]
            if record['result']['state_version'] >= version:
                raise HTTPException(409, detail={'code': 'dispatch_history_version_conflict'})
            return deepcopy(record)

    def dispatch_evidence(self, run_id, index):
        with self._lock:
            self._run(run_id)
            if not 0 <= index < len(self._dispatches[run_id]):
                raise HTTPException(404, detail={'code': 'dispatch_history_not_found'})
            return deepcopy(self._evidence[run_id][f'{run_id}-dispatch-{index}'])

    def evidence(self, run_id, evidence_id):
        with self._lock:
            self._run(run_id)
            record = self._evidence[run_id].get(evidence_id)
            if record is None:
                raise HTTPException(404, detail={'code': 'evidence_not_found'})
            return deepcopy(record)

    def record_dispatch(self, run_id, version, record, context):
        # Provider execution may occur outside the lock. Recheck before publication
        # so a concurrent closure cannot make a stale result appear current.
        with self._lock:
            current = self._checked(run_id, version)
            index = len(self._dispatches[run_id])
            evidence_id = f'{run_id}-dispatch-{index}'
            frame = self._frame(run_id, current['time_min'])
            access = self._access[run_id]
            closures = {road['road_id']: [road.get('source', 'hazard')]
                        for road in frame.roads if road['status'] == 'closed'}
            for road_id in access.restricted:
                closures.setdefault(road_id, []).append('access')
            for road_id in sorted(self._manual_closed[run_id]):
                sources = closures.setdefault(road_id, [])
                if 'manual' not in sources:
                    sources.append('manual')
            evidence = {'evidence_id': evidence_id, 'run_id': run_id, 'state_version': version,
                        'dispatch_index': index, 'dispatch': record, **context,
                        'closure_sources': closures, 'access_restrictions': access.restricted,
                        'access_overrides': access.overrides}
            self._evidence[run_id][evidence_id] = deepcopy(evidence)
            self._dispatches[run_id].append(deepcopy(record))

import type { LineString, MultiPolygon, Point, Polygon } from 'geojson';

export const exerciseMode = import.meta.env.VITE_CITYRESCUE_MODE === 'exercise';

export type Origin = 'synthetic' | 'estimated' | 'real';
export type RoadStatus = 'open' | 'caution' | 'closed';

export interface Node {
  node_id: string;
  position: Point;
}
export interface Road {
  road_id: string;
  from_node: string;
  to_node: string;
  one_way: boolean;
  geometry: LineString;
}
export interface Building {
  building_id: string;
  name?: string;
  geometry: Polygon | MultiPolygon;
}
export interface Graph {
  campus: { campus_id: string; name: string; data_origin: Origin; data_source: string; verified: boolean };
  nodes: Node[];
  roads: Road[];
}
export interface Scenario {
  scenario_id: string;
  hazard_type: 'flood' | 'earthquake';
}
export interface MapState {
  roads: { road_id: string; status: RoadStatus; source?: string | null; depth_m: number | null }[];
  buildings: { building_id: string; risk_level: 'low' | 'medium' | 'high' | 'unknown' }[];
}
export interface TimeSlice extends MapState {
  run_id: string;
  scenario: Scenario;
  time_min: number;
  data_origin: Origin;
  mode: 'fixture_replay' | 'simulation';
}
export interface Snapshot extends TimeSlice {
  scenario_id: string;
  state_version: number;
}
export interface Timeline {
  run_id: string;
  time_min: number;
  state_version: number;
  times_min: number[];
}
export interface Vehicle {
  vehicle_id: string;
  node_id: string;
  capability: string[];
  available_at_min: number;
}
export interface ExerciseExamples {
  vehicles: Vehicle[];
  events: RescueEvent[];
}
export interface RescueEvent {
  event_id: string;
  node_id: string;
  priority: number;
  demand: number;
  status: 'pending' | 'in_progress' | 'assigned' | 'completed' | 'unreachable';
}
export interface Assignment {
  event_id: string;
  vehicle_id: string;
  road_ids: string[];
  eta_min: number | null;
  outcome: 'assigned' | 'unreachable';
  reason?: string | null;
}
export interface Dispatch {
  provider: string;
  unassigned_reasons?: Record<string, string>;
  result: {
    run_id: string;
    state_version: number;
    assignments: Assignment[];
    unassigned_events: string[];
  };
}
interface History {
  run_id: string;
  state_version: number;
  dispatches: Dispatch[];
  changes: { road_id: string; action: 'close' | 'open'; state_version: number }[];
}
export interface ExplainResult {
  run_id: string;
  state_version: number;
  summary: string;
  limitations: string[];
  evidence_ids: string[];
}
export interface Evidence {
  evidence_id: string;
  run_id: string;
  state_version: number;
  dispatch_index: number;
  snapshot: Snapshot;
  vehicles: Vehicle[];
  events: RescueEvent[];
  dispatch: Dispatch;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(`HTTP ${status}`);
  }
}

async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(10000);
  const response = await fetch('/api/v1' + path, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    ...(body && {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, payload?.detail);
  if (payload === null) throw new ApiError(502, { code: 'invalid_response' });
  return payload as T;
}

const runPath = (id: string) => '/simulation/runs/' + encodeURIComponent(id);
export const api = {
  graph: (signal?: AbortSignal) => request<Graph>('/campus/graph', undefined, signal),
  examples: (signal?: AbortSignal) =>
    request<ExerciseExamples>(exerciseMode ? '/exercise/examples' : '/campus/dispatch-inputs', undefined, signal),
  buildings: (signal?: AbortSignal) => request<Building[]>('/campus/buildings', undefined, signal),
  scenarios: (signal?: AbortSignal) => request<Scenario[]>('/scenarios', undefined, signal),
  start: (scenario_id: string) => request<{ run_id: string }>('/simulation/runs', { scenario_id }),
  state: (id: string) => request<Snapshot>(runPath(id) + '/state'),
  history: (id: string) => request<History>(runPath(id) + '/history'),
  timeline: (id: string) => request<Timeline>(runPath(id) + '/timeline'),
  preview: (id: string, time: number, signal: AbortSignal) =>
    request<TimeSlice>(runPath(id) + '/timeline/' + time, undefined, signal),
  activate: (run: Snapshot, time_min: number) =>
    request<Snapshot>(runPath(run.run_id) + '/timeline', { time_min, state_version: run.state_version }),
  explanation: (id: string, index: number, signal: AbortSignal) =>
    request<ExplainResult>(runPath(id) + '/dispatches/' + index + '/explanation', undefined, signal),
  evidence: (id: string, evidenceId: string, signal: AbortSignal) =>
    request<Evidence>(runPath(id) + '/evidence/' + encodeURIComponent(evidenceId), undefined, signal),
  changeRoad: (run: Snapshot, road: string, close: boolean) =>
    request<{ state_version: number }>(
      runPath(run.run_id) + '/roads/' + encodeURIComponent(road) + (close ? '/close' : '/open'),
      { state_version: run.state_version },
    ),
  dispatch: (run: Snapshot, vehicles: Vehicle[], events: RescueEvent[], index?: number) =>
    request<Dispatch>(index === undefined ? '/dispatch' : '/dispatch/replan', {
      run_id: run.run_id, state_version: run.state_version, vehicles, events,
      ...(index === undefined ? {} : { previous_dispatch_index: index }),
    }),
};

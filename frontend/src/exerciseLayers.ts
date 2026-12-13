import type { Map as MapLibreMap, GeoJSONSource } from 'maplibre-gl';
import type { Feature, FeatureCollection, Geometry } from 'geojson';
import type { Assignment, Building, Graph, MapState, RescueEvent, Vehicle } from './api';

export const isSipailou = (graph?: Graph) => graph?.campus.campus_id === 'SEU-SPL-01';
const roadColors = { open: '#46827a', caution: '#c0770c', closed: '#cf3439', restricted: '#795976', unknown: '#829597' };
export const riskColors = { low: '#70b297', medium: '#efb448', high: '#db5350', unknown: '#cbd4d6' };

// Render the existing point layers with local icons. The tip stays on the
// actual node even when a vehicle and an event share the same coordinates.
function markerImage(vehicle: boolean) {
  const canvas = document.createElement('canvas');
  canvas.width = 60;
  canvas.height = 72;
  const ctx = canvas.getContext('2d')!;
  ctx.scale(2, 2);
  ctx.fillStyle = vehicle ? '#103e72' : '#a32266';
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 2;
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(9, 22);
  ctx.lineTo(vehicle ? 4 : 26, 34);
  ctx.lineTo(21, 22);
  ctx.stroke();
  ctx.fill();
  ctx.beginPath();
  if (vehicle) ctx.roundRect(2, 1, 26, 25, 6);
  else ctx.arc(15, 14, 13, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = '#fff';
  if (vehicle) {
    ctx.fillRect(8, 11, 14, 5);
    ctx.fillRect(12.5, 6.5, 5, 14);
  } else {
    ctx.fillRect(13.5, 6.5, 3, 10);
    ctx.fillRect(13.5, 18.5, 3, 3);
  }
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

// Use names from Building only. Rasterizing short labels locally keeps the
// offline style free of external glyph requests and lets MapLibre avoid collisions.
const landmarks = new Set(['东南大学大礼堂', '四牌楼图书馆', '南门', '李文正楼', '东南大学校医院',
  '中大院', '逸夫科技馆', '中大校友会堂', '东南院', '体育馆', '微波楼', '榴园宾馆', '莘园餐厅', '软件学院']);
function landmarkImage(name: string) {
  const canvas = document.createElement('canvas');
  canvas.width = 2 * (name.length * 12 + 10);
  canvas.height = 42;
  const ctx = canvas.getContext('2d')!;
  ctx.font = '600 24px "Microsoft YaHei UI", sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#f7faf5';
  ctx.lineWidth = 6;
  ctx.strokeText(name, canvas.width / 2, 21);
  ctx.fillStyle = '#344b53';
  ctx.fillText(name, canvas.width / 2, 21);
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

export interface ExerciseLayers {
  graph: Graph;
  run: MapState | null;
  buildings: Building[];
  vehicles: Vehicle[];
  events: RescueEvent[];
  current: Assignment[];
  previous: Assignment[];
  focusedTaskId: string | null;
  focusedVehicleId?: string;
  roadId: string;
  nodeId: string;
  onRoad: (id: string) => void;
  onNode: (id: string) => void;
  onTask: (id: string) => void;
}

const feature = (geometry: Geometry, properties: Record<string, unknown> = {}): Feature =>
  ({ type: 'Feature', geometry, properties });
const collection = (features: Feature[] = []): FeatureCollection =>
  ({ type: 'FeatureCollection', features });

const sourceIds = ['risk-buildings', 'roads', 'nodes', 'events', 'vehicles', 'previous', 'current'];

export function addExerciseLayers(map: MapLibreMap, current: () => ExerciseLayers | null) {
  for (const id of sourceIds) {
    map.addSource(id, { type: 'geojson', data: collection() });
  }

  map.addLayer({ id: 'risk-buildings', type: 'fill', source: 'risk-buildings',
    paint: { 'fill-color': ['match', ['get', 'risk'], 'low', riskColors.low, 'medium', riskColors.medium,
      'high', riskColors.high, riskColors.unknown], 'fill-opacity': .94 } });
  map.addLayer({ id: 'building-outline', type: 'line', source: 'risk-buildings',
    paint: { 'line-color': ['case', ['==', ['get', 'risk'], 'high'], '#a92428', '#9cacb2'],
      'line-width': ['case', ['==', ['get', 'risk'], 'high'], 2, 1] } });
  map.addLayer({ id: 'road-casing', type: 'line', source: 'roads',
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-width': ['interpolate', ['linear'], ['zoom'], 13, 2, 16, 6, 19, 11],
      'line-color': '#ffffff' } });
  map.addLayer({ id: 'roads', type: 'line', source: 'roads',
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-width': ['interpolate', ['linear'], ['zoom'], 13, 1.4,
        16, ['case', ['get', 'selected'], 7, ['in', ['get', 'status'], ['literal', ['open','unknown']]], 2.6, 5],
        19, ['case', ['get', 'selected'], 10, 6]],
      'line-color': ['match', ['get', 'status'], 'open', roadColors.open, 'caution',
        roadColors.caution, 'closed', roadColors.closed, 'restricted', roadColors.restricted, roadColors.unknown],
    } });
  map.addLayer({ id: 'closed-road-pattern', type: 'line', source: 'roads',
    filter: ['in', ['get', 'status'], ['literal', ['closed', 'restricted']]],
    paint: { 'line-color': '#fff4ec', 'line-width': 2, 'line-dasharray': [2, 3] } });
  map.addLayer({ id: 'previous', type: 'line', source: 'previous',
    paint: { 'line-color': '#283441', 'line-width': 4, 'line-dasharray': [1.6, 1.6],
      'line-opacity': ['case', ['get', 'emphasized'], 1, .34] },
    layout: { 'line-cap': 'round' } });
  map.addLayer({ id: 'current-outline', type: 'line', source: 'current',
    paint: { 'line-color': '#f7fcfb', 'line-width': ['case', ['get', 'emphasized'], 10, 5] },
    layout: { 'line-cap': 'round', 'line-join': 'round' } });
  map.addLayer({ id: 'current', type: 'line', source: 'current',
    paint: { 'line-color': '#1261d4', 'line-width': ['case', ['get', 'emphasized'], 6, 3],
      'line-opacity': ['case', ['get', 'emphasized'], 1, .6] },
    layout: { 'line-cap': 'round', 'line-join': 'round' } });
  map.addLayer({ id: 'nodes', type: 'circle', source: 'nodes',
    paint: { 'circle-color': '#f8fcfa', 'circle-stroke-color': '#476765',
      'circle-stroke-width': ['case', ['get', 'selected'], 3, 1],
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 14, ['case', ['get', 'selected'], 5, 0],
        16, ['case', ['get', 'selected'], 6, 1.25], 18, ['case', ['get', 'selected'], 6, 2.5]] } });
  map.addLayer({ id: 'landmark-labels', type: 'symbol', source: 'risk-buildings', minzoom: 15,
    filter: ['has', 'label'], layout: { 'icon-image': ['get', 'label'], 'icon-padding': 5 } });
  for (const id of ['vehicles', 'events']) {
    const vehicle = id === 'vehicles';
    map.addImage(id, markerImage(vehicle), { pixelRatio: 2 });
    map.addLayer({ id, type: 'symbol', source: id, layout: {
      'icon-image': id, 'icon-allow-overlap': true, 'icon-offset': [vehicle ? 11 : -11, -16],
      'icon-size': ['case', ['get', 'selected'], 1.15, 1],
    }, paint: { 'icon-opacity': ['case', ['get', 'emphasized'], 1, .65] } });
  }

  map.on('click', ({ point }) => {
    const handlers = current();
    if (!handlers) return;
    const box: [[number, number], [number, number]] = [
      [point.x - 4, point.y - 4], [point.x + 4, point.y + 4],
    ];
    const hits = map.queryRenderedFeatures(box, { layers: ['nodes', 'roads', 'events'] });
    const task = hits.find((item) => item.layer.id === 'events');
    const node = hits.find((item) => item.layer.id === 'nodes');
    const road = hits.find((item) => item.layer.id === 'roads');
    if (task) handlers.onTask(String(task.properties.id));
    else if (node) handlers.onNode(String(node.properties.id));
    else if (road) handlers.onRoad(String(road.properties.id));
  });
  for (const layer of ['roads', 'nodes', 'events']) {
    map.on('mouseenter', layer, () => { map.getCanvas().style.cursor = 'pointer'; });
    map.on('mouseleave', layer, () => { map.getCanvas().style.cursor = ''; });
  }
}

export function renderExercise(map: MapLibreMap, props: ExerciseLayers | null) {
  if (!props) {
    for (const id of sourceIds) map.getSource<GeoJSONSource>(id)?.setData(collection());
    return;
  }
  const nodes = new Map(props.graph.nodes.map((node) => [node.node_id, node.position]));
  const roads = new Map(props.graph.roads.map((road) => [road.road_id, road.geometry]));
  const sipailou = isSipailou(props.graph);
  const status = new Map(props.run?.roads.map((road) => [road.road_id,
    sipailou && road.status === 'closed' && road.source === 'baseline' ? 'restricted' : road.status]));
  const point = (id: string, nodeId: string, focusedId: string | null | undefined) => {
    const geometry = nodes.get(nodeId);
    return geometry ? [feature(geometry, { id, selected: id === focusedId, emphasized: !props.focusedTaskId || id === focusedId })] : [];
  };
  const lines = (assignments: Assignment[]) => assignments.flatMap((assignment) =>
    assignment.road_ids.flatMap((id) => {
      const geometry = roads.get(id);
      return geometry ? [feature(geometry, {
        id, emphasized: !props.focusedTaskId || assignment.event_id === props.focusedTaskId,
      })] : [];
    }));
  const risks = new Map(props.run?.buildings.map((building) => [building.building_id, building.risk_level]));
  const labels = new Set<string>();
  const sources = {
    'risk-buildings': props.buildings.map(({ building_id: id, geometry, name }) => {
      const risk = risks.get(id) ?? 'unknown';
      if (sipailou && name && landmarks.has(name) && !labels.has(name)) {
        labels.add(name);
        if (!map.hasImage(name)) map.addImage(name, landmarkImage(name), { pixelRatio: 2 });
        return feature(geometry, { id, risk, label: name });
      }
      return feature(geometry, { id, risk });
    }),
    roads: props.graph.roads.map((road) => feature(road.geometry, {
      id: road.road_id, status: status.get(road.road_id) ?? 'unknown', selected: road.road_id === props.roadId,
    })),
    nodes: props.graph.nodes.map((node) => feature(node.position, {
      id: node.node_id, selected: node.node_id === props.nodeId,
    })),
    events: props.events.flatMap((event) => point(event.event_id, event.node_id, props.focusedTaskId)),
    vehicles: props.vehicles.flatMap((vehicle) => point(vehicle.vehicle_id, vehicle.node_id, props.focusedVehicleId)),
    previous: lines(props.previous),
    current: lines(props.current),
  };
  for (const [id, features] of Object.entries(sources)) {
    map.getSource<GeoJSONSource>(id)?.setData(collection(features));
  }
}

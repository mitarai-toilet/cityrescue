import { useEffect, useRef, useState } from 'react';
import { LngLatBounds, Map as MapLibreMap, Marker, NavigationControl, ScaleControl, setWorkerUrl, type FilterSpecification } from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import type { FeatureCollection, Position } from 'geojson';
import { addExerciseLayers, isSipailou, renderExercise, type ExerciseLayers } from './exerciseLayers';

import { exerciseMode, type Graph } from './api';

setWorkerUrl(workerUrl);

interface ReferenceData extends FeatureCollection {
  landmarks: { name: string; position: Position }[];
}

const mapBounds = new LngLatBounds([118.789, 31.868], [118.842, 31.914]);
const campusBounds = new LngLatBounds([118.8068, 31.8827], [118.8227, 31.8982]);
// The graph includes approach roads several km beyond the campus. Frame the
// main teaching area on arrival/reset, without clipping any features or panning.
function sipailouView(width: number) {
  return width < 580
    ? new LngLatBounds([118.78765, 32.05535], [118.79125, 32.05865])
    : new LngLatBounds([118.7858, 32.0552], [118.7920, 32.05905]);
}
const mapUrl = 'https://www.openstreetmap.org/way/171389014';
const kinds = (...values: string[]): FilterSpecification =>
  ['match', ['get', 'kind'], values, true, false];

function addReferenceLayers(map: MapLibreMap, data: ReferenceData) {
  map.addSource('local-campus', { type: 'geojson', data, attribution: '© OpenStreetMap contributors' });
  const areas = [
    ['campus', '#e8efdf', '#a3b5a1'],
    ['green', '#cbdec3', '#b8cdb4'],
    ['sport', '#c2dcca', '#99b9a8'],
    ['water', '#a9ccdc', '#88b7ca'],
  ];
  for (const [kind, fill, outline] of areas) {
    map.addLayer({ id: kind, type: 'fill', source: 'local-campus', filter: kinds(kind),
      paint: { 'fill-color': fill, 'fill-outline-color': outline } });
  }
  map.addLayer({ id: 'street-borders', type: 'line', source: 'local-campus', filter: kinds('road', 'main-road'),
    layout: { 'line-join': 'round', 'line-cap': 'round' },
    paint: { 'line-color': '#ccd3c9',
      'line-width': ['interpolate', ['linear'], ['zoom'], 14, 2.4, 18, 12] } });
  map.addLayer({ id: 'streets', type: 'line', source: 'local-campus', filter: kinds('road', 'main-road'),
    layout: { 'line-join': 'round', 'line-cap': 'round' },
    paint: { 'line-color': ['match', ['get', 'kind'], 'main-road', '#fff7dd', '#fffefa'],
      'line-width': ['interpolate', ['linear'], ['zoom'], 14, 1.5, 18, 10] } });
  map.addLayer({ id: 'footpaths', type: 'line', source: 'local-campus', filter: kinds('walk'),
    paint: { 'line-color': '#aaa493', 'line-width': 1, 'line-opacity': .55, 'line-dasharray': [2, 2.5] } });
  map.addLayer({ id: 'buildings', type: 'fill', source: 'local-campus', filter: kinds('building'),
    paint: { 'fill-color': '#c9c6ba', 'fill-outline-color': '#aaa99f' } });

  const detailLabels: HTMLSpanElement[] = [];
  for (const { name, position } of data.landmarks) {
    const label = document.createElement('span');
    label.className = name === '九龙湖' ? 'map-label water-label' : 'map-label';
    label.textContent = name.replace('东南大学九龙湖校区', '');
    new Marker({ element: label, anchor: 'center' }).setLngLat([position[0], position[1]]).addTo(map);
    if (name === '桃园食堂' || name === '大学生活动中心') detailLabels.push(label);
  }
  const updateLabels = () => {
    for (const label of detailLabels) label.hidden = map.getZoom() < 16;
  };
  map.on('zoom', updateLabels);
  updateLabels();
}

export default function ReferenceMap({ exercise, graph, buildings, graphUnavailable }: {
  exercise: ExerciseLayers | null;
  graph?: Graph;
  buildings: ExerciseLayers['buildings'];
  graphUnavailable: boolean;
}) {
  const target = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const current = useRef(exercise);
  current.current = exercise;
  const currentBuildings = useRef(buildings);
  currentBuildings.current = buildings;
  const mapGraph = exerciseMode ? undefined : graph;
  const fitRef = useRef<() => void>(() => {});
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');

  useEffect(() => {
    if (!target.current || (!exerciseMode && !mapGraph)) return;
    const container = target.current;
    const sipailou = isSipailou(mapGraph);
    const bounds = sipailou ? sipailouView(container.clientWidth) : exerciseMode ? campusBounds : new LngLatBounds();
    if (mapGraph && !sipailou) {
      const extend = ([longitude, latitude]: Position) => bounds.extend([longitude, latitude]);
      mapGraph.nodes.forEach((node) => extend(node.position.coordinates));
      mapGraph.roads.forEach((road) => road.geometry.coordinates.forEach(extend));
    }
    let map: MapLibreMap;
    try {
      map = new MapLibreMap({
        container, style: { version: 8, sources: {}, layers: [
          { id: 'ground', type: 'background', paint: { 'background-color': sipailou ? '#f2f5ed' : '#f0efe5' } },
        ] },
        center: bounds.isEmpty() ? [0, 0] : bounds.getCenter(), zoom: sipailou ? 16 : 15,
        minZoom: exerciseMode ? 13.5 : 0, maxZoom: 19,
        maxBounds: exerciseMode ? mapBounds : undefined, pitchWithRotate: false, dragRotate: false,
        renderWorldCopies: false, attributionControl: false,
      });
    } catch {
      setStatus('error');
      return;
    }

    const controller = new AbortController();
    mapRef.current = map;
    fitRef.current = () => {
      if (sipailou) {
        map.fitBounds(sipailouView(container.clientWidth), {
          padding: container.clientWidth < 580 ? 17 : 26, maxZoom: 17, duration: 0,
        });
        return;
      }
      const fitBounds = bounds.isEmpty() ? new LngLatBounds() : new LngLatBounds(bounds.toArray());
      if (mapGraph) {
        const extend = ([longitude, latitude]: Position) => fitBounds.extend([longitude, latitude]);
        currentBuildings.current.forEach(({ geometry }) => {
          const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
          polygons.forEach((polygon) => polygon.forEach((ring) => ring.forEach(extend)));
        });
      }
      if (!fitBounds.isEmpty()) map.fitBounds(fitBounds, {
        padding: container.clientWidth > 580 ? 42 : 14, maxZoom: 16, duration: 0,
      });
    };
    map.addControl(new NavigationControl(), 'top-right');
    map.addControl(new ScaleControl({ unit: 'metric' }), 'bottom-left');
    const observer = new ResizeObserver(() => { map.resize(); fitRef.current(); });
    observer.observe(container);
    map.once('load', async () => {
      try {
        if (exerciseMode) {
          const response = await fetch(import.meta.env.BASE_URL + 'maps/jiulonghu.json', { signal: controller.signal });
          if (!response.ok) throw new Error('Reference map unavailable');
          const data: ReferenceData = await response.json();
          if (controller.signal.aborted) return;
          addReferenceLayers(map, data);
        }
        addExerciseLayers(map, () => current.current);
        renderExercise(map, current.current);
        fitRef.current();
        map.once('idle', () => {
          if (controller.signal.aborted) return;
          if (!exerciseMode) { setStatus('ready'); return; }
          const rendered = map.queryRenderedFeatures({ layers: ['buildings', 'streets', 'water'] });
          setStatus(rendered.length ? 'ready' : 'error');
        });
      } catch {
        if (!controller.signal.aborted) setStatus('error');
      }
    });
    map.on('error', () => setStatus('error'));
    return () => {
      controller.abort();
      observer.disconnect();
      mapRef.current = null;
      map.remove();
    };
  }, [mapGraph]);

  useEffect(() => {
    const map = mapRef.current;
    if (map?.getSource('roads')) renderExercise(map, exercise);
  }, [exercise]);

  return <div className="map-surface reference-surface">
    <div ref={target} className="map-canvas" aria-label={graph ? graph.campus.name + '地图' : '校园地图'} />
    {status === 'loading' && <p className="map-fallback" role="status">
      {graphUnavailable && !exerciseMode ? '校园路网暂不可用，可在演练控制中重试。' : '正在加载校园地图…'}
    </p>}
    {status === 'error' && <p className="map-fallback" role="status">
      地图渲染不可用。{exerciseMode && <a href={mapUrl} target="_blank" rel="noreferrer">在 OpenStreetMap 查看校区</a>}
    </p>}
    <button className="map-reset" type="button" onClick={() => fitRef.current()} disabled={status !== 'ready'}>
      回到校区
    </button>
    {(exerciseMode || /OpenStreetMap/i.test(graph?.campus.data_source ?? '')) && <span className="map-attribution">
      {graph?.campus.data_source.includes('ODbL 1.0') && 'ODbL 1.0 · '}
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
    </span>}
  </div>;
}

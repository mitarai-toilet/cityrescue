import { useEffect, useRef, useState, type FormEvent } from 'react';
import ReferenceMap from './ReferenceMap';
import DispatchExplanation from './DispatchExplanation';
import { isSipailou, riskColors } from './exerciseLayers';
import { CampusResourceStatus, useCampusResource } from './CampusResource';
import {
  ApiError, api, exerciseMode, type Building, type Dispatch, type Assignment,
  type RoadStatus, type Snapshot, type Timeline, type TimeSlice,
} from './api';
import { applyDispatch, newBoard, readDraft, reserveVehicles, writeDraft } from './operations';

const statusNames: Record<RoadStatus, string> = { open: '正常', caution: '警戒', closed: '封闭' };
const originNames = { synthetic: '合成数据', estimated: '估算数据', real: '真实数据' };
const riskNames = { high: '高风险', medium: '中风险', low: '低风险', unknown: '未评估' };
const riskOrder = { high: 0, medium: 1, low: 2, unknown: 3 };
const unassignedLabels: Record<string, string> = {
  insufficient_vehicles: '本轮可用车辆已分配完',
  vehicles_unavailable: '当前所有车辆暂不可用',
  capability_mismatch: '当前可用车辆不具备任务所需能力',
  route_unreachable: '具备所需能力的可用车辆无法到达任务点',
  event_not_pending: '任务不处于待处理状态',
};
const emptyAssignments: Assignment[] = [];
const emptyBuildings: Building[] = [];
const taskStatus = { pending: '待处理', assigned: '已分配', in_progress: '执行中', completed: '已完成', unreachable: '不可达' };

function describeError(error: unknown) {
  if (!(error instanceof ApiError)) return '连接失败。检查调度后端是否运行，再重试。';
  const code = (error.detail as { code?: string } | null)?.code;
  switch (error.status) {
    case 404: return '运行或接口不可用。若后端已重启，请重新启动情景。';
    case 409: return '请求与当前道路状态或调度历史冲突。检查最新状态后重试。';
    case 422: return '调度输入不符合契约。检查任务、车辆位置和任务状态。';
    case 501: return '当前后端未启用此调度能力。请确认使用统一算法后端。';
    case 503: return '后端数据或仿真服务暂不可用。检查服务后重试。';
    default: return `请求失败（HTTP ${error.status}${code ? ` · ${code}` : ''}）。请检查后端。`;
  }
}

function eta(value: number | null) {
  return value === null ? '无 ETA' : `${value.toFixed(2)} 分钟`;
}

function routeReason(reason?: string | null) {
  if (reason === 'no_route_after_replan' || reason === 'unreachable') return '当前路网没有可通行路线';
  return reason || '当前路网没有可通行路线';
}

function App() {
  const graphResource = useCampusResource(api.graph);
  const buildingsResource = useCampusResource(api.buildings);
  const scenariosResource = useCampusResource(api.scenarios);
  const examplesResource = useCampusResource(api.examples);
  const graph = graphResource.status === 'ready' ? graphResource.data : undefined;
  const buildings = buildingsResource.status === 'ready' ? buildingsResource.data : emptyBuildings;
  const scenarios = scenariosResource.status === 'ready' ? scenariosResource.data : [];
  const examples = examplesResource.status === 'ready' ? examplesResource.data : null;
  const [selectedScenario, setSelectedScenario] = useState('');
  const scenarioId = scenarios.some((scenario) => scenario.scenario_id === selectedScenario)
    ? selectedScenario : scenarios[0]?.scenario_id ?? '';
  const [run, setRun] = useState<Snapshot | null>(null);
  const [draft] = useState(readDraft);
  const [draftChecked, setDraftChecked] = useState(!draft);
  const [showExercise, setShowExercise] = useState(true);
  const [runId, setRunId] = useState<string | null>(null);
  const [board, setBoard] = useState(newBoard);
  const { vehicles, events, results } = board;
  const [needsSync, setNeedsSync] = useState(Boolean(draft));
  const [confirmStart, setConfirmStart] = useState(false);
  const [dispatchHistory, setDispatchHistory] = useState<Dispatch[]>([]);
  const [explanationIndex, setExplanationIndex] = useState<number | null>(null);
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [previewRequest, setPreviewRequest] = useState<{ time: number } | null>(null);
  const [previewFrame, setPreviewFrame] = useState<TimeSlice | null>(null);
  const previewTime = previewRequest?.time ?? null;
  const preview = previewFrame?.run_id === runId && previewFrame?.time_min === previewTime ? previewFrame : null;
  const [previewError, setPreviewError] = useState('');
  const [roadId, setRoadId] = useState('');
  const [manualRoads, setManualRoads] = useState<string[]>([]);
  const [nodeId, setNodeId] = useState('');
  const [priority, setPriority] = useState(1);
  const [demand, setDemand] = useState(1);
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [activeNode, setActiveNode] = useState('');
  const [unavailable, setUnavailable] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);

  function clearPreview() {
    setPreviewRequest(null);
    setPreviewFrame(null);
    setPreviewError('');
  }

  async function refreshRun(runId: string, initialState?: Snapshot) {
    const knownState = initialState ?? (run?.run_id === runId ? run : null);
    const isFlood = (state: Snapshot) => !exerciseMode && state.scenario?.hazard_type === 'flood';
    const getTimeline = () => api.timeline(runId).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    });
    for (let attempt = 0; attempt < 2; attempt++) {
      const [state, history, fetchedTimeline] = await Promise.all([
        attempt === 0 && initialState ? initialState : api.state(runId),
        api.history(runId),
        knownState && isFlood(knownState) ? getTimeline() : null,
      ]);
      const currentTimeline = !knownState && isFlood(state) ? await getTimeline() : fetchedTimeline;
      if (state.run_id !== runId || history.run_id !== runId || history.state_version !== state.state_version ||
        (currentTimeline && (currentTimeline.run_id !== runId || currentTimeline.state_version !== state.state_version ||
          currentTimeline.time_min !== state.time_min))) continue;
      setRun(state);
      setTimeline(currentTimeline);
      setDispatchHistory(history.dispatches);
      const closed = new Set<string>();
      for (const change of history.changes) {
        if (change.action === 'close') closed.add(change.road_id);
        else closed.delete(change.road_id);
      }
      setManualRoads([...closed]);
      setNeedsSync(false);
      return { state, history };
    }
    throw new ApiError(409, { code: 'snapshot_history_conflict' });
  }

  async function recoverRun(id: string) {
    const { state, history } = await refreshRun(id);
    // A dispatch may have committed even when its HTTP response was interrupted.
    setBoard((existing) => {
      const statuses = new Map(existing.events.map((event) => [event.event_id, event.status]));
      let next = existing;
      for (const record of history.dispatches) {
        const recovered = record.result.assignments.filter((assignment) => {
          const status = statuses.get(assignment.event_id);
          const prior = next.results[assignment.event_id];
          if (status === 'pending' && assignment.outcome === 'assigned') {
            statuses.set(assignment.event_id, 'assigned');
            return true;
          }
          return (status === 'assigned' || status === 'in_progress') &&
            record.result.state_version > (prior?.version ?? -1) &&
            assignment.vehicle_id === prior?.assignment?.vehicle_id;
        });
        const unassigned = record.result.unassigned_events.filter((id) =>
          statuses.get(id) === 'pending' && record.result.state_version >= (next.results[id]?.version ?? -1));
        if (recovered.length || unassigned.length) {
          next = applyDispatch(next, { ...record, result: {
            ...record.result, assignments: recovered, unassigned_events: unassigned,
          } }, next.vehicles);
        }
      }
      return next;
    });
    return state;
  }

  async function perform(action: () => Promise<void>, updatesRun = false) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setNotice('');
    setError('');
    try {
      await action();
    } catch (caught) {
      if (updatesRun && (!(caught instanceof ApiError) || [404, 409, 500, 502, 503, 504].includes(caught.status))) {
        setNeedsSync(true);
        if (runId && caught instanceof ApiError && caught.status === 409) {
          clearPreview();
          await recoverRun(runId).catch(() => {});
        }
      }
      setError(describeError(caught));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!graph) return;
    setNodeId(graph.nodes[0]?.node_id ?? '');
    setRoadId(graph.roads[0]?.road_id ?? '');
    setDraftChecked(true);
    if (!draft || draft.campusId !== graph.campus.campus_id) {
      setNeedsSync(false);
      return;
    }
    setRunId(draft.runId);
    setBoard(draft.board);
    void perform(async () => {
      const restored = await recoverRun(draft.runId);
      setSelectedScenario(restored.scenario_id);
      setNotice('已恢复此标签页的演示任务，并同步后端路网。');
    });
  }, [graph, draft]);
  useEffect(() => {
    if (runId && examples?.vehicles.length) {
      setBoard((existing) => existing.vehicles.length ? existing : { ...existing, vehicles: examples.vehicles });
    }
  }, [runId, examples]);
  useEffect(() => {
    if (graph && draftChecked) writeDraft(runId, board, graph.campus.campus_id);
  }, [runId, board, graph, draftChecked]);
  useEffect(() => {
    if (!runId || !previewRequest) return;
    const { time } = previewRequest;
    const controller = new AbortController();
    void api.preview(runId, time, controller.signal).then((frame) => {
      if (controller.signal.aborted) return;
      if (frame.run_id !== runId || frame.time_min !== time) throw new ApiError(502, null);
      setPreviewFrame(frame);
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      setPreviewError(error instanceof ApiError && error.status === 404
        ? '该时间片不可用，请选择其他时间片。' : '无法加载预览，请重试或返回当前。');
    });
    return () => controller.abort();
  }, [runId, previewRequest]);

  function startRun() {
    if (!graph || !scenarioId || !draftChecked) return;
    return perform(async () => {
      const created = await api.start(scenarioId);
      setRunId(created.run_id);
      setRun(null);
      setTimeline(null);
      clearPreview();
      setDispatchHistory([]);
      setExplanationIndex(null);
      setNeedsSync(true);
      setBoard(newBoard(examples?.vehicles));
      setFocusedId(null);
      setRoadId(graph.roads[0]?.road_id ?? '');
      setNodeId(graph.nodes[0]?.node_id ?? '');
      setActiveNode('');
      setShowExercise(true);
      setConfirmStart(false);
      setUnavailable(false);
      await refreshRun(created.run_id);
      setNotice(examples?.events.length ? '灾害情景已启动。可添加求救任务或载入演示任务。' : '灾害情景已启动。可查看灾情或添加求救任务。');
    });
  }

  function syncRun() {
    if (!runId) return;
    return perform(async () => {
      clearPreview();
      setNeedsSync(true);
      await recoverRun(runId);
      setNotice('当前运行已同步。');
    });
  }

  function selectTime(time: number) {
    if (!run || busy || needsSync) return;
    if (time === run.time_min) {
      clearPreview();
      return;
    }
    if (time === previewTime && !previewError) return;
    setShowExercise(true);
    setPreviewFrame(null);
    setPreviewError('');
    setPreviewRequest({ time });
  }

  function activateTime() {
    if (!run || !preview || needsSync) return;
    return perform(async () => {
      const next = await api.activate(run, preview.time_min);
      clearPreview();
      setNeedsSync(true);
      const { state } = await refreshRun(run.run_id, next);
      const closed = new Set(state.roads.filter((road) => road.status === 'closed').map((road) => road.road_id));
      const affected = events.filter(({ event_id, status }) =>
        (status === 'assigned' || status === 'in_progress') &&
        results[event_id]?.assignment?.road_ids.some((id) => closed.has(id)));
      setNotice(`当前生效时间为第 ${state.time_min} 分钟。${affected.length
        ? ` ${affected.length} 项救援任务路线受阻，可检查后重规划。` : ''}`);
    }, true);
  }

  const isPreviewing = previewTime !== null;
  const actionsDisabled = busy || needsSync || isPreviewing;

  function addEvent(event: FormEvent) {
    event.preventDefault();
    if (!run || !nodeId || actionsDisabled) return;
    const provisionalId = examples ? null
      : 'B-E-' + Array.from(crypto.getRandomValues(new Uint32Array(2)), (part) => part.toString(36)).join('-');
    setBoard((existing) => {
      const occupied = new Set([...existing.events, ...fixtureTasks].map((item) => item.event_id));
      let id = 1;
      while (occupied.has('B-E' + id)) id++;
      return { ...existing, events: [...existing.events,
        { event_id: provisionalId ?? `B-E${id}`, node_id: nodeId, priority, demand, status: 'pending' }] };
    });
    setNotice('求救任务已添加。');
  }

  function loadFixture() {
    if (!fixtureTasks.length || actionsDisabled) return;
    setBoard((existing) => ({ ...existing, events: [...existing.events, ...fixtureTasks.filter((task) =>
      !existing.events.some((event) => event.event_id === task.event_id))] }));
    setNotice('已载入当前校园的演练任务。');
  }

  function changeRoad(close: boolean) {
    if (!run || !roadId || actionsDisabled) return;
    return perform(async () => {
      await api.changeRoad(run, roadId, close);
      setNeedsSync(true);
      const { state } = await refreshRun(run.run_id);
      const status = state.roads.find((road) => road.road_id === roadId)?.status;
      setNotice(`${roadId} · ${status ? statusNames[status] : '状态已更新'}。${
        Object.values(results).some((result) => result.version !== state.state_version)
          ? '可按新版本重新调度或重规划。' : ''
      }`);
    }, true);
  }

  function dispatchPending() {
    if (!run || !vehicles.length || !pending.length || actionsDisabled) return;
    return perform(async () => {
      const candidates = reserveVehicles(board, run.time_min, unavailable);
      const next = await api.dispatch(run, candidates, events.filter((event) => event.status === 'pending'));
      setBoard((existing) => applyDispatch(existing, next, candidates));
      await refreshRun(run.run_id);
      setNotice('调度结果已更新。');
    }, true);
  }

  function focusTask(id: string | null) {
    setFocusedId(id);
    if (id) setShowExercise(true);
    const vehicleId = id ? results[id]?.assignment?.vehicle_id : undefined;
    setActiveNode(vehicles.find((vehicle) => vehicle.vehicle_id === vehicleId)?.node_id ?? '');
  }

  const roadStates = new Map(run?.roads.map((item) => [item.road_id, item.status]));
  const remainsPassable = (assignment?: Assignment) => Boolean(run && assignment?.outcome === 'assigned'
    && assignment.road_ids.every((id) => roadStates.has(id) && roadStates.get(id) !== 'closed'));

  function changeTask(id: string, status: 'in_progress' | 'completed') {
    const task = events.find((event) => event.event_id === id);
    const assignment = results[id]?.assignment;
    if (!task || !assignment || actionsDisabled || !remainsPassable(assignment)) return;
    if (status === 'completed' ? task.status !== 'in_progress' : task.status !== 'assigned') return;
    setBoard((existing) => ({
      ...existing,
      events: existing.events.map((event) => event.event_id === id ? { ...event, status } : event),
      vehicles: status === 'completed' ? existing.vehicles.map((vehicle) =>
        vehicle.vehicle_id === assignment.vehicle_id ? { ...vehicle, node_id: task.node_id } : vehicle) : existing.vehicles,
    }));
    focusTask(id);
    setNotice(status === 'completed' ? '任务已完成，车辆已在求救节点释放。' : '任务已开始，车辆继续保持占用。');
    setError('');
  }

  const focusedTask = events.find((event) => event.event_id === focusedId);
  const focusedResult = focusedId ? results[focusedId] : undefined;
  const active = focusedTask?.status === 'assigned' || focusedTask?.status === 'in_progress'
    ? focusedResult?.assignment : undefined;

  function replan() {
    if (!run || !active || !activeNode || !focusedTask || actionsDisabled) return;
    return perform(async () => {
      const { state, history } = await refreshRun(run.run_id);
      if (state.state_version !== run.state_version) {
        setError('道路状态已更新。请确认最新状态后重试。');
        return;
      }
      const matchesActive = (assignment: Assignment) =>
        assignment.event_id === active.event_id && assignment.vehicle_id === active.vehicle_id;
      const index = history.dispatches.findLastIndex((record) =>
        record.result.state_version < state.state_version && record.result.assignments.some(matchesActive));
      if (index < 0) {
        setError('找不到更早道路版本的车辆分配。请先完成调度，再变更道路状态。');
        return;
      }
      const confirmed = vehicles.map((vehicle) => vehicle.vehicle_id === active.vehicle_id
        ? { ...vehicle, node_id: activeNode } : vehicle);
      const next = await api.dispatch(state, confirmed, [focusedTask], index);
      setBoard((existing) => applyDispatch({ ...existing, vehicles: confirmed }, next, confirmed));
      await refreshRun(run.run_id);
      const assignment = next.result.assignments.find(matchesActive);
      if (assignment?.outcome === 'unreachable') setError('当前路网不可达。可调整道路状态后再次重规划。');
      else setNotice('任务路线已更新。');
    }, true);
  }

  const taskResults = Object.entries(results);
  const eventById = new Map(events.map((event) => [event.event_id, event]));
  const mapResults = taskResults.filter(([id]) => eventById.get(id)?.status !== 'completed');
  const currentRoutes = mapResults.flatMap(([, result]) =>
    result.assignment && remainsPassable(result.assignment) ? [result.assignment] : emptyAssignments);
  const previousRoutes = mapResults.flatMap(([, result]) => {
    const route = remainsPassable(result.assignment) ? result.previous?.assignment : result.assignment;
    return route ? [route] : emptyAssignments;
  });
  const pending = events.filter((event) => event.status === 'pending');
  const fixtureTasks = examples?.events ?? [];
  const mapState = isPreviewing ? preview : run;
  const road = mapState?.roads.find((item) => item.road_id === roadId);
  const sipailou = isSipailou(graph);
  const risks = new Map(mapState?.buildings.map((state) => [state.building_id, state.risk_level]));
  const riskRows = buildings.map(({ building_id, name }) => ({
    id: building_id, name, risk: risks.get(building_id) ?? 'unknown',
  })).sort((a, b) => riskOrder[a.risk] - riskOrder[b.risk]);
  const assessed = riskRows.filter(({ risk }) => risk !== 'unknown').length;
  const restricted = sipailou && !isPreviewing
    ? run?.roads.filter((r) => r.status === 'closed' && r.source === 'baseline').length : 0;
  const showPoints = !run || showExercise;
  const canReplan = Boolean(run && active && activeNode && focusedResult && !needsSync &&
    focusedResult.version < run.state_version);

  return (
    <>
      <header className="topbar">
        <div className="identity">
          <a className="brand" href={import.meta.env.BASE_URL} aria-label="CITYRESCUE 工作台首页">CITY<span>RESCUE</span></a>
          <h1>校园应急调度</h1>
        </div>
        <div className="top-meta">
          <span className="run-state" data-running={Boolean(run && !needsSync)}>
            {needsSync ? '等待同步路网' : run ? `演练进行中 · 第 ${run.time_min} 分钟 · 路网 v${run.state_version}` : '演练未启动'}
          </span>
        </div>
      </header>
        <main className="workspace" data-campus={graph?.campus.campus_id}>
          <section className="map-panel" aria-labelledby="map-title">
            <div className="map-heading">
              <div>
                <div className="campus-title">
                  <h2 id="map-title">{graph?.campus.name ?? (exerciseMode ? '东南大学九龙湖校区' : '校园地图')}</h2>
                  {graph && <span className="muted">{graph.campus.campus_id}
                    {sipailou && /OpenStreetMap/i.test(graph.campus.data_source) && ' · OpenStreetMap 路网与建筑'}
                  </span>}
                </div>
                {graph && (sipailou ? <p>
                  <strong>模拟演练</strong> · 灾情、车辆、任务及 ETA 均为模拟
                  {!graph.campus.verified && ' · 校园资料未经现场核验'}
                </p> : <p>{originNames[graph.campus.data_origin]}</p>)}
              </div>
              {run && <label className="checkbox layer-switch"><input type="checkbox" checked={showExercise} disabled={isPreviewing}
                onChange={(event) => setShowExercise(event.target.checked)} />{exerciseMode ? '显示演练图层' : '显示运行图层'}</label>}
            </div>
            <ReferenceMap graph={graph} buildings={buildings} graphUnavailable={graphResource.status === 'error'}
              exercise={graph && ((run && showExercise) || !exerciseMode) ? {
              graph, buildings, run: showExercise ? mapState : null,
              vehicles: !showPoints ? [] : run ? vehicles : examples?.vehicles ?? [],
              events: showPoints ? (run ? events : fixtureTasks).filter((event) => event.status !== 'completed') : [],
              current: needsSync || !showExercise || isPreviewing ? emptyAssignments : currentRoutes,
              previous: !showExercise || isPreviewing ? emptyAssignments : needsSync ? [...previousRoutes, ...currentRoutes] : previousRoutes,
              focusedTaskId: focusedId, focusedVehicleId: focusedResult?.assignment?.vehicle_id,
              roadId, nodeId, onRoad: setRoadId, onNode: setNodeId, onTask: focusTask,
            } : null} />
            {((run && showExercise) || (sipailou && !run)) && <div className="legend" aria-label="演练图例">
              {run && mapState ? <>
                <span><i className="key open" />正常</span>
                <span><i className="key caution" />警戒</span>
                <span><i className="key closed" />封闭</span>
                {!!restricted && <span><i className="key restricted" />权限限行 {restricted} 段</span>}
                {sipailou && (['high', 'medium', 'low'] as const).map((risk) =>
                  riskRows.some((row) => row.risk === risk) && <span key={risk}>
                    <i className="key building" style={{ backgroundColor: riskColors[risk] }} />{riskNames[risk]}建筑
                  </span>)}
              </> : <span><i className="key unknown" />路况未加载</span>}
              <span><i className="key vehicle" />救援车辆</span>
              <span><i className="key event" />求救点</span>
              {run && !isPreviewing && <>
                <span><i className="key current" />当前路线</span>
                <span><i className="key previous" />旧路线</span>
              </>}
            </div>}
            {(!sipailou || !run || !showExercise || isPreviewing) && <div className="map-context" data-preview={isPreviewing}>
              <span>{exerciseMode ? 'OpenStreetMap 校园地理' : sipailou ? '四牌楼校园路网' : '校园空间与设施'}</span>
              <span>{isPreviewing ? `历史预览 · 第 ${previewTime} 分钟`
                : !run ? '启动情景后查看灾害状态' : showExercise ? '灾害快照与调度结果' : '运行图层已隐藏'}</span>
            </div>}
            {!exerciseMode && run?.scenario?.hazard_type === 'flood' && <section className="timeline" aria-labelledby="timeline-title">
              <div className="timeline-header">
                <h2 id="timeline-title">洪涝时间轴</h2>
                <span className="muted">当前生效 · 第 {run.time_min} 分钟 · 路网 v{run.state_version}</span>
              </div>
              {timeline?.times_min.length ? <div className="timeline-frames" role="group" aria-label="洪涝时间片">
                {timeline.times_min.map((time) => <button type="button" key={time}
                  aria-pressed={(previewTime ?? run.time_min) === time}
                  aria-current={run.time_min === time ? 'time' : undefined}
                  disabled={busy || needsSync} onClick={() => selectTime(time)}>
                  {time} 分钟
                </button>)}
              </div> : <p className="muted">当前运行没有可查看的洪涝时间片。</p>}
              {previewTime !== null && <div className="timeline-preview">
                <p className="muted" role="status">{previewError || (preview
                  ? '正在查看仿真记录。预览不含权限限行和人工封路，调度使用生效时间片。'
                  : '正在加载时间片…')}</p>
                <div className="timeline-actions">
                  <button type="button" onClick={clearPreview} disabled={busy}>返回当前</button>
                  <button type="button" className="primary" onClick={activateTime}
                    disabled={busy || needsSync || !preview}>设为当前时间片</button>
                </div>
              </div>}
            </section>}
            {run &&
            <section className="results" aria-labelledby="result-title">
              <div className="result-header">
                <h2 id="result-title">调度结果</h2>
                {run && <div><span>当前路网 v{run.state_version}</span> · <span>历史 {dispatchHistory.length} 次</span></div>}
              </div>
              {dispatchHistory.length > 0 && <details className="history">
                <summary>查看调度历史</summary>
                <ol className="task-list">
                  {dispatchHistory.map(({ result: record, unassigned_reasons }, index) => <li key={index}>
                    <span>#{index + 1} · 路网 v{record.state_version}</span>
                    <span>{record.assignments.map((item) => item.event_id + ' / ' + item.vehicle_id +
                      (item.outcome === 'unreachable' ? '（不可达）' : '')).join('，') || '无车辆分配'}
                    {record.unassigned_events.length > 0 && ' · 未分配 ' + record.unassigned_events.map((id) => unassigned_reasons?.[id] ? id + '（' + unassigned_reasons[id] + '）' : id).join('，')}</span>
                    {!exerciseMode && <button type="button" className="result-focus" aria-expanded={explanationIndex === index}
                      onClick={() => setExplanationIndex(explanationIndex === index ? null : index)}>查看解释</button>}
                    {!exerciseMode && explanationIndex === index && <DispatchExplanation
                      key={run.run_id + ':' + index} runId={run.run_id} index={index} version={record.state_version} />}
                  </li>)}
                </ol>
              </details>}
              {taskResults.length === 0 && <p className="muted">完成首次调度后，这里会显示车辆分配、路线和 ETA。</p>}
              {taskResults.map(([id, { assignment, startNode, previous: old, version, unassignedReason }]) => {
                const task = eventById.get(id);
                const stale = needsSync || version !== run?.state_version;
                const versionLabel = exerciseMode || needsSync
                  ? `路网 v${version} 的结果已过期` : `路网 v${version} 的历史结果`;
                const versionNote = stale ? ` · ${versionLabel}` : '';
                if (!assignment) return <p className="unassigned" key={id}>
                  未分配：{id} · {unassignedReason ? unassignedLabels[unassignedReason] ?? '调度模块返回未识别原因' : '调度模块未提供原因'}
                  {unassignedReason && <small>（{unassignedReason}）</small>}{versionNote}
                </p>;
                const blockedRoads = (task?.status === 'assigned' || task?.status === 'in_progress')
                  ? assignment.road_ids.filter((road) => roadStates.get(road) === 'closed') : [];
                return <article className={`result${focusedId === id ? ' selected' : ''}`} key={id}>
                  <div>
                    <button type="button" className="result-focus" aria-pressed={focusedId === id}
                      onClick={() => focusTask(focusedId === id ? null : id)}>
                      {assignment.event_id} · {assignment.vehicle_id}
                    </button>
                    {task && <span className="task-state">{taskStatus[task.status]}</span>}
                    {startNode && task && <p className="muted">起点 {startNode} → 求救点 {task.node_id}</p>}
                    <p>{assignment.outcome === 'unreachable' ? routeReason(assignment.reason)
                      : assignment.road_ids.length ? `路线共 ${assignment.road_ids.length} 段` : '车辆已在求救节点'}</p>
                    {old && <p className="muted">旧路线 v{old.version}{old.startNode ? ` · 起点 ${old.startNode}` : ''}
                      {' · '}{old.assignment.road_ids.length} 段 · {eta(old.assignment.eta_min)}</p>}
                    {!needsSync && remainsPassable(assignment) && task?.status !== 'completed' && assignment.road_ids.length > 0 && <label className="route-picker">
                      查看路线上的路段
                      <select value={assignment.road_ids.includes(roadId) ? roadId : ''}
                        onChange={(event) => {
                          if (event.target.value) {
                            focusTask(id);
                            setRoadId(event.target.value);
                          }
                        }}>
                        <option value="" disabled>选择路段</option>
                        {assignment.road_ids.map((routeId, index) => <option key={routeId} value={routeId}>
                          {index + 1}. {routeId}
                        </option>)}
                      </select>
                    </label>}
                    {stale && <p className="muted">{versionLabel}</p>}
                    {!needsSync && !isPreviewing && blockedRoads.length > 0 && <p className="route-blocked">
                      路线受阻 · {blockedRoads.join('、')}
                    </p>}
                    {stale && !needsSync && !isPreviewing && remainsPassable(assignment) && <p className="muted">原路线仍可通行</p>}
                  </div>
                  <div className="result-action">
                    <strong>{eta(assignment.eta_min)}</strong>
                    {!isPreviewing && blockedRoads.length > 0 && focusedId !== id && <button type="button"
                      disabled={actionsDisabled} onClick={() => focusTask(id)}>选中受阻任务</button>}
                    {task?.status === 'assigned' && <button type="button" disabled={actionsDisabled || !remainsPassable(assignment)}
                      onClick={() => changeTask(id, 'in_progress')}>开始执行</button>}
                    {task?.status === 'in_progress' && <button type="button" disabled={actionsDisabled || !remainsPassable(assignment)}
                      onClick={() => changeTask(id, 'completed')}>标记完成</button>}
                  </div>
                </article>;
              })}
            </section>
            }
          </section>
          <aside className="controls" aria-label="调度操作" aria-busy={busy}>
            <header className="controls-heading">
              <h2>演练控制</h2>
              <p>{sipailou && graph
                ? `${graph.nodes.length.toLocaleString('zh-CN')} 个节点 · ${graph.roads.length} 段道路${buildingsResource.status === 'ready' ? ' · ' + buildings.length + ' 栋建筑' : ''}`
                : run ? '管理任务、道路和车辆' : '演练沿校区道路进行'}</p>
            </header>
            {!graph ? (
              <section className="connection-status">
                <CampusResourceStatus resource={graphResource} label="校园路网" retryLabel="重试校园路网" />
              </section>
            ) : <>
            <section>
              <h2>灾害情景</h2>
              <CampusResourceStatus resource={scenariosResource} label="灾害情景" retryLabel="重试灾害情景" />
              {scenariosResource.status === 'ready' && (scenarios.length > 0 ? <div className="row">
                <select aria-label="灾害情景" value={scenarioId} disabled={busy} onChange={(event) => setSelectedScenario(event.target.value)}>
                  {scenarios.map((scenario) => <option key={scenario.scenario_id} value={scenario.scenario_id}>
                    {scenario.hazard_type === 'flood' ? '洪涝' : '地震'} · {scenario.scenario_id}
                  </option>)}
                </select>
                <button type="button" className={!runId ? 'primary' : ''} onClick={() => runId && events.length
                  ? setConfirmStart(true) : void startRun()} disabled={busy || !draftChecked || !scenarioId}>
                  {runId ? '启动新情景' : '启动情景'}
                </button>
              </div> : <p className="muted">当前校区没有可启动的灾害情景。</p>)}
              {run && <p className="muted">{run.scenario_id} · {run.mode === 'fixture_replay' ? '固定情景回放' : '仿真'} · {originNames[run.data_origin]}</p>}
              {confirmStart && <div className="feedback">
                <p>启动新情景会清除当前标签页中的任务和路线。</p>
                <div className="row equal">
                  <button type="button" onClick={startRun} disabled={busy || !scenarioId}>确认启动</button>
                  <button type="button" onClick={() => setConfirmStart(false)} disabled={busy}>保留当前情景</button>
                </div>
              </div>}
              {runId && <button type="button" className="link-button" onClick={syncRun} disabled={busy}>重新同步当前运行</button>}
              {needsSync && <p className="muted">路网状态待同步。同步后可继续操作；若后端已重启，可启动新情景。</p>}
            </section>
            {!run && exerciseMode && <section className="reference-key" aria-label="真实地图图例">
              <h2>地图图例</h2>
              <ul>
                <li><i className="map-swatch street" />道路</li>
                <li><i className="map-swatch building" />建筑</li>
                <li><i className="map-swatch water" />水体</li>
                <li><i className="map-swatch green" />绿地与运动场</li>
              </ul>
              <a href="https://www.openstreetmap.org/way/171389014" target="_blank" rel="noreferrer">查看 OpenStreetMap 原图</a>
            </section>}
            {!exerciseMode && <section className="building-risk">
              <div className="result-header">
                <h2>建筑风险</h2>
                {riskRows.length > 0 && <span>已评估 {assessed} / {riskRows.length}</span>}
              </div>
              <CampusResourceStatus resource={buildingsResource} label="建筑数据" retryLabel="重试建筑数据" />
              {buildingsResource.status === 'ready' && (riskRows.length > 0
                ? <ul className="risk-list" aria-label="建筑风险明细" tabIndex={0} key={mapState?.time_min}>
                  {riskRows.map(({ id, name, risk }) => <li key={id} data-risk={risk}>
                    <i style={{ backgroundColor: riskColors[risk] }} />
                    <span>{id} · {riskNames[risk]}</span>
                    {name && name !== '未命名建筑' && <span title={name}>{name}</span>}
                  </li>)}
                </ul> : <p className="muted">当前校区没有建筑轮廓。</p>)}
            </section>}
            {examplesResource.status !== 'ready' && <section aria-label="演练输入">
              <h2>演练车辆与任务</h2>
              <CampusResourceStatus resource={examplesResource} label="演练车辆与任务" retryLabel="重试演练输入" />
            </section>}
            {run && <>
            <section>
              <h2>求救任务</h2>
              <form onSubmit={addEvent}>
                <fieldset disabled={actionsDisabled}>
                  <label className="wide">求救节点
                    <select value={nodeId} onChange={(event) => setNodeId(event.target.value)}>
                      {graph.nodes.map((node) => <option key={node.node_id}>{node.node_id}</option>)}
                    </select>
                  </label>
                  <label>优先级
                    <select value={priority} onChange={(event) => setPriority(Number(event.target.value))}>
                      {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value === 1 ? '1 · 最紧急' : value}</option>)}
                    </select>
                  </label>
                  <label>需求量
                    <input type="number" required min="1" step="1" value={demand || ''}
                      onChange={(event) => setDemand(Number(event.target.value))} />
                  </label>
                  <button type="submit" className="wide">添加求救任务</button>
                </fieldset>
              </form>
              <button type="button" className="link-button" onClick={loadFixture}
                disabled={actionsDisabled || fixtureTasks.every((task) => events.some((event) => event.event_id === task.event_id))}>
                {fixtureTasks.length === 3 ? '载入三项演示任务' : '载入当前校园演练任务'}
              </button>
              {events.length > 0 && <ul className="task-list">
                {events.map((event) => <li key={event.event_id}>
                  <button type="button" className="result-focus" aria-pressed={focusedId === event.event_id}
                    onClick={() => focusTask(focusedId === event.event_id ? null : event.event_id)}>{event.event_id}</button>
                  <span>{event.node_id} · P{event.priority} · 需求 {event.demand} · {taskStatus[event.status]}</span>
                </li>)}
              </ul>}
            </section>
            <section>
              <h2>道路管制</h2>
              <label>路段
                <select value={roadId} disabled={!run || busy || needsSync} onChange={(event) => setRoadId(event.target.value)}>
                  {graph.roads.map((item) => <option key={item.road_id} value={item.road_id}>{item.road_id}</option>)}
                </select>
              </label>
              {graph.roads.find((item) => item.road_id === roadId)?.one_way
                ? <p className="muted">单向 {graph.roads.find((item) => item.road_id === roadId)?.from_node} → {graph.roads.find((item) => item.road_id === roadId)?.to_node}</p>
                : <p className="muted">双向通行</p>}
              {road && <p className={`muted road-status ${road.status}`}>
                {statusNames[road.status]}{!isPreviewing && manualRoads.includes(roadId) ? ' · 人工封路' : ''}
                {sipailou && road.status === 'closed' && road.source === 'baseline' && ' · 演练权限限行'}
                {road.status === 'closed' && road.source === 'hazard' && ' · 灾害封路'}
                {road.depth_m !== null ? ` · 水深 ${road.depth_m} m` : ''}
              </p>}
              <div className="row equal">
                <button type="button" onClick={() => changeRoad(true)} disabled={actionsDisabled || !road || manualRoads.includes(roadId)}>封闭道路</button>
                <button type="button" onClick={() => changeRoad(false)} disabled={actionsDisabled || !manualRoads.includes(roadId)}>撤销人工封路</button>
              </div>
            </section>
            <section>
              <h2>车辆调度</h2>
              {vehicles.length > 0 ? <ul className="task-list">{reserveVehicles(board, run.time_min, unavailable).map((vehicle) =>
                <li key={vehicle.vehicle_id}><strong>{vehicle.vehicle_id}</strong>
                  <span>{vehicle.node_id} · {vehicle.available_at_min > run.time_min ? '不可调度' : '可调度'}</span></li>)}</ul>
                : <p className="muted">当前运行没有已加载的车辆。</p>}
              <label className="checkbox"><input type="checkbox" checked={unavailable} disabled={actionsDisabled || !vehicles.length}
                onChange={(event) => setUnavailable(event.target.checked)} />模拟车辆全部不可用</label>
              {active && <label>{active.vehicle_id} 的确认节点
                <select value={activeNode} onChange={(event) => setActiveNode(event.target.value)} disabled={actionsDisabled}>
                  {graph.nodes.map((node) => <option key={node.node_id}>{node.node_id}</option>)}
                </select>
              </label>}
              <div className="row equal">
                <button type="button" className={!canReplan ? 'primary' : ''} onClick={dispatchPending}
                  disabled={actionsDisabled || pending.length === 0 || !vehicles.length}>调度待处理任务</button>
                {active && <button type="button" className={canReplan ? 'primary' : ''} onClick={replan}
                  disabled={actionsDisabled || !canReplan}>重规划 {active.event_id}</button>}
              </div>
            </section>
            </>}
            {(notice || error || busy) && <div className={error ? 'feedback error' : 'feedback'} role={error ? 'alert' : 'status'}>
              {busy ? '正在请求后端…' : error || notice}
            </div>}
            {sipailou && <section className="source-note" aria-label="数据来源及限制">
              <h2>数据来源及限制</h2>
              <p>{graph.campus.data_source}</p>
              <p>部分建筑高度与车速为估算值，天津路门内侧连接不完整。仅供演练，请勿用于现场导航。</p>
            </section>}
            </>}
          </aside>
        </main>
    </>
  );
}

export default App;

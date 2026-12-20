import { useEffect, useState } from 'react';
import { ApiError, api, type Evidence, type ExplainResult, type RoadStatus } from './api';

const roadStatus: Record<RoadStatus, string> = { open: '正常', caution: '警戒', closed: '封闭' };

// Keep the server's summary verbatim, including whitespace. Only break up the
// long route comparisons visually. Unrecognized prose passes straight through.
function Summary({ text }: { text: string }) {
  return <div className="explanation-summary">{text.split(/(?<=\n)/).map((line, index) =>
    <p key={index}>{line.split(/(?<=[。，])(?=路段状态：|旧路线 |新路线 |原路线当前封闭路段：|ETA 变化 |不可达（)/)
      .map((part, i) => {
        const lead = part.match(/^(任务 [^：\n]+：|路段状态：|旧路线 |新路线 |原路线当前封闭路段：|ETA 变化 [^。]+。|不可达)/)?.[0];
        return <span key={i}>{lead && <strong>{lead}</strong>}{part.slice(lead?.length ?? 0)}</span>;
      })}</p>)}</div>;
}

function readError(error: unknown, subject: string) {
  return error instanceof ApiError && error.status === 404
    ? `${subject}不可用，可能是运行已结束或记录不存在。`
    : `无法读取${subject}，请重试。`;
}

function EvidenceDetails({ runId, id, title }: { runId: string; id: string; title: string }) {
  const [open, setOpen] = useState(false);
  const [record, setRecord] = useState<Evidence | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open || record || error) return;
    const controller = new AbortController();
    void api.evidence(runId, id, controller.signal).then((item) => {
      if (controller.signal.aborted) return;
      if (item.run_id !== runId || item.evidence_id !== id) throw new ApiError(502, null);
      setRecord(item);
    }).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(readError(caught, '计算证据'));
    });
    return () => controller.abort();
  }, [runId, id, open, record, error]);

  return <details className="evidence" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>{title}{record && ` · v${record.state_version} · 第 ${record.snapshot.time_min} 分钟`}</summary>
    {open && !record && !error && <p className="muted" role="status">正在加载计算证据…</p>}
    {open && error && <p className="explanation-error" role="status">
      {error} <button type="button" onClick={() => setError('')}>重试证据</button>
    </p>}
    {open && record && <>
      <p className="muted evidence-id">{record.evidence_id} · 调度 #{record.dispatch_index + 1}</p>
      <dl className="evidence-data">
        <dt>输入车辆</dt>
        <dd><ul>{record.vehicles.map((vehicle) => <li key={vehicle.vehicle_id}>
          {vehicle.vehicle_id} · {vehicle.node_id} · {vehicle.capability.join('、') || '无能力标签'}
          {' · '}第 {vehicle.available_at_min} 分钟起可用
        </li>)}</ul></dd>
        <dt>输入任务</dt>
        <dd><ul>{record.events.map((task) => <li key={task.event_id}>
          {task.event_id} · {task.node_id} · P{task.priority} · 需求 {task.demand}
        </li>)}</ul></dd>
        <dt>调度结果</dt>
        <dd><ul>
          {record.dispatch.result.assignments.map((item) => <li key={item.event_id}>
            {item.event_id} / {item.vehicle_id} · {item.outcome === 'unreachable' ? '不可达' : item.road_ids.join(' → ') || '已在求救节点'}
            {item.eta_min !== null && ` · ETA ${item.eta_min.toFixed(2)} 分钟`}
          </li>)}
          {record.dispatch.result.unassigned_events.map((id) => <li key={id}>
            {id} · 未分配{record.dispatch.unassigned_reasons?.[id] && `（${record.dispatch.unassigned_reasons[id]}）`}
          </li>)}
        </ul></dd>
      </dl>
      <details className="evidence-roads">
        <summary>计算时的道路状态（{record.snapshot.roads.length} 段）</summary>
        <ul aria-label="计算时的道路状态">{record.snapshot.roads.map((road) => <li key={road.road_id}>
          {road.road_id} · {roadStatus[road.status]}
          {road.depth_m !== null && ` · 水深 ${road.depth_m} m`}
          {road.source && ` · ${road.source}`}
        </li>)}</ul>
      </details>
    </>}
  </details>;
}

export default function DispatchExplanation({ runId, index, version }: {
  runId: string;
  index: number;
  version: number;
}) {
  const [result, setResult] = useState<ExplainResult | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void api.explanation(runId, index, controller.signal).then((explanation) => {
      if (controller.signal.aborted) return;
      if (explanation.run_id !== runId || explanation.state_version !== version) throw new ApiError(502, null);
      setResult(explanation);
    }).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(readError(caught, '调度解释'));
    });
    return () => controller.abort();
  }, [runId, index, version, attempt]);

  return <section className="explanation" aria-label={`调度 #${index + 1} 的解释`}>
    <div className="timeline-header">
      <h3>决策解释 · 调度 #{index + 1}</h3>
      <span className="muted">计算时路网 v{version}</span>
    </div>
    {!result && !error && <p className="muted" role="status">正在读取调度解释…</p>}
    {error && <p className="explanation-error" role="status">
      {error} <button type="button" onClick={() => { setError(''); setAttempt(attempt + 1); }}>重试解释</button>
    </p>}
    {result && <>
      <Summary text={result.summary} />
      {result.limitations.length > 0 && <details className="explanation-limitations">
        <summary>解释范围</summary>
        <ul>{result.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
      </details>}
      {result.evidence_ids.length === 0 && <p className="muted">本次调度没有可查看的计算证据。</p>}
      {result.evidence_ids.map((id, order) => <EvidenceDetails key={id} runId={runId} id={id}
        title={order === 0 ? '本次计算证据' : '原调度证据'} />)}
    </>}
  </section>;
}

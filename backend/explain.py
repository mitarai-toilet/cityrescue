"""Deterministic explanations from the evidence captured at dispatch publication."""


REASONS = {
    'insufficient_vehicles': '本轮可用车辆已分配完',
    'vehicles_unavailable': '当前所有车辆暂不可用',
    'capability_mismatch': '可用车辆不具备任务所需能力',
    'route_unreachable': '适配车辆无法通过当前路网到达任务点',
    'event_not_pending': '任务不处于待处理状态',
}


def _route(assignment):
    return ' → '.join(assignment['road_ids']) or '无路段'


def _eta(assignment):
    eta = assignment['eta_min']
    return '无 ETA' if eta is None else f'ETA {eta:.2f} 分钟'


def explain_dispatch(evidence, previous=None):
    dispatch = evidence['dispatch']
    snapshot = evidence['snapshot']
    assignments = dispatch['result']['assignments']
    is_networkx = dispatch['provider'] == 'networkx_dispatch_v1'
    lines = [f"第 {snapshot['time_min']} 分钟的仿真快照，调度模块 {dispatch['provider']}。"]
    if is_networkx and previous is None:
        lines.append('待处理任务按优先级数值从小到大、同级按任务 ID 排序。'
                     '算法在当时可用且符合能力要求的车辆中比较可达路线代价，同代价按车辆 ID 排序。')
    if previous is not None:
        lines.append(f"沿用历史索引 {previous['dispatch_index']} 中的车辆与任务绑定，"
                     f"根据路网从版本 {previous['state_version']} 到 {evidence['state_version']} 的变化重新计算。")
        before_minute = previous['snapshot']['time_min']
        if before_minute != snapshot['time_min']:
            lines.append(f"灾害时间片从第 {before_minute} 分钟切换到第 {snapshot['time_min']} 分钟。")
    states = {r['road_id']: r for r in snapshot['roads']}
    events = {item['event_id']: item for item in evidence['events']}
    old = {a['event_id']: a for a in previous['dispatch']['result']['assignments']} if previous else {}
    for assignment in assignments:
        event_id = assignment['event_id']
        line = (f"任务 {event_id}（优先级 {events[event_id]['priority']}）与车辆 {assignment['vehicle_id']}："
                f"{_route(assignment)}，{_eta(assignment)}。")
        if assignment['outcome'] == 'unreachable':
            line += f"不可达（outcome=unreachable）：{assignment['reason']}。"
        elif is_networkx:
            roads = [states[road_id] for road_id in assignment['road_ids']]
            conditions = '、'.join(f"{road['road_id']}({road['status']})" for road in roads) or '起终点相同'
            risk = sum(road['risk_penalty_min'] for road in roads)
            line += f"路段状态：{conditions}；风险惩罚合计 {risk:g} 分钟，计入选路代价，ETA 为行驶时间。"
        if event_id in old:
            original = old[event_id]
            excluded = [rid for rid in original['road_ids'] if states[rid]['status'] == 'closed']
            line += f"旧路线 {_route(original)}（{_eta(original)}），新路线 {_route(assignment)}（{_eta(assignment)}）。"
            if excluded:
                sources = evidence.get('closure_sources', {})
                line += '原路线当前封闭路段：' + '、'.join(
                    f"{rid}（{'、'.join(sources.get(rid, [states[rid].get('source', '未知来源')]))}）"
                    for rid in excluded) + '。'
            if original['eta_min'] is not None and assignment['eta_min'] is not None:
                line += f"ETA 变化 {assignment['eta_min'] - original['eta_min']:+.2f} 分钟。"
        lines.append(line)
    reasons = dispatch.get('unassigned_reasons', {})
    for event_id in dispatch['result']['unassigned_events']:
        code = reasons.get(event_id)
        lines.append(f"任务 {event_id} 未分配：{REASONS.get(code, '模块未提供可解释原因')}（{code}）。"
                     if code else f"任务 {event_id} 未分配，模块未提供原因。")
    if evidence.get('access_restrictions'):
        lines.append(f"本次路网按演练权限策略排除 {len(evidence['access_restrictions'])} 条道路。"
                     '证据区分 access（权限限制）、hazard（灾害禁行）和 manual（人工封路）。')
    return {
        'run_id': evidence['run_id'], 'state_version': evidence['state_version'],
        'summary': '\n'.join(lines),
        'evidence_ids': [evidence['evidence_id']] + ([previous['evidence_id']] if previous else []),
        'limitations': ['根据保存的算法输出及输入解释，未保存所有候选路线与车辆的比较轨迹。'
                        if is_networkx else '此模块未提供可验证的选路或候选车辆计算细节。',
                        '仿真时间表示灾害快照的时间，ETA 表示路线行驶分钟。'],
    }

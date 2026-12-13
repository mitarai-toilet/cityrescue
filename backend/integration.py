"""Single dispatch orchestration entry; providers receive isolated snapshots."""

from copy import deepcopy
from functools import partial

from fastapi import HTTPException

from backend.dispatching import validate_inputs, validate_result
from backend.providers import invoke


class IntegrationService:
    def __init__(self, store, spatial_loader, dispatcher):
        self.store = store
        self.spatial_loader = spatial_loader
        self.dispatcher = dispatcher

    def dispatch(self, run_id, version, vehicles, events, *, previous_dispatch_index=None,
                 current_road_by_vehicle=None):
        snapshot = self.store.checked_snapshot(run_id, version)
        spatial = self.spatial_loader()
        validate_inputs(spatial, vehicles, events)
        arguments = (deepcopy(snapshot), deepcopy(spatial), deepcopy(vehicles), deepcopy(events))
        if previous_dispatch_index is None:
            result = invoke(self.dispatcher.dispatch, *arguments)
        else:
            replan = getattr(self.dispatcher, 'replan_active', None)
            if replan is None:
                raise HTTPException(501, detail={'code': 'provider_not_supported'})
            previous = self.store.dispatch_at(run_id, version, previous_dispatch_index)
            if previous['provider'] != self.dispatcher.name:
                raise HTTPException(409, detail={'code': 'dispatch_provider_conflict'})
            if any(event['status'] not in ('assigned', 'in_progress') for event in events):
                raise HTTPException(422, detail={'code': 'replan_requires_active_events'})
            if current_road_by_vehicle:
                if not getattr(self.dispatcher, 'supports_current_road_replan', False):
                    raise HTTPException(501, detail={'code': 'provider_not_supported'})
                replan = partial(replan, current_road_by_vehicle=deepcopy(current_road_by_vehicle))
            result = invoke(replan, *arguments, previous['result'])
        result = deepcopy(result)
        validate_result(result, snapshot, spatial, vehicles, events)
        wrapped = {'provider': self.dispatcher.name, 'result': dict(result)}
        reasons = getattr(result, 'unassigned_reasons', None)
        if reasons is not None:
            if (not isinstance(reasons, dict) or set(reasons) != set(result['unassigned_events'])
                    or any(not isinstance(code, str) or not code for code in reasons.values())):
                raise HTTPException(502, detail={'code': 'invalid_dispatch_provider_result'})
            wrapped['unassigned_reasons'] = reasons
        self.store.record_dispatch(run_id, version, wrapped, {
            'snapshot': snapshot, 'vehicles': vehicles, 'events': events, 'roads': spatial['roads'],
            'previous_dispatch_index': previous_dispatch_index,
        })
        return wrapped

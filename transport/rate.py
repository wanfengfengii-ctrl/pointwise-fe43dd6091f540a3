from rehearsal_http import BusinessError, transaction
from transport.clock import RateCut, reanchor, validate_rate
from transport.read_speed import ReadSpeedPlanStore
from transport.run_store import RunStore


def apply_rate(db, session_id, request_id, target_rate):
    rate = validate_rate(target_rate)
    with transaction(db, write=True):
        store = RunStore(db)
        run = store.load(session_id)
        if run is None:
            raise BusinessError(404, 'unknown_session')
        previous = store.find_cut(session_id, request_id)
        if previous is not None:
            if previous.rate != rate:
                raise BusinessError(409, 'request_conflict')
            return previous
        # 保读承诺单存在期间不得再插入普通变速（拒单不落本库，不形成阻挡）。
        if ReadSpeedPlanStore(db).for_session(session_id):
            raise BusinessError(409, 'read_speed_committed')

        clock = reanchor(run.clock, rate)
        remaining = tuple(edge.at_clock(clock) for edge in store.pending(run))
        cut = RateCut(request_id, clock.walk, clock.anchor_media, rate)
        store.replace_plan(session_id, remaining)
        store.save_progress(session_id, clock, 0)
        store.append_cut(session_id, cut)
        return cut

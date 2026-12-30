"""Local creative decisions. Never authorize a remote connection or a payment."""
from datetime import datetime, timezone
from contextlib import contextmanager

from .storage import child, identifier, lock, read_json, write_json


class Pending(ValueError):
    """The requested production action may not start."""


def _state(history, evidence):
    # A new request or a visual rejection also retires downstream motion approval.
    result = dict(visual='pending', motion='pending')
    for item in history:
        if item['stage'] == 'request':
            result = dict(visual='pending', motion='pending')
        elif item['evidence'] == evidence:
            if item['stage'] == 'visual':
                result['motion'] = 'pending'
            result[item['stage']] = item['decision']
    result['ready'] = all(result[k] == 'approve' for k in ('visual', 'motion'))
    return result


def _transition(history, evidence, stage, decision, note):
    previous = _state(history, evidence)
    if stage == 'motion' and previous['visual'] != 'approve':
        raise Pending('审批顺序错误，请先确认画面')
    if previous[stage] == decision:
        raise Pending('该阶段已记录同一决定')
    if decision == 'reject' and not note.strip():
        raise Pending('退回审批须用 --note 写明原因')
    if len(note) > 2000:
        raise ValueError('评语最多 2000 字')
    return history + [dict(stage=stage, decision=decision, note=note.strip(), evidence=evidence,
                           at=datetime.now(timezone.utc).isoformat())]


def rehearse(evidence):
    """Exercise the real transition logic in memory only."""
    history = []
    cases = {'before': _state(history, evidence)['ready']}
    try:
        _transition(history, evidence, 'motion', 'approve', '')
    except Pending:
        cases['out_of_order'] = False
    history = _transition(history, evidence, 'visual', 'approve', '')
    cases['visual_only'] = _state(history, evidence)['ready']
    history = _transition(history, evidence, 'motion', 'approve', '')
    cases['both'] = _state(history, evidence)['ready']
    cases['changed_evidence'] = _state(history, 'changed')['ready']
    history = _transition(history, evidence, 'visual', 'reject', '演练')
    cases['after_rejection'] = _state(history, evidence)['ready']
    if cases != dict(before=False, out_of_order=False, visual_only=False, both=True,
                     changed_evidence=False, after_rejection=False):
        raise RuntimeError('审批演练不符合预期')
    return cases


def _read(run):
    path = child(run, 'decisions', 'history.json')
    return read_json(path) if path.exists() else {}


def _save(run, data):
    if len(str(data).encode()) > 1024*1024:
        raise ValueError('审批记录过大，请另建运行')
    write_json(child(run, 'decisions', 'history.json'), data)


def activate(run, name, evidence):
    directory = child(run, 'decisions')
    directory.mkdir(exist_ok=True)
    with lock(directory):
        history = _read(run).get('history', [])
        history.append(dict(stage='request', name=name, evidence=evidence,
                            at=datetime.now(timezone.utc).isoformat()))
        _save(run, dict(name=name, evidence=evidence, history=history))


def _validate(run, record):
    from . import preview
    try:
        name = identifier(record['name'], 64)
        film = preview.verify_draft(run, name)
        if record['evidence'] != film['evidence']:
            raise ValueError('预览版本不匹配')
        return _state(record['history'], film['evidence'])
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        raise Pending(f'审批证据已变化或不完整，请重新预览。{exc}') from exc


def require(run, p):
    if p.get('require_look'):
        from . import look
        look.require(run, p)
    if not p.get('require_approval'):
        return
    record = _read(run)
    if not record:
        raise Pending('尚无审批记录，请先生成 --draft 动态预览')
    state = _validate(run, record)
    if not state['ready']:
        raise Pending('正式渲染前需通过画面和动作两项审批，请用 approval 查看')
    ensure_current(run, record)
    return record


def ensure_current(run, record):
    if record is not None and _read(run) != record:
        raise Pending('审批已撤回或版本变化，请重新查看')


@contextmanager
def hold(run, record):
    """Serialize the final atomic publication with approval changes, not long renders."""
    if record is None:
        yield
        return
    with lock(child(run, 'decisions')):
        ensure_current(run, record)
        yield


def _summary(run, record, state):
    from .review import _fingerprint
    token = _fingerprint(record)
    stage = 'visual' if state['visual'] != 'approve' else 'motion'
    command = f'python3 -m bvl approval {run.name} --stage {stage} --token {token}'
    page = child(run.parent, 'previews', record['name'], 'index.html')
    return dict(state, run=run.name, required=True, preview=record['name'], page=str(page),
                token=token, evidence=record['evidence'], last=record['history'][-1],
                approve=None if state['ready'] else command+' --decision approve',
                reject=command+' --decision reject --note "填写具体帧和原因"')


def command(run, p, args):
    changes = bool(args.stage or args.decision or args.token or args.note)
    required = p.get('require_approval', False)
    if not required or not _read(run):
        if changes:
            raise Pending('审批未启用或尚未提交预览')
        return dict(run=run.name, required=required, ready=False,
                    status='needs_preview' if required else 'not_required')
    if not changes:
        record = _read(run)
        return _summary(run, record, _validate(run, record))
    if not (args.stage and args.decision and args.token):
        raise Pending('审批必须同时给出 --stage、--decision 和当次 --token')
    # Independent from the render lock so a decision can be withdrawn while
    # a worker is busy. A new export must check again after collecting.
    with lock(child(run, 'decisions')):
        record = _read(run)
        state = _validate(run, record)
        if args.token != _summary(run, record, state)['token']:
            raise Pending('审批版本已过期，请重新查看')
        record['history'] = _transition(record['history'], record['evidence'], args.stage,
                                        args.decision, args.note)
        _save(run, record)
        return _summary(run, record, _state(record['history'], record['evidence']))

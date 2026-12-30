"""Reference-based, independent review for real Blender trial frames, before sign-off."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import landmarks, project
from .critique_page import build_page
from .review import _fingerprint
from .storage import child, copy_checked, digest, identifier, lock, plain, read_json, write_json


def register(commands):
    parser = commands.add_parser('critique', help='参考测量、独立审图与新版本复查')
    parser.add_argument('name')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--analyze', type=Path, help='在建模前冻结参考图与构图测量点')
    group.add_argument('--plan', type=Path, help='使用参考和实渲清单启动独立审图')
    group.add_argument('--submit', type=Path, help='提交独立评语并生成逐镜返修单')
    group.add_argument('--candidate', type=Path, help='登记返修后的新工程和同帧试渲')
    group.add_argument('--check', action='store_true', help='校验文件与回执，重新测量每轮')


def _keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError('字段或镜头不匹配，预期 ' + ', '.join(sorted(keys)))


def _local(folder, value, suffix):
    project.text(value, '本地证据路径')
    path = plain(folder / value).absolute()
    if path.suffix.lower() != suffix or not path.is_file():
        raise ValueError(f'需要已有的 {suffix} 文件')
    return str(path.resolve(strict=True))


def _inputs(file, previous, reference_only=False):
    data = read_json(file)
    if not previous:
        _keys(data, ('title','stage','builder','shots'))
        project.text(data['title'], '标题')
        identifier(data['builder'], 80)
        if data['stage'] not in ('model', 'surface', 'light'):
            raise ValueError('检查阶段无效')
        if not isinstance(data['shots'], dict) or not data['shots']:
            raise ValueError('缺少参考镜头')
        seen = set()
        for key, shot in data['shots'].items():
            identifier(key)
            fields = ('name','goal','shot','frame','reference','anchors')
            _keys(shot, fields if reference_only else fields + ('source','render'))
            for field in ('name','goal'):
                project.text(shot[field], field)
            mark = identifier(shot['shot'],80), project.integer(shot['frame'],'帧号',1,9999)
            if mark in seen:
                raise ValueError('镜头和帧号组合重复')
            seen.add(mark)
            landmarks.validate(shot['anchors'])
            shot['reference'] = _local(file.parent, shot['reference'], '.png')
    else:
        _keys(data, ('based_on','shots'))
        spec, decision = previous[-1]
        if data['based_on'] != _fingerprint(decision):
            raise ValueError('返修单已变化或版本错误')
        _keys(data['shots'], spec['shots'])
        for key, update in data['shots'].items():
            _keys(update, ('source','render','change'))
            project.text(update['change'],'逐镜实际改动或保持原因')
            data['shots'][key] = dict(spec['shots'][key], **update)
        data = dict(spec, **data)
    if reference_only:
        return data
    for shot in data['shots'].values():
        for field, ext in [('render','.png'),('source','.blend')]:
            shot[field] = _local(file.parent, shot[field], ext)
    return data


def _targets(spec):
    # Only the references, shot identities and criteria are fixed before modelling.
    shots = {}
    for key, s in spec['shots'].items():
        shot = {k:s[k] for k in ('name','goal','shot','frame','reference','anchors')}
        path = Path(shot['reference'])
        shot['reference_sha'] = digest(path)
        shot['positions'] = landmarks.reference(path, shot['anchors'])
        shots[key] = shot
    return dict(stage=spec['stage'],title=spec['title'],builder=spec['builder'],shots=shots)


def _seal(spec, hashes):
    sources = {}
    references = set()
    for shot in spec['shots'].values():
        for field in ('reference','render','source'):
            path = shot[field]
            if path not in hashes:
                hashes[path] = digest(Path(path))
            shot[field+'_sha'] = hashes[path]
        references.add(shot['reference_sha'])
        if sources.setdefault(shot['shot'],shot['source_sha']) != shot['source_sha']:
            raise ValueError('同一镜头的多个帧须来自同一工程')
    if len({s['render'] for s in spec['shots'].values()}) != len(spec['shots']):
        raise ValueError('不同帧不能重复引用同一张试帧')
    if any(s['render_sha'] in references for s in spec['shots'].values()):
        raise ValueError('参考图不能代替试帧')
    return _fingerprint(spec)


def _packet(spec, evidence):
    brief = dict(stage=spec['stage'], shots={})
    card = dict(evidence=evidence, reviewer='', shots={})
    for k, shot in spec['shots'].items():
        brief['shots'][k] = dict(frame=shot['frame'], goal=shot['goal'],
                                 reference=f'{k}-reference.png', render=f'{k}-render.png')
        card['shots'][k] = dict(observation='', issues=[])
    return brief, card


def _measure(spec):
    metrics = {}
    for k, s in spec['shots'].items():
        metrics[k] = landmarks.measure(Path(s['reference']), Path(s['render']), s['anchors'])
        for m in metrics[k]:
            if m['reference'] is None:
                raise ValueError(f"参考图 {k} 的 {m['id']} 无明确边缘，请重选测量点")
    return metrics


def _prepare(folder, file, previous, hashes, excluded=()):
    spec = _inputs(file, previous)
    if excluded:
        spec['previous_reviewers'] = list(excluded)
    targets = child(folder.parent, 'reference.json')
    if targets.exists():
        if read_json(targets) != _targets(spec):
            raise ValueError('与建模前的参考分析不符，请检查参考图和测量条件')
        spec['reference_pack'] = digest(targets)
    evidence = _seal(spec, hashes)
    if previous:
        old_images = {s['render_sha'] for old,_ in previous for s in old['shots'].values()}
        for k, row in previous[-1][1]['shots'].items():
            if row['tasks']:
                new = spec['shots'][k]
                if new['render_sha'] in old_images or any(
                        new['source_sha'] == old['shots'][k]['source_sha'] for old,_ in previous):
                    raise ValueError(f'{k} 有待修项，需要新的工程与试帧')
    brief, card = _packet(spec, evidence)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        dest = Path(tmp)
        packet = dest/'blind'
        packet.mkdir()
        for k, s in spec['shots'].items():
            for field in ('reference','render'):
                copy_checked(Path(s[field]), packet/brief['shots'][k][field], s[field+'_sha'])
        write_json(packet/'brief.json', brief)
        write_json(packet/'card.json', card)
        write_json(dest/'spec.json', spec)
        write_json(dest/'metrics.json', _measure(spec))
        write_json(dest/'proof.json', dict(evidence=evidence, metrics=digest(dest/'metrics.json')))
        dest.rename(folder)


def _load(folder, hashes, remeasure):
    spec = read_json(child(folder,'spec.json'))
    evidence = _seal(spec, hashes)
    frozen = child(folder.parent, 'reference.json')
    if (digest(frozen) if frozen.exists() else None) != spec.get('reference_pack'):
        raise ValueError('建模前的参考分析发生变化')
    path = child(folder, 'metrics.json')
    if read_json(child(folder,'proof.json')) != dict(evidence=evidence,metrics=digest(path)):
        raise ValueError('参考、试帧、工程或测量依据有变化')
    brief, card = _packet(spec,evidence)
    packet = child(folder,'blind')
    if read_json(child(packet,'brief.json')) != brief or read_json(child(packet,'card.json')) != card:
        raise ValueError('独立审图包已改变，请另存评语')
    for k, s in spec['shots'].items():
        for field in ('reference','render'):
            if digest(child(packet,brief['shots'][k][field])) != s[field+'_sha']:
                raise ValueError('独立审图图片与来源不符')
    metrics = read_json(path)
    if remeasure and _measure(spec) != metrics:
        raise ValueError('复测结果不同，请核对工具和输入')
    return spec, evidence, metrics


def _crosscheck(raw, observed):
    """A human estimate can invalidate an edge, never turn a miss into a pass."""
    if not isinstance(observed,dict) or not set(observed) <= {m['id'] for m in raw}:
        raise ValueError('目视位置须使用本镜已有的测量点')
    result = []
    for m in raw:
        if m['id'] in observed:
            pos = observed[m['id']]
            if type(pos) not in (int,float) or not 0 <= pos <= 1:
                raise ValueError('独立观察位置须为整幅画面 0 至 1 的比例')
            m = dict(m,observed=pos)
            if m['actual'] is not None and abs(pos-m['actual']) > m['tolerance'] + 1e-12:
                m.update(raw_actual=m['actual'],actual=None,delta=None,status='uncertain')
        result.append(m)
    return result


def _decision(spec, evidence, metrics, card, previous):
    _keys(card, ('evidence','reviewer','shots'))
    reviewer = identifier(card['reviewer'], 80)
    if (reviewer == spec['builder'] or reviewer in spec.get('previous_reviewers', ())
            or any(reviewer == d['reviewer'] for _, d in previous)):
        raise ValueError('请由未参与建模及之前评审的独立审图者提交')
    if card['evidence'] != evidence:
        raise ValueError('评语不属于本轮审图包')
    _keys(card['shots'],spec['shots'])
    shots, notes = {}, set()
    for k, item in card['shots'].items():
        fields = ('observation','issues')
        _keys(item, fields+('observed',) if isinstance(item,dict) and 'observed' in item else fields)
        project.text(item['observation'],'审图观察')
        note = ''.join(item['observation'].split())
        if len(note) < 8 or note in notes:
            raise ValueError('需要每帧独有的具体观察')
        notes.add(note)
        tasks = []
        checked = _crosscheck(metrics[k],item.get('observed',{}))
        for m in checked:
            if m['status'] == 'ok':
                continue
            axis = m['axis']
            message = '边缘不明确，需复核目标或补诊断角度'
            if 'raw_actual' in m:
                message = f"检测位置 {m['raw_actual']:.1%} 与独立观察 {m['observed']:.1%} 不一致，先复核目标，暂停按数值修正"
            if m['status'] == 'drift':
                message = f"沿 {axis} 调整画面位置 {-100*m['delta']:+.2f} 个百分点，目标 {m['reference']:.2%}"
            tasks.append(dict(region=m['id'], problem=m['status'], fix=message, severity='measure'))
        if not isinstance(item['issues'],list) or len(item['issues']) > 5:
            raise ValueError('每镜最多列五个主要问题')
        for issue in item['issues']:
            _keys(issue,('region','problem','fix','severity'))
            for field in ('region','problem','fix'):
                project.text(issue[field],field)
            if issue['severity'] not in ('blocker','major','minor'):
                raise ValueError('请选择 blocker、major 或 minor')
            tasks.append(issue)
        shots[k] = dict(frame=spec['shots'][k]['frame'], observation=item['observation'],
                        metrics=checked, tasks=tasks)
    state = 'revise' if any(row['tasks'] for row in shots.values()) else 'matched'
    return dict(state=state, evidence=evidence, reviewer=reviewer, shots=shots)


def _page(folder, previous, spec, decision):
    first, initial = previous[0]
    rows = []
    for k, s in spec['shots'].items():
        a, b = initial['shots'][k], decision['shots'][k]
        def notes(row):
            return [row['observation']] + [t['region']+' · '+t['problem'] for t in row['tasks']
                                            if t['severity'] != 'measure'] + [
                        t['region']+' · '+t['fix'] for t in row['tasks'] if t['problem']=='uncertain']
        rows.append(dict(id=k,name=s['name'],frame=s['frame'],reference=s['reference'],
                         before=first['shots'][k]['render'], after=s['render'],
                         before_metrics=a['metrics'], after_metrics=b['metrics'],
                         issues=notes(a), fixes=[v['shots'][k]['change'] for v,_ in previous[1:]+[(spec,decision)]],
                         review=notes(b)))
    return build_page(folder, spec['title'], rows)


def _status(root, *, plan=None, submit=None, candidate=None, check=False, excluded=()):
    from .reference_gate import attached
    bound = attached(root.name)
    if bound and candidate:
        raise ValueError('本关审图随工程冻结，请另建新版本并从白模开始')
    previous, hashes = [], {}
    if plan and child(root,'01').exists():
        raise FileExistsError('该审图名称已使用')
    while True:
        n = len(previous)+1
        folder = child(root,f'{n:02}')
        if not folder.exists():
            file = candidate if previous else plan
            if not file:
                raise ValueError('先用 --plan 登记参考与试帧')
            _prepare(folder, file, previous, hashes, excluded)
            candidate = None
        spec, evidence, metrics = _load(folder, hashes, check)
        if previous and spec.get('based_on') != _fingerprint(previous[-1][1]):
            raise ValueError('返修版本链不符')
        signed = child(folder,'decision')
        if not signed.exists():
            if candidate:
                raise ValueError('先完成本轮独立看图')
            if not submit:
                return dict(state='review', round=n, packet=str(folder/'blind'),
                            next='只向独立审图者提供 blind 文件夹，另存 card 后 --submit'), spec
            card = read_json(submit)
            decision = _decision(spec,evidence,metrics,card,previous)
            with TemporaryDirectory(dir=folder) as tmp:
                work = Path(tmp)
                write_json(work/'card.json',card)
                write_json(work/'repairs.json',decision)
                if previous:
                    (work/'index.html').write_text(_page(signed,previous,spec,decision),encoding='utf8')
                write_json(work/'receipt.json',{p.name:digest(p) for p in work.iterdir()})
                work.rename(signed)
            submit = None
        fields = ['card.json','repairs.json'] + (['index.html'] if previous else [])
        if read_json(child(signed,'receipt.json')) != {f:digest(child(signed,f)) for f in fields}:
            raise ValueError('评语、返修单或对照页回执不符')
        card = read_json(child(signed,'card.json'))
        decision = _decision(spec,evidence,metrics,card,previous)
        if read_json(child(signed,'repairs.json')) != decision:
            raise ValueError('返修结论与本轮证据不符')
        result = dict(state=decision['state'],round=n,repairs=str(signed/'repairs.json'),
                      based_on=_fingerprint(decision))
        if result['state'] == 'revise' and bound:
            result['next'] = '按本关返修单修改源工程，使用新版本重新登记'
        elif result['state'] == 'revise':
            template = child(folder,'candidate-template.json')
            blank = dict(based_on=result['based_on'],shots={
                k:dict(source='',render='',change='') for k in spec['shots']})
            if not template.exists():
                write_json(template,blank)
            if read_json(template) != blank:
                raise ValueError('候选模板已改变，填写时须另存')
            result['template'] = str(template)
        if previous:
            result['page'] = str(signed/'index.html')
        if candidate or child(root,f'{n+1:02}').exists():
            if result['state'] != 'revise':
                raise ValueError('本组无待修项')
            previous.append((spec,decision))
            continue
        if submit:
            raise ValueError('本轮已评，不能改分')
        return result, spec


def command(runs, args):
    root = child(runs,'critiques',identifier(args.name,64))
    if args.plan or args.analyze:
        root.mkdir(exist_ok=True,parents=True)
    with lock(root):
        if args.analyze:
            path = child(root,'reference.json')
            if path.exists() or child(root,'01').exists():
                raise FileExistsError('分析已有版本，请勿重复登记')
            targets = _targets(_inputs(args.analyze, [], reference_only=True))
            write_json(path, targets)
            return targets
        result, _ = _status(root,plan=args.plan,submit=args.submit,candidate=args.candidate,check=args.check)
        return result


def require_review(runs, name, stage, frames, sources):
    """Bind selected reference frames to this gate without replacing full shot grading."""
    root = child(runs,'critiques',identifier(name,64))
    with lock(root):
        result, spec = _status(root, check=True)
    if result['state'] != 'matched' or spec['stage'] != stage:
        raise ValueError('独立审图未完成、仍有待修项或关卡不符')
    seen = set()
    for s in spec['shots'].values():
        k, n = s['shot'], s['frame']
        if k not in sources or n not in frames.get(k,{}) or digest(frames[k][n]) != s['render_sha']:
            raise ValueError('审图试帧与当前关卡不符')
        if k not in seen and digest(sources[k]) != s['source_sha']:
            raise ValueError('审图工程与当前关卡不符')
        seen.add(k)
    if seen != set(frames):
        raise ValueError('每镜至少需要一个独立审图帧')
    return result['based_on']

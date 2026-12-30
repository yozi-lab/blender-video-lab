"""Cross-stage checks for two previously delivered films and an A/A control."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from . import comparison, conform, cuts, dubbing, fidelity, post, preview, review
from .storage import child, digest, identifier, plain, read_json, write_json

STAGES = dict(review=('reviews','review'), preview=('previews','preview'),
              parent=('post','post'), post=('post','post'), assist=('comparisons','comparison'))


def register(commands):
    new = commands.add_parser('acceptance', help='核对两部存档和剪辑链，逐帧诊断并保存静态对照')
    new.add_argument('--plan', required=True, type=Path)
    new.add_argument('--name', required=True)
    verify = commands.add_parser('acceptance-check', help='只读复核集成报告、依据与审批状态')
    verify.add_argument('name')
    verify.add_argument('--remeasure', action='store_true', help='再次解码并比对全部测量值')


def validate(plan):
    if (set(plan) != set(STAGES) | {'schema','films'} or plan['schema'] != 1
            or not isinstance(plan['films'], list) or len(plan['films']) != 2
            or plan['parent'] == plan['post']):
        raise ValueError('验收需指定两部旧片、审片、预览、基线、返工和同源对照')
    for stage in STAGES:
        identifier(plan[stage], 64)
    if any(set(f) != {'run','focus'} for f in plan['films']):
        raise ValueError('每片需要 run 和 focus')
    names = [identifier(f['run'],80) for f in plan['films']]
    if len(set(names)) != 2:
        raise ValueError('运行编号重复')
    return names


def index(rows, names):
    films = {row['run']:row for row in rows}
    if len(rows) != len(names) or set(films) != set(names):
        raise ValueError('阶段运行编号不匹配或重复')
    return films


def inputs(runs, plan):
    names = validate(plan)
    roots, data, films = {}, {}, {}
    # Check scope before following any run, parent, review or replacement reference.
    for key,(folder,kind) in STAGES.items():
        root = roots[key] = child(runs, folder, plan[key])
        item = data[key] = read_json(child(root, kind+'.json'))
        films[key] = index(item['films'], names)
    settings = data['preview']['settings']
    if (settings['source'] != 'archive' or settings['review'] != plan['review']
            or data['preview']['plan'] != data['review']['plan']):
        raise ValueError('预览未绑定指定存档审片或事件')
    old, new = data['parent'], data['post']
    if (old['parent'] or old['parentHash'] or new['parent'] != plan['parent']
            or new['parentHash'] != old['sha256']):
        raise ValueError('指定的后期基线或返工版本不一致')
    if any(f.get('replacements') or f['recipe'].get('replacements')
           for m in (old,new) for f in m['films']):
        raise ValueError('同源演练不能包含已采用的外部候选')
    review.check(runs, plan['review'])
    simulation = preview.check(runs, plan['preview'])['simulation']
    comparison.verify_demo(runs, plan['assist'])
    for key in ('parent','post'):
        if post._read(roots[key]) != data[key]:
            raise ValueError('后期版本在检查期间发生变化')
    return roots, data, films, simulation


def control(source, basis, item):
    report = item['report']
    comp = report['comparison']
    path, sha = source['video']['path'], source['video']['sha256']
    n = source['total']
    if (item['evidence'] != basis or item['adoptable'] is not False or item['actual_fen'] != 0
            or not (path == item['source'] == item['candidate'])
            or not (sha == report['source']['sha256'] == report['media']['sha256'])
            or not (1 == item['first'] == comp['first'])
            or not (n == item['last'] == comp['last'] == comp['frames'])
            or item['fps'] != source['render']['fps'] or report['passed'] is not True
            or report['errors'] or comp['identical_pixels'] is not True):
        raise ValueError('同源对照必须为原片全长、零费用、不可采用，且版本一致')


def mapping(p, ed):
    fps = p['render']['fps']
    spans = dubbing.spans(p, ed['clips'])
    starts, n = {}, 0
    for s in p['shots']:
        starts[s['id']] = n
        n += s['frames']
    if ed['fps'] != fps or ed['total'] != ed['clips'][-1]['last'] or ed['source_total'] != n:
        raise ValueError('剪辑、源帧数或帧率不一致')
    result = []
    for c, (_, length) in zip(ed['clips'], spans):
        first = dubbing.sample(c['first']-1, fps)
        base = starts[c['shot']]
        result.append(dict(shot=c['shot'], source=[base+c['in'], base+c['out']],
                           edit=[c['first'], c['last']], samples=[first, first+length],
                           subtitle=c['subtitle']))
    return result


def decision(root, meta, film):
    status = post._summary(root, meta, film)
    last = status['last']
    if last and last['decision'] == 'reject':
        state = 'rejected'
    elif film['draft']:
        state = 'draft'
    elif status['approved']:
        state = 'approved'
    else:
        state = 'stale' if last else 'pending'
    return dict(approved=status['approved'], status=state, draft=film['draft'])


def sound(folder, p, f):
    ed, mix = f['edit'], f['mix']
    total = dubbing.sample(ed['total'],ed['fps'])
    schedule = dubbing._schedule(f['recipe'].get('voices',[]), ed['total'], ed['fps'])
    audio = bool(p.get('audio') or schedule)
    if (len(schedule) != len(mix['cues']) or mix['timeline_samples'] != total
            or mix['samples'] != (total if audio else 0) or mix['audio'] != audio
            or mix['rate'] != 48000 or mix['channels'] != 2
            or f['audio'] != (folder.name+'/mix.wav' if audio else None)):
        raise ValueError('剪辑音轨与窗口不符')
    for expected, cue in zip(schedule, mix['cues']):
        voice = child(folder, 'voices', *expected['file'].split('/'))
        if (any(cue[k] != v for k,v in expected.items()) or cue['sha256'] != digest(voice)
                or not 0 < cue['samples'] <= expected['window_samples']
                or cue['samples'] != fidelity.voice_samples(voice)):
            raise ValueError('配音版本、起点或尾句越界')
    if audio:
        path = child(folder, 'mix.wav')
        conform._check_wav(path,total)
        if digest(path) != mix['sha256']:
            raise ValueError('混音版本不匹配')
    return dict(samples=mix['samples'], windows=[
        [c['start_sample'],c['start_sample']+c['samples'],c['start_sample']+c['window_samples']]
        for c in mix['cues']], warnings=mix['warnings'])


def version(run, p, source, basis, root, meta, f, baseline):
    ed, motion = f['edit'], f['motion']
    folder = child(root, f['folder'])
    if (f['source'] != basis or f['sourceShots'] != source['shots'] or f['id'] != p['id']
            or f['title'] != p['title'] or f['video'] != source['video']['path']
            or f['originalAudio'] != source['video']['audio']
            or f['draft'] != f['recipe'].get('voice_draft',False)
            or f['evidence'] != review._fingerprint({k:v for k,v in f.items() if k!='evidence'})):
        raise ValueError(f"{root.name} 的源版本或审核依据不一致")
    for name,record in [('timeline',ed),('motion',motion),('mix',f['mix'])]:
        if read_json(child(folder, name+'.json')) != record:
            raise ValueError('后期清单和分片记录不一致 '+name)
    if (motion['run'] != run.name or motion['fps'] != p['render']['fps']
            or motion['total'] != source['total'] or
            [(s['id'],s['first'],s['last'],s['sceneHash']) for s in motion['shots']] !=
            [(s['id'],s['first'],s['last'],s['sceneHash']) for s in source['shots']]):
        raise ValueError('运动报告与原工程或帧区间不一致')
    if ((baseline and ed['mode'] != 'original')
            or ed != cuts.analyze(run,p,f['recipe'].get('cut',{}))
            or post.handoff_errors(f['recipe'].get('handoffs',[]),ed['clips'])):
        raise ValueError('时间线重算、切点、字幕或关键事件不一致')
    srt = child(folder, 'captions.srt')
    if (srt.read_bytes() if srt.exists() else b'') != ed['srt'].encode():
        raise ValueError('剪辑字幕与实际文件不一致')
    return dict(total=ed['total'], clips=mapping(p,ed), events=ed['events'], srt=ed['srt'],
                sound=sound(folder,p,f), decision=decision(root,meta,f), evidence=f['evidence'],
                motion=motion['status'], issues=motion['issues'], note=f['note'])


def evaluate(runs, plan, output, recheck=False):
    roots, data, films, simulation = inputs(runs, plan)
    results = []
    for spec in plan['films']:
        name = spec['run']
        run = child(runs,name)
        source, pre, demo = (films[k][name] for k in ('review','preview','assist'))
        p = read_json(child(run,'project.json'))
        if (pre['inputs'].get('archive') != source['evidence'] or pre['required']
                or source['valid'] != source['total'] or not source['video']
                or read_json(child(run,'quality.json')) !=
                {k:v for k,v in source['video'].items() if k!='path'}):
            raise ValueError(f'{name} 审片、动态预览或原片验收记录不一致')
        # verify_demo has already recomputed the event-free review fingerprint.
        basis = demo['evidence']
        control(source, films['post'][name]['source'], demo)
        versions = {k:version(run,p,source,basis,roots[k],data[k],films[k][name],k=='parent')
                    for k in ('parent','post')}
        shots = []
        for s in source['shots']:
            key = s['id']
            folder = child(run,'shots',key)
            built = read_json(child(folder,'build.json'))
            device = (read_json(child(folder,'result.json'))['device']
                      if source['mode']=='remote' else source['mode'])
            shots.append(dict(s, device=device, audited='audit_sha256' in built))
        boxes = fidelity.focus(spec['focus'],source['total'],p['render']['width'],p['render']['height'])
        quality = fidelity.analyze(run,source,child(roots['preview'],pre['folder']),pre)
        examples = fidelity.proofs(run,source,quality,boxes,output,recheck)
        results.append(dict(run=name, id=p['id'], title=p['title'], version=p['version'],
                            review=source['evidence'], preview=pre['evidence'], archive=basis,
                            batch=source['batch'], shots=shots, versions=versions,
                            render_approval_required=p.get('require_approval',False),
                            simulation=simulation[name], control_only=True,
                            quality=quality, examples=examples))
    if len({r['id'] for r in results}) != 2:
        raise ValueError('每个项目只能选择一个版本')
    return results


def snapshot(runs, plan):
    """Only the two designated runs and the five designated workflow directories."""
    paths = [child(runs,n) for n in validate(plan)]
    paths.extend(child(runs,folder,plan[k]) for k,(folder,_) in STAGES.items())
    result = {}
    for root in paths:
        h, count = hashlib.sha256(), 0
        for path in sorted(root.rglob('*')):
            if plain(path).is_file():
                info = path.stat()
                row = (path.relative_to(root).as_posix(), info.st_size, info.st_mtime_ns, digest(path))
                h.update(repr(row).encode())
                count += 1
        if not count:
            raise ValueError('来源缺失 '+root.name)
        result[root.relative_to(runs).as_posix()] = dict(files=count,sha256=h.hexdigest())
    return result


def artifacts(root):
    return {p.name:digest(p) for p in sorted(root.iterdir()) if p.name!='acceptance.json'}


def seal(root, data):
    body = dict(data, files=artifacts(root))
    write_json(root/'acceptance.json', dict(body,sha256=review._fingerprint(body)))
    read_json(root/'acceptance.json')


def result(root, data, measured):
    return dict(page=str(root/'index.html'), manifest=str(root/'acceptance.json'),
                verified=True, measured=measured, release_authorized=False,
                films=[dict(title=f['title'], page=str(root/('film-'+f['id']+'.html')),
                            decision=f['versions']['post']['decision'],
                            profile=f['quality']['selected'], frames=f['quality']['video']['frames'])
                       for f in data['films']])


def publish(runs, plan, name):
    from . import acceptance_page
    parent = child(runs,'acceptance')
    root = child(parent,identifier(name,64))
    if root.exists():
        raise FileExistsError('验收名称已用，请换名保留旧版')
    before = snapshot(runs,plan)
    parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=parent,prefix='.checking-') as tmp:
        stage = Path(tmp)
        films = evaluate(runs,plan,stage)
        if before != snapshot(runs,plan):
            raise ValueError('测量期间来源或审批变化，结果作废')
        data = dict(schema=1,name=name,plan=plan,sources=before,films=films,
                    ffmpeg=fidelity.version(), filters=fidelity.PROFILES)
        acceptance_page.write(stage,data)
        seal(stage,data)
        stage.rename(root)
    return result(root,data,True)


def check(runs, name, remeasure=False):
    root = child(runs,'acceptance',identifier(name,64))
    data = read_json(child(root,'acceptance.json'))
    key = data.pop('sha256',None)
    if (key != review._fingerprint(data) or data['schema']!=1 or data['name']!=name
            or data['files'] != artifacts(root)):
        raise ValueError('验收报告、页面或静态对照已变化')
    plan = data['plan']
    if snapshot(runs,plan) != data['sources']:
        raise ValueError('验收来源、版本或审批已变化，请另建验收')
    if remeasure:
        if (data['ffmpeg'] != fidelity.version() or data['filters'] != fidelity.PROFILES
                or data['films'] != evaluate(runs,plan,root,True)
                or data['files'] != artifacts(root) or snapshot(runs,plan) != data['sources']):
            raise ValueError('工具、依据或重新测量的数值发生变化')
    return result(root,data,remeasure)

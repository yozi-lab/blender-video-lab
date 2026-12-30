"""Immutable edits over verified source footage. No implicit video encoding."""
import base64
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import approval, cuts, dubbing, motion, project, review
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json


def register(commands):
    probe = commands.add_parser('motion', help='只读检查 Blender 场景的运动、接地和网格关系')
    probe.add_argument('run')
    probe.add_argument('--rules', type=Path)
    new = commands.add_parser('post', help='建立不改原片的剪辑、配音与审片版本')
    new.add_argument('runs', nargs='+')
    new.add_argument('--name', required=True)
    new.add_argument('--parent')
    new.add_argument('--plan', type=Path, help='按项目 ID 提供 cut、motion、voices 等设置')
    for action, help_text in [('post-check','复核来源、剪辑、声音与批准'),
                              ('post-decision','批准或退回指定成片方案'),
                              ('post-export','仅导出明确批准的单片后期版本')]:
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument('name')
        if action != 'post-check':
            cmd.add_argument('--film', required=True)
        if action == 'post-decision':
            cmd.add_argument('--decision', choices=('approve','reject'), required=True)
            cmd.add_argument('--token', required=True)
            cmd.add_argument('--note', default='')


def _folder(runs, name):
    return child(runs,'post',identifier(name,64))


def _source(run):
    data = review.inspect_run(run,{})
    if data['valid'] != data['total'] or not data['video']:
        raise ValueError(f'{run.name} 需要已验收原片和完整正式帧')
    return data


def _picture(ed):
    return ed['fps'], [(c['shot'],c['in'],c['out']) for c in ed['clips']]


def handoff_errors(pairs, clips):
    """An explicit cut order is a director's constraint, not a motion estimate."""
    if not isinstance(pairs, list):
        raise ValueError('handoffs 应为有序镜头对列表')
    adjacent = {(a['shot'],b['shot']) for a,b in zip(clips,clips[1:])}
    problems = []
    for pair in pairs:
        if not isinstance(pair,list) or len(pair) != 2:
            raise ValueError('每个衔接必须给前后两个镜头')
        a,b = map(identifier,pair)
        if (a,b) not in adjacent:
            reason = '顺序颠倒' if (b,a) in adjacent else '衔接缺失'
            problems.append(f'{a} → {b} {reason}，请复核剪辑表。')
    return problems


def differences(old, film):
    if not old:
        return ['基线版本，保留原片供随时对照。'] + (
            ['包含候选画面，请复核接缝、声音和动作。'] if film.get('replacements') else [])
    changes = []
    previous = {s['id']:s for s in old['sourceShots']}
    now = {s['id']:s for s in film['sourceShots']}
    changed = [k for k in sorted(previous.keys() | now.keys()) if
               any(previous.get(k,{}).get(key) != now.get(k,{}).get(key)
                   for key in ('sceneHash','sequenceHash'))]
    if changed:
        changes.append('重看画面、动作及相邻切点 · '+ '、'.join(changed))
    else:
        changes.append('三维镜头与原始帧序列未变。')
    if old.get('replacements',[]) != film.get('replacements',[]):
        changes.append('候选画面或采用决定已改变，复核接缝、声音和动作。')
    if _picture(old['edit']) != _picture(film['edit']):
        changes.append('入出点、顺序或帧率变化，复核切点、节奏和后续声画同步。')
    if old['edit']['srt'] != film['edit']['srt']:
        changes.append('字幕已重排，检查文字和阅读时长。')
    if old['mix'] != film['mix']:
        changes.append('音轨有变，复听旁白与环境声。')
    if old['recipe'].get('motion') != film['recipe'].get('motion'):
        changes.append('运动规则已变，复核本版异常。')
    return changes


def _voices(root, folder, cues):
    if not isinstance(cues,list):
        raise ValueError('voices 应为列表')
    for cue in cues:
        if not isinstance(cue,dict) or not isinstance(cue.get('file'),str):
            raise ValueError('缺少配音文件')
        name = cue['file']
        if Path(name).suffix.lower() not in project.AUDIO:
            raise ValueError('需要本地语音文件')
        # Retain only paths below the supplied plan directory, never absolute references.
        path = child(root,*name.split('/'))
        dest = child(folder,'voices',*name.split('/'))
        dest.parent.mkdir(parents=True,exist_ok=True)
        copy_checked(path,dest,digest(path))


def _prepare(run, p, folder, incoming, voice_root, previous, parent):
    fields = {'cut','motion','voices','voice_draft','note','handoffs','replacements'}
    if not isinstance(incoming,dict) or incoming.keys()-fields:
        raise ValueError('后期方案含未知选项')
    recipe = dict(previous['recipe'] if previous else {}, **incoming)
    if type(recipe.get('voice_draft',False)) is not bool:
        raise ValueError('voice_draft 应为布尔值')
    if 'note' in recipe:
        project.text(recipe['note'],'修改说明')
    if previous and previous['draft'] and not recipe.get('voice_draft') and 'voices' not in incoming:
        raise ValueError('试听稿转正式须重新提供录音，或显式清空 voices')
    source = _source(run)
    basis = source['evidence']
    unchanged = previous and previous['source'] == basis
    rules = recipe.get('motion',{})
    if unchanged and rules == previous['recipe'].get('motion',{}):
        measured = previous['motion']
    else:
        measured = motion.analyze(run,rules)
    selection = recipe.get('cut',{})
    if unchanged and selection == previous['recipe'].get('cut',{}):
        ed = previous['edit']
    else:
        ed = cuts.analyze(run,p,selection)
    replacements = []
    if 'replacements' in recipe:
        from . import assist
        replacements = assist.bind(run,basis,recipe['replacements'],ed['clips'])
    problems = handoff_errors(recipe.get('handoffs',[]),ed['clips'])
    if problems:
        raise ValueError(' '.join(problems))
    if previous and 'voices' not in incoming and recipe.get('voices'):
        if _picture(ed) != _picture(previous['edit']):
            raise ValueError('入出点、顺序或帧率已变，请重新指定配音帧窗或显式清空 voices')
        voice_root = child(parent,previous['folder'],'voices')
    cues = recipe.get('voices',[])
    _voices(voice_root,folder,cues)
    mix = dubbing.mix(run,p,ed['clips'],cues,folder/'voices',folder/'mix.wav')
    if previous and previous['draft'] and not recipe.get('voice_draft'):
        drafts = {c['sha256'] for c in previous['mix']['cues']}
        if any(c['sha256'] in drafts for c in mix['cues']):
            raise ValueError('仍包含上一版待重录的试听音频，请更换或清空')
    write_json(folder/'timeline.json',ed)
    write_json(folder/'motion.json',measured)
    write_json(folder/'mix.json',mix)
    if ed['srt']:
        (folder/'captions.srt').write_bytes(ed['srt'].encode('utf8'))
    film = dict(id=p['id'],title=p['title'],run=run.name,source=basis,
                sourceShots=source['shots'],folder=folder.name,video=source['video']['path'],
                originalAudio=source['video']['audio'],edit=ed,recipe=recipe,mix=mix,
                audio=folder.name+'/mix.wav' if mix['audio'] else None,
                motion=measured, note=recipe.get('note',''),draft=recipe.get('voice_draft',False))
    if replacements:
        film['replacements'] = replacements
    film['changes'] = differences(previous,film)
    film['evidence'] = review._fingerprint(film)
    return film


def _page(body):
    template = Path(__file__).with_name('post.html').read_text(encoding='utf8')
    script = template.split('<script>')[1].split('</script>')[0]
    token = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    data = json.dumps(body, ensure_ascii=False, allow_nan=False).replace('<',r'\u003c')
    return template.replace('SCRIPT_HASH',token).replace(
        'POST_JSON','<script id="data" type="application/json">'+data+'</script>')


def _generated(root,films):
    paths = ['index.html']
    for f in films:
        folder = f['folder']
        for filename in ('motion.json','timeline.json','mix.json'):
            paths.append(folder+'/'+filename)
        if f['edit']['srt']:
            paths.append(folder+'/captions.srt')
        if f['audio']:
            paths.append(folder+'/mix.wav')
        for c in f['mix']['cues']:
            paths.append(folder+'/voices/'+c['file'])
    return {p:digest(child(root,*p.split('/'))) for p in paths}


def _read(root):
    meta = read_json(child(root,'post.json'))
    signature = meta.pop('sha256',None)
    if (signature != review._fingerprint(meta) or meta.get('schema')!=1
            or meta.get('name')!=root.name or _generated(root,meta['films'])!=meta.get('files')):
        raise ValueError('后期清单、配音或审片页已变化，请不要覆盖原版')
    meta['sha256']=signature
    return meta


def _verify_source(runs, film):
    run=child(runs,identifier(film['run'],80))
    if _source(run)['evidence'] != film['source']:
        raise ValueError('源素材版本已变化，原后期验收失效')
    if film.get('replacements'):
        from . import assist
        assist.validate_bindings(run,film['source'],film['replacements'],film['edit']['clips'])
    return run


def _history(root, film):
    path=child(root,'decisions',identifier(film['id'])+'.json')
    return read_json(path)['items'] if path.exists() else []


def _summary(root, meta, film):
    history=_history(root,film)
    last=history[-1] if history else {}
    token=review._fingerprint([meta['sha256'],film['id'],history])
    approved=(not film['draft'] and last.get('decision')=='approve'
              and last.get('evidence')==film['evidence'] and last.get('version')==meta['sha256'])
    return dict(id=film['id'],frames=film['edit']['total'],token=token,changes=film['changes'],
                approved=approved, voice_draft=film['draft'],motion=film['motion']['status'],
                last=last or None, audio=film['audio'])


def _report(root, meta):
    return dict(name=root.name,page=str(root/'index.html'),manifest=str(root/'post.json'),
                films=[_summary(root,meta,f) for f in meta['films']])


def prepare(runs, args):
    target=_folder(runs,args.name)
    if target.exists():
        raise FileExistsError('该后期版本已存在，请另取名称')
    parent=_folder(runs,args.parent) if args.parent else None
    old=_read(parent) if parent else None
    previous={f['id']:f for f in old['films']} if old else {}
    plan=read_json(args.plan) if args.plan else {}
    voice_root=args.plan.absolute().parent if args.plan else None
    inputs={}
    for name in args.runs:
        run=child(runs,identifier(name,80))
        p,_,_=review._archive(run)
        key=p['id']
        if key in inputs or (old and key not in previous):
            raise ValueError('每个项目仅选一个源版本，返工时须沿用同一项目 ID')
        inputs[key]=(run,p)
    if plan.keys()-inputs.keys():
        raise ValueError('方案中存在未指定的项目')
    target.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=target.parent,prefix='.post-') as tmp:
        stage=Path(tmp)
        films=[]
        for i,(key,(run,p)) in enumerate(inputs.items(),1):
            folder=stage/f'f{i:02d}'
            folder.mkdir()
            films.append(_prepare(run,p,folder,plan.get(key,{}),voice_root,previous.get(key),parent))
        meta=dict(schema=1,name=args.name,parent=args.parent,films=films,
                  parentHash=old['sha256'] if old else None,
                  previous=[dict(id=f['id'],title=f['title'],edit=dict(total=f['edit']['total'],fps=f['edit']['fps']))
                            for f in previous.values()])
        (stage/'index.html').write_bytes(_page(meta).encode('utf8'))
        meta['files']=_generated(stage,films)
        meta['sha256']=review._fingerprint(meta)
        write_json(stage/'post.json',meta)
        read_json(stage/'post.json')
        stage.rename(target)
    return _report(target,meta)


def _decide(root, meta, film, args):
    decisions=child(root,'decisions')
    decisions.mkdir(exist_ok=True)
    with lock(decisions):
        summary=_summary(root,meta,film)
        if summary['token']!=args.token:
            raise ValueError('后期审批版本已过期')
        if args.decision=='approve' and film['draft']:
            raise ValueError('配音仍为试听草稿，请录制并提交新版本')
        if (args.decision=='reject' or film['motion']['status']!='measured') and not args.note.strip():
            raise ValueError('退回、例外或待核实项需要写明复核说明')
        if len(args.note)>2000:
            raise ValueError('说明过长')
        history=_history(root,film)
        history.append(dict(at=datetime.now(timezone.utc).isoformat(),decision=args.decision,
                            note=args.note,evidence=film['evidence'],version=meta['sha256']))
        write_json(child(decisions,film['id']+'.json'),dict(items=history))
        return _summary(root,meta,film)


def _export(runs,root,meta,film,run):
    from . import conform
    status=_summary(root,meta,film)
    if not status['approved']:
        raise ValueError('该后期版本未批准，不能导出')
    p,_,_=review._archive(run)
    accepted=approval.require(run,p)

    @contextmanager
    def publish_guard():
        with ExitStack() as stack:
            for name in sorted(r['name'] for r in film.get('replacements',[])):
                stack.enter_context(lock(child(runs,'assist',identifier(name,64))))
            _verify_source(runs,film)
            stack.enter_context(lock(child(root,'decisions')))
            stack.enter_context(approval.hold(run,accepted))
            latest=_read(root)
            if (latest['sha256']!=meta['sha256'] or
                    _summary(root,latest,film)['token']!=status['token']):
                raise ValueError('导出期间审批或内容变化')
            yield

    dest=child(root,'exports',film['id'])
    path=conform.publish(run,p,film['edit']['clips'],child(root,film['folder'],'mix.wav')
                         if film['audio'] else None,dest,publish_guard(),
                         replacements=film.get('replacements',[]))
    return {'film':str(path),'version':meta['sha256']}


def command(runs,args):
    if args.action=='motion':
        return motion.analyze(child(runs,identifier(args.run,80)),read_json(args.rules) if args.rules else {})
    if args.action=='post':
        return prepare(runs,args)
    root=_folder(runs,args.name)
    meta=_read(root)
    if meta['parent'] and _read(_folder(runs,meta['parent']))['sha256']!=meta['parentHash']:
        raise ValueError('父版已改变')
    if args.action=='post-check':
        for film in meta['films']:
            _verify_source(runs,film)
        return _report(root,meta)
    for film in meta['films']:
        if film['id']==args.film:
            run=_verify_source(runs,film)
            if args.action=='post-decision':
                return _decide(root,meta,film,args)
            return _export(runs,root,meta,film,run)
    raise ValueError('此版本没有指定影片')

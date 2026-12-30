"""Frame-only, local motion previews. No encoder, share or approval of a film."""
import base64
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import approval, draft, pipeline, project, render, review
from .selection import keyframes
from .storage import child, digest, identifier, lock, read_json, write_json


def _spec(p, scale):
    project.integer(scale, '缩放百分比', 1, 100)
    return [max(16, round(p['render'][key] * scale / 200) * 2) for key in ('width', 'height')]


def _sequence(folder, count, w, h, inspect=False):
    sequence = hashlib.sha256()
    for i in range(1, count+1):
        frame = child(folder, f'frame_{i:06d}.png')
        if not frame.is_file() or (inspect and not render.valid_png(frame, w, h)):
            raise ValueError(f'预览帧缺失或无效 F{i}')
        sequence.update(digest(frame).encode('ascii'))
    return sequence.hexdigest()


def _scale_shot(run, job, dest, first, width, height):
    # Input frame identities were checked by review.inspect_run. Use exact
    # contiguous, bounded frame numbers and emit only a sequence of stills.
    files = child(run, 'shots', job['id'], 'frames')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-n','-f','image2',
                    '-start_number','1','-start_number_range','1','-i',str(files/'frame_%04d.png'),
                    '-frames:v', str(job['frames']), '-vf', f'scale={width}:{height}:flags=area',
                    '-pix_fmt','rgb24','-c:v','png','-compression_level','2','-f','image2',
                    '-start_number',str(first), str(dest/'frame_%06d.png')], check=True)


def _proofs(run, jobs, events):
    result, offset = [], 0
    for job in jobs:
        key, n = job['id'], job['frames']
        at = events[key]
        for i in keyframes(n, at):
            source, png, sha = review._proof(run, job, f'frame_{i:04d}.png')
            if not png:
                raise ValueError(f'缺少画面试帧 {key} F{i}')
            labels = [t for number,t in [(1,'首帧'), ((n+1)//2,'中帧'), (n,'尾帧')] if number == i]
            result.append({'shot':key,'local':i,'global':offset+i,'labels':labels+at.get(i,[]),
                           'source':source,'path':'../../'+png.relative_to(run.parent).as_posix(),
                           'sha256':sha})
        offset += n
    return result


def _film(run, root, folder, spec, settings, generate):
    p, packet, snap = review._archive(run)
    jobs = packet['jobs']
    w,h = _spec(p, settings['scale'])
    source, samples = settings['source'], settings['samples']
    dest = child(root, folder)
    if generate:
        dest.mkdir()
    if source == 'draft':
        project.plan(p)  # Archived custom builders cannot use this path.
        events = review._events(spec, jobs)
        if generate:
            pipeline.local(run, p, proof=True,
                           keyframes_by_shot={k:sorted(v) for k,v in events.items()})
        pictures = _proofs(run, jobs, events)
        inputs = {'snapshot':snap, 'batch':digest(run/'batch.json'),
                  'builder':digest(child(run,'builder.json'))}
    elif source == 'archive':
        archived = review.inspect_run(run, spec)
        if archived['valid'] != archived['total']:
            raise ValueError('存档缺少完整的正式帧或渲染记录，不插帧、不改用试帧')
        pictures = archived['frames']
        inputs = {'archive':archived['evidence']}
    else:
        raise ValueError('未知预览来源')
    offset, shots = 0, []
    for shot,job in zip(p['shots'],jobs):
        if generate and source == 'draft':
            with TemporaryDirectory(dir=root, prefix='shot-') as tmp:
                draft.render_frames(run, job, Path(tmp), w,h,samples)
                for n in range(1,job['frames']+1):
                    child(Path(tmp), f'frame_{n:04d}.png').rename(child(dest, f'frame_{offset+n:06d}.png'))
        elif generate:
            _scale_shot(run,job,dest,offset+1,w,h)
        shots.append(dict(id=job['id'],first=offset+1,last=offset+job['frames'],
                          description=shot.get('description',''),subtitle=shot.get('subtitle','')))
        offset += job['frames']
    # Only the explicit draft path can request production approval.
    data = dict(run=run.name, title=p['title'], version=p['version'], source=source,
                required=source == 'draft' and p.get('require_approval',False),
                width=w,height=h,fps=p['render']['fps'],total=offset,samples=samples,
                folder=folder,sequenceHash=_sequence(dest,offset,w,h,inspect=generate),
                frames=pictures,shots=shots,inputs=inputs,
                audio='../../'+run.name+'/'+p['audio'] if p.get('audio') else None,
                review=('../../reviews/'+settings['review']+'/index.html') if settings['review'] else None)
    data['evidence'] = review._fingerprint(data)
    return data


def _embedded(films):
    data=json.dumps(films, ensure_ascii=False,sort_keys=True,allow_nan=False).replace('<',r'\u003c')
    return '<script type="application/json" id="data">'+data+'</script>'


def _page(films):
    template = Path(__file__).with_name('preview.html').read_text(encoding='utf-8')
    script = template.split('<script>')[1].split('</script>')[0]
    token = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return template.replace('SCRIPT_HASH',token).replace('PREVIEW_JSON',_embedded(films))


def _result(root, films):
    return dict(page=str(root/'index.html'), manifest=str(root/'preview.json'),
                films=[{k:f[k] for k in ('run','source','width','height','total','fps','required','evidence')}
                       for f in films])


def publish(runs, args):
    name = identifier(args.name,64)
    names = [identifier(k,80) for k in args.runs]
    if len(set(names)) != len(names):
        raise ValueError('运行编号重复')
    if args.draft and (len(names) != 1 or args.review):
        raise ValueError('--draft 仅接受一个新运行，不能复用存档审片页')
    if not args.draft and args.samples is not None:
        raise ValueError('--samples 仅用于 --draft')
    samples = project.integer(2 if args.samples is None else args.samples,'试渲采样',1,16) if args.draft else None
    root = child(runs, 'previews')
    target = child(root,name)
    if target.exists():
        raise FileExistsError('已有同名预览，请使用新名称')
    plan = read_json(args.plan) if args.plan else {}
    if args.review:
        ref = child(runs, 'reviews', identifier(args.review,64))
        old = read_json(child(ref,'review.json'))
        if (set(names) != {f['run'] for f in old['films']}
                or digest(child(ref,'index.html')) != old['page_sha256']):
            raise ValueError('引用的审片页与影片不匹配')
        plan = old['plan']
    if set(plan)-set(names):
        raise ValueError('预览计划指定了其他运行')
    settings = dict(source='draft' if args.draft else 'archive',scale=args.scale,
                    samples=samples,review=args.review)
    root.mkdir(exist_ok=True)
    if args.review:
        settings['linked'] = [old['page_sha256'],digest(ref/'review.json')]
    run = child(runs,names[0])
    with lock(run) if args.draft else nullcontext():
        if args.draft:
            p = project.load(run)
            if p.get('require_look'):
                from . import look
                look.require(run, p)
            if child(run,'film.mp4').exists():
                raise ValueError('已交付运行仅允许存档回看')
        with TemporaryDirectory(dir=root,prefix='.making-') as temp:
            stage = Path(temp)
            films = [_film(child(runs,n),stage,f'p{i:02d}',plan.get(n,{}),settings,True)
                     for i,n in enumerate(names,1)]
            if args.review:
                previous = {f['run']:f['evidence'] for f in old['films']}
                if any(f['inputs']['archive'] != previous[f['run']] for f in films):
                    raise ValueError('原审片依据已变化，请先复核')
            page = stage/'index.html'
            page.write_bytes(_page(films).encode())
            data = dict(schema=1, name=name, settings=settings, plan=plan, films=films,
                        page_sha256=digest(page))
            write_json(stage/'preview.json',data)
            read_json(stage/'preview.json')
            stage.rename(target)
        if films[0]['required']:
            approval.activate(run,name,films[0]['evidence'])
        return _result(target,films)


def _verify(runs,name,expected=None):
    root = child(runs,'previews',identifier(name,64))
    data = read_json(child(root,'preview.json'))
    records = data['films']
    settings = data['settings']
    if settings['review']:
        ref = child(runs, 'reviews', identifier(settings['review'],64))
        if settings['linked'] != [digest(ref/'index.html'), digest(ref/'review.json')]:
            raise ValueError('关联审片页或评语已变化')
    if data['schema'] != 1 or data['name'] != name or not records:
        raise ValueError('预览清单无效')
    if expected and (len(records)!=1 or settings['source']!='draft'
                     or records[0]['run']!=expected or not records[0]['required']):
        raise ValueError('不能用存档或其他运行放行')
    page = child(root,'index.html')
    if digest(page) != data['page_sha256'] or _embedded(records) not in page.read_text(encoding='utf-8'):
        raise ValueError('预览页内容变化')
    for i,stored in enumerate(records,1):
        run = child(runs,identifier(stored['run'],80))
        live = _film(run,root,f'p{i:02d}',data['plan'].get(run.name,{}),settings,False)
        if live != stored:
            raise ValueError('预览画面或审核依据已变化')
    return records


def verify_draft(run,name):
    return _verify(run.parent,name,run.name)[0]


def check(runs,name):
    films = _verify(runs,name)
    return dict(_result(child(runs,'previews',name),films),verified=True,
                simulation={f['run']:approval.rehearse(f['evidence']) for f in films})

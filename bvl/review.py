"""Read existing runs as data only. A review never adopts frames or alters a run."""
import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import exchange, pipeline, project, render
from .selection import keyframes
from .storage import child, digest, identifier, read_json, write_json


def _fingerprint(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _archive(run):
    # Archived projects may have used a private scene builder. Do not import it
    # or loosen the allowed templates for build/render/dispatch.
    snap = read_json(child(run, 'snapshot.json'))
    path = child(run, 'project.json')
    if digest(path) != snap.get('project.json'):
        raise ValueError('项目快照已修改')
    p = read_json(path)
    project.integer(p.get('schema'), 'schema', 1, 1)
    identifier(p.get('id'))
    project.integer(p.get('version'), 'version', 1, 999999)
    project.text(p.get('title'), '片名')
    if 'audio' in p:
        audio = child(run, p['audio'])
        if audio.suffix.lower() not in project.AUDIO or snap.get(p['audio']) != digest(audio):
            raise ValueError('音轨快照已修改')
    project.check_render(p['render'])
    packet = read_json(child(run, 'batch.json'))
    exchange._validate(packet, run.name, packet['blender'])
    if not isinstance(p['shots'], list) or len(p['shots']) != len(packet['jobs']):
        raise ValueError('分镜与批次不符')
    for shot in p['shots']:
        identifier(shot['id'])
        project.integer(shot['frames'], '帧数', 1, 9999)
        for field in ('scene', 'description', 'subtitle'):
            if field in shot:
                project.text(shot[field], field)
    project.check_snapshot(run, p, snap)
    return p, pipeline.batch(run, p), snap


def _source(run, folder, job, device):
    if not device:
        return '', {}
    if device == 'remote':
        path = child(folder, 'result.json')
        if not path.exists():
            return '', {}
        record = read_json(path)
        if (record.get('batch') != digest(run/'batch.json') or record.get('id') != job['id']
                or record.get('device') not in render.DEVICES
                or not isinstance(record.get('frames'), dict)):
            raise ValueError('回传来源与批次不符')
        return record['device'], record['frames']
    path = child(folder, 'render.json')
    if not path.exists():
        return '', {}
    record = read_json(path)
    if (device not in render.DEVICES or record.get('device') != device
            or any(record.get(k) != v for k, v in job.items() if k != 'id')):
        raise ValueError('设备或渲染记录与镜头不符')
    return device, {}


def _proof(run, job, name):
    for device in render.DEVICES:
        root = child(run, 'proofs', device, job['id'])
        path = child(root, 'frames', name)
        if render.valid_png(path, job['width'], job['height']) and _source(run, root, job, device)[0]:
            return '试帧 ' + device, path, digest(path)
    return '缺帧', None, None


def _events(spec, jobs):
    events = spec.get('events', [])
    if set(spec) - {'events'} or not isinstance(events, list):
        raise ValueError('审片计划仅支持 events 列表')
    result = {j['id']: {} for j in jobs}
    for e in events:
        if not isinstance(e, dict) or set(e) != {'shot', 'frame', 'label'} or e['shot'] not in result:
            raise ValueError('事件须指定已有镜头 shot、镜内 frame 和 label')
        project.text(e['label'], '事件名称')
        project.integer(e['frame'], '事件帧', 1, 9999)
        result[e['shot']].setdefault(e['frame'], []).append(e['label'])
    return result


def _scan(run, job, mode, events, offset):
    folder = child(run, 'shots', job['id'])
    device, expected = _source(run, folder, job, mode)
    n = job['frames']
    chosen = set(keyframes(n, events))
    selected, valid = [], 0
    hashes = hashlib.sha256()
    for i in range(1, n + 1):
        name = f'frame_{i:04d}.png'
        png = child(folder, 'frames', name)
        good = device and render.valid_png(png, job['width'], job['height'])
        sha = digest(png) if good else None
        if good and mode == 'remote' and expected.get(name) != sha:
            raise ValueError(f"回传帧摘要不符 {job['id']}/{name}")
        hashes.update((sha or '-'*64).encode())
        if good:
            valid += 1
        if i not in chosen:
            continue
        source = '正式 ' + device
        if not good:
            source, png, sha = _proof(run, job, name)
        labels = [label for f, label in ((1, '首帧'), ((n+1)//2, '中帧'), (n, '尾帧')) if f == i]
        labels += events.get(i, [])
        selected.append({'shot': job['id'], 'local': i, 'global': offset+i,
                         'labels': list(dict.fromkeys(labels)), 'source': source, 'sha256': sha,
                         'path': '../../' + png.relative_to(run.parent).as_posix() if png else None})
    return selected, valid, hashes.hexdigest()


def inspect_run(run, spec):
    p, batch, snap = _archive(run)
    events = _events(spec, batch['jobs'])
    mode_file = child(run, 'mode.json')
    mode = read_json(mode_file)['mode'] if mode_file.exists() else None
    frames, shots, cuts = [], [], []
    offset = valid = 0
    for shot, job in zip(p['shots'], batch['jobs']):
        if offset:
            cuts.append(offset)
        pictures, count, sequence = _scan(run, job, mode, events[shot['id']], offset)
        frames.extend(pictures)
        valid += count
        shots.append(dict(id=shot['id'], first=offset+1, last=offset+job['frames'],
                          description=shot.get('description',''), subtitle=shot.get('subtitle',''),
                          sceneHash=job['sha256'], sequenceHash=sequence))
        offset += job['frames']
    video = None
    if child(run, 'film.mp4').exists():
        video = pipeline.verify(run, p)
        video['path'] = '../../' + run.name + '/film.mp4'
    film = dict(run=run.name, title=p['title'], version=p['version'], snapshot=snap,
                batch=digest(run/'batch.json'), render=p['render'], shots=shots, cuts=cuts,
                frames=frames, total=offset, valid=valid, mode=mode, video=video)
    film['evidence'] = _fingerprint(film)
    return film


def _annotate(film, note):
    if not note or note.get('evidence') != film['evidence']:
        raise ValueError('评语已过期或缺少证据摘要，请重新审片')
    project.text(note.get('scope'), '审片范围')
    findings = note.get('findings')
    if not isinstance(findings, list):
        raise ValueError('审片意见须为列表')
    for finding in findings:
        first = project.integer(finding.get('start'), '回看起帧', 1, film['total'])
        project.integer(finding.get('end'), '回看末帧', first, film['total'])
        for key in ('title', 'text'):
            project.text(finding.get(key), key)
    film['notes'] = note


def _collect(runs, names, plan, notes):
    if not names or len(set(names)) != len(names) or (plan.keys() | notes.keys()) - set(names):
        raise ValueError('运行编号重复或计划、评语与指定运行不匹配')
    films = []
    for name in names:
        spec = plan.get(name, {})
        if not isinstance(spec, dict):
            raise ValueError('每片计划须为 JSON 对象')
        try:
            film = inspect_run(child(runs, identifier(name, 80)), spec)
            if name in notes:
                _annotate(film, notes[name])
        except (TypeError, AttributeError, KeyError) as exc:
            raise ValueError(f'{name} 的运行或审片数据无效') from exc
        films.append(film)
    return films


def _embedded(films):
    data = json.dumps(films, ensure_ascii=False, sort_keys=True, allow_nan=False).replace('<', r'\u003c')
    return '<script type="application/json" id="data">' + data + '</script>'


def _page(films):
    template = Path(__file__).with_name('review.html').read_text(encoding='utf-8')
    script = template.split('<script>')[1].split('</script>')[0]
    token = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return template.replace('SCRIPT_HASH', token).replace('REVIEW_JSON', _embedded(films))


def publish(runs, names, name, plan, notes):
    if name is not None:
        root = child(runs, 'reviews')
        target = child(root, identifier(name, 64))
        if target.exists():
            raise FileExistsError('审片名称已使用，请换名保留旧版')
    films = _collect(runs, names, plan, notes)
    result = {'films': [{k:f[k] for k in ('run','evidence','total','valid','cuts')} for f in films]}
    if name is None:
        return result
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root, prefix='.review-') as tmp:
        page = Path(tmp)/'index.html'
        page.write_bytes(_page(films).encode())
        report = dict(schema=1, plan=plan, films=films, page_sha256=digest(page))
        write_json(Path(tmp)/'review.json', report)
        read_json(Path(tmp)/'review.json')  # Enforce the same size limit as review-check.
        Path(tmp).rename(target)
    return dict(result, page=str(target/'index.html'), manifest=str(target/'review.json'))


def check(runs, name):
    root = child(runs, 'reviews', identifier(name, 64))
    report = read_json(child(root,'review.json'))
    page = child(root, 'index.html')
    if (digest(page) != report.get('page_sha256')
            or _embedded(report['films']) not in page.read_text(encoding='utf-8')):
        raise ValueError('审片页或评语已变化')
    names = [f['run'] for f in report['films']]
    notes = {f['run']:f['notes'] for f in report['films'] if 'notes' in f}
    if report.get('schema') != 1 or _collect(runs, names, report['plan'], notes) != report['films']:
        raise ValueError('审片证据已变化，请另建审片页')
    return dict(verified=True, runs=names, page=str(root/'index.html'))

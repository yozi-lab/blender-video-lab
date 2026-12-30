"""Private workspace operations. The CLI holds the run lock for each write."""
from pathlib import Path
import secrets
import subprocess

from . import tools, approval
from . import assets, inspection, project
from .scenes.layout import references
from . import edit, render
from .selection import proof_frames
from .state import status
from .storage import child, copy_checked, digest, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


def check_mode(run, mode):
    key = run / 'mode.json'
    if key.exists():
        if read_json(key).get('mode') != mode:
            raise ValueError('本次运行已选用其它渲染方式，请另建运行')


def bind(run, mode):
    check_mode(run, mode)
    write_json(run / 'mode.json', {'mode': mode})


def _folder(run, shot):
    return child(run, 'shots', shot['id'])


def _job(run, p, shot, release):
    folder = _folder(run, shot)
    spec = {**shot, **p['render']}
    record = read_json(folder / 'build.json')
    if 'audit_sha256' in record:
        audit = child(folder, 'audit.json')
        if (digest(audit) != record['audit_sha256'] or read_json(audit).get('passed') is not True
                or record.get('spec_sha256') != digest(child(folder, 'spec.json'))):
            raise ValueError(f"镜头 {shot['id']} 的审查记录不匹配")
    elif (references(shot) or 'cinema' in shot or 'framing' in shot
          or read_json(child(run, 'snapshot.json')).get('inspection')):
        raise ValueError(f"新镜头 {shot['id']} 缺少重开审查记录")
    if (read_json(folder / 'spec.json') != spec or release != record['blender']
            or record['sha256'] != digest(folder / 'scene.blend')):
        raise ValueError(f"镜头 {shot['id']} 的规格、Blender 版本或工程已变化")
    return dict(p['render'], id=shot['id'], frames=shot['frames'], sha256=record['sha256'])


def _batch(run, p, release):
    return dict(schema=1, run=run.name, blender=release,
                jobs=[_job(run, p, shot, release) for shot in p['shots']])


def batch(run, p):
    packet = read_json(run / 'batch.json')
    if _batch(run, p, packet['blender']) != packet:
        raise ValueError('批次与本地工程不一致')
    return packet


def build(run, p):
    if (run / 'batch.json').exists():
        return batch(run, p)
    release = tools.version()
    code = [ROOT/'scene.py', *sorted((ROOT/'bvl/scenes').rglob('*.py'))]
    code.extend(Path(__file__).parent/name for name in ('assets.py', 'storage.py', 'inspection.py'))
    builder = {'blender': release, 'files': {
        file.relative_to(ROOT).as_posix() if file.is_relative_to(ROOT) else file.name: digest(file)
        for file in code}}
    frozen = project.asset_hashes(assets.verify(run, project.asset_refs(p)))
    expected = read_json(child(run,'snapshot.json'))
    if frozen != expected.get('assets', {}):
        raise ValueError('建场所用素材与快照不匹配')
    builder['shots'] = {s['id']: {'seed': s.get('seed', 0),
                         'assets': {k: frozen[k] for k in references(s)}} for s in p['shots']}
    record = run / 'builder.json'
    if record.exists() and read_json(record) != builder:
        raise ValueError('场景模板或工具版本有变化，请新建运行')
    write_json(record, builder)
    for shot in p['shots']:
        folder = _folder(run, shot)
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / 'build.json').exists():
            _job(run, p, shot, release)
            continue
        status(run, 'building', shot=shot['id'])
        spec = folder / 'spec.json'
        write_json(spec, {**shot, **p['render']})
        # An interrupted build may have left a partial .blend. Only publish on success.
        stem = 'build-' + secrets.token_hex(4)
        temp = folder / (stem + '.blend')
        with (folder / (stem + '.log')).open('xb') as log:
            try:
                subprocess.run([tools.blender(), '-b', '--factory-startup', '--disable-autoexec',
                                '--python-exit-code', '1', '-P', str(ROOT/'scene.py'),
                                '--', str(temp.resolve()), str(spec.resolve())],
                               check=True, stdout=log, stderr=subprocess.STDOUT)
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(f'建场失败，详见 {log.name}') from exc
        if not temp.stat().st_size:
            raise ValueError('Blender 输出空工程')
        original = digest(temp), digest(spec)
        with (folder / (stem + '.log')).open('ab') as log:
            audit = inspection.inspect(temp, spec, log)
        if (original != (digest(temp), digest(spec)) or
                (audit.get('scene_sha256',original[0]), audit.get('spec_sha256',original[1])) != original):
            raise ValueError('审查期间工程或规格发生变化')
        if audit.get('passed') is not True or audit.get('errors'):
            write_json(folder/(stem+'.failed.json'), audit)
            errors = '，'.join(audit.get('errors', [])) or '无有效结论'
            raise ValueError(f"{shot['id']} 重开审查未通过，{errors}，详见 {stem}.failed.json")
        audit_file = child(folder, 'audit.json')
        write_json(audit_file, audit)
        scene = child(folder, 'scene.blend')
        temp.replace(scene)
        write_json(folder / 'build.json', {'blender': release, 'sha256': original[0],
                                         'spec_sha256': original[1], 'audit_sha256': digest(audit_file)})
    packet = _batch(run, p, release)
    write_json(run / 'batch.json', packet)
    status(run, 'built', shots=len(packet['jobs']))
    return packet


def local(run, p, device='CPU', only=None, proof=False, keyframes_by_shot=None):
    approved = None if proof else approval.require(run, p)
    selected = {}
    if keyframes_by_shot is not None:
        if not proof:
            raise ValueError('扩展关键帧只能用于试帧')
        selected = proof_frames(p['shots'], keyframes_by_shot, only)
    packet = batch(run, p)
    if only and only not in {s['id'] for s in p['shots']}:
        raise ValueError('项目中没有该镜头')
    if tools.version() != packet['blender']:
        raise ValueError('本机 Blender 版本与构建版本不一致')
    if not proof:
        approval.ensure_current(run, approved)
        bind(run, device)
    for job in packet['jobs']:
        if only and only != job['id']:
            continue
        def report(done, total):
            approval.ensure_current(run, approved)
            status(run, 'rendering', shot=job['id'], done=done, total=total, device=device)
        numbers = None
        folder = _folder(run, job)
        if proof:
            numbers = selected.get(job['id'], [(job['frames'] + 1) // 2])
            preview = child(run, 'proofs', device, job['id'])
            preview.mkdir(parents=True, exist_ok=True)
            copy_checked(folder/'scene.blend', preview/'scene.blend', job['sha256'])
            folder = preview
        render.render(tools.blender(), folder, job, device, report, numbers=numbers)
    status(run, 'proof' if proof else 'rendered', shot=only or 'all', device=device)


def verify(run, p):
    film = run / 'film.mp4'
    receipt = run / 'quality.json'
    if not receipt.is_file() or read_json(receipt).get('sha256') != digest(film):
        raise ValueError('成片缺少匹配的验收记录，拒绝采用')
    result = edit.verify(film, p)
    result['sha256'] = read_json(receipt)['sha256']
    return result


def _check_frames(run, job, mode):
    folder = _folder(run, job)
    if mode == 'remote':
        record = read_json(folder/'result.json')
        if record['batch'] != digest(run/'batch.json') or record['id'] != job['id']:
            raise ValueError('帧序列不属于当前批次')
        for n in range(1, job['frames'] + 1):
            name = f'frame_{n:04d}.png'
            if digest(child(folder, 'frames', name)) != record['frames'].get(name):
                raise ValueError(f'回传后文件已修改 {name}')
    else:
        record = read_json(folder/'render.json')
        if record['device'] != mode or record['sha256'] != job['sha256']:
            raise ValueError('渲染记录与工程不匹配')
    gaps = render.missing(folder, job)
    if gaps:
        raise ValueError(f"{job['id']} 缺帧或坏帧 {gaps[:10]}，合计 {len(gaps)} 帧")


def finish(run, p):
    packet = batch(run, p)
    film = run / 'film.mp4'
    if film.exists():
        result = verify(run, p)
    else:
        approved = approval.require(run, p)
        mode = read_json(run/'mode.json')['mode']
        for job in packet['jobs']:
            _check_frames(run, job, mode)
        approval.ensure_current(run, approved)
        status(run, 'editing')
        edit.compose(run, p, publish_guard=approval.hold(run, approved))
        result = read_json(run/'quality.json')
    status(run, 'done', film=film.name, **result)
    return film

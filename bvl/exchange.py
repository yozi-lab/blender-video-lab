"""One explicitly pinned batch per invocation. No commands, paths or tools in job data."""
import re
from contextlib import nullcontext

from . import project, render
from .state import status
from .storage import (child, copy_checked, digest, identifier, lock, plain, read_json,
                      write_json)

MAX_SCENE_BYTES = 2 * 1024**3


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('应提供完整 SHA-256')
    return value


def _validate(packet, name, release):
    if (packet.keys() != {'schema', 'blender', 'run', 'jobs'} or packet['run'] != name
            or packet['blender'] != release or not isinstance(packet['jobs'], list)
            or not 1 <= len(packet['jobs']) <= 500):
        raise ValueError('批次、版本或任务数量不匹配')
    project.integer(packet['schema'], 'schema', 1, 1)
    seen = set()
    for job in packet['jobs']:
        if (not isinstance(job, dict) or
                job.keys() != project.RENDER.keys() | {'id', 'sha256', 'frames'}):
            raise ValueError('仅接受固定渲染字段')
        key = identifier(job['id'])
        if key in seen:
            raise ValueError('批次中有重复镜头')
        seen.add(key)
        _sha(job['sha256'])
        project.integer(job['frames'], 'frames', 1, 9999)
        project.check_render({k: job[k] for k in project.RENDER})


def submit(run, share, packet, *, publish_guard=None):
    for job in packet['jobs']:
        if child(run, 'shots', identifier(job['id']), 'scene.blend').stat().st_size > MAX_SCENE_BYTES:
            raise ValueError(f"{job['id']} 超过 Windows 单工程 2 GiB 限制，未上传")
    pin = digest(run / 'batch.json')
    inbox = child(share, 'inbox')
    inbox.mkdir(exist_ok=True)
    ready = child(inbox, run.name + '.ready')
    part = child(inbox, run.name + '.part')
    dest = ready if ready.exists() else part
    dest.mkdir(exist_ok=True)
    for job in packet['jobs']:
        folder = child(dest, job['id'])
        scene = child(run, 'shots', job['id'], 'scene.blend')
        if dest == ready:
            if digest(child(folder, 'scene.blend')) != job['sha256']:
                raise ValueError('共享区已有不同工程')
        else:
            folder.mkdir(exist_ok=True)
            copy_checked(scene, folder/'scene.blend', job['sha256'])
    if dest == part:
        copy_checked(run/'batch.json', part/'batch.json', pin)
        with publish_guard or nullcontext():
            part.rename(ready)
    if digest(child(ready, 'batch.json')) != pin:
        raise ValueError('共享区批次校验失败')
    status(run, 'submitted', sha256=pin)
    return pin


def _accept(share, root, name, pin, release):
    ready = child(share, 'inbox', name + '.ready')
    manifest = child(root, 'batch.json')
    copy_checked(child(ready, 'batch.json'), manifest, pin, max_bytes=4 * 1024 * 1024)
    packet = read_json(manifest)
    _validate(packet, name, release)
    for job in packet['jobs']:
        folder = child(root, job['id'])
        folder.mkdir(exist_ok=True)
        source = child(ready, job['id'], 'scene.blend')
        copy_checked(source, folder/'scene.blend', job['sha256'], max_bytes=MAX_SCENE_BYTES)
    return packet


def _names(job):
    for n in range(1, job['frames'] + 1):
        yield f'frame_{n:04d}.png'


def _publish(output, root, job, pin, device):
    folder = child(root, job['id'], 'frames')
    ready = child(output, job['id'] + '.ready')
    part = child(output, job['id'] + '.part')
    target = ready if ready.exists() else part
    frames = child(target, 'frames')
    if target == part:
        frames.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in _names(job):
        path = child(folder, name)
        hashes[name] = digest(path)
        dest = child(frames, name)
        if target == part:
            copy_checked(path, dest, hashes[name])
        elif digest(dest) != hashes[name]:
            raise ValueError('已发布结果与本机不一致')
    result = dict(batch=pin, id=job['id'], device=device, frames=hashes)
    if target == part:
        write_json(part/'result.json', result)
        part.rename(ready)
    if read_json(child(ready, 'result.json')) != result:
        raise ValueError('回传清单与本机不一致')


def worker(share, work, name, pin, blender, release, device):
    """Use one local lock per worker root to serialize GPU work across batches."""
    identifier(name, limit=80)
    _sha(pin)
    share = plain(share).resolve(strict=True)
    work = plain(work).resolve()
    if share == work or work in share.parents or share in work.parents:
        raise ValueError('共享区与渲染工作区必须分离')
    work.mkdir(parents=True, exist_ok=True)
    root = child(work, name)
    root.mkdir(exist_ok=True)
    output = child(share, 'outbox', name)
    output.mkdir(parents=True, exist_ok=True)

    def report(state, **info):
        data = status(root, state, batch=pin, device=device, **info)
        try:
            write_json(output/'status.json', data)
        except OSError:
            if state == 'done':
                raise  # No success until publication is confirmed.

    with lock(work):
        # Never alter a different accepted batch, even its state.
        if (root/'batch.json').exists() and digest(root/'batch.json') != pin:
            raise ValueError('此编号已绑定到另一批次')
        existing = child(output, 'status.json')
        if existing.exists() and read_json(existing).get('batch') != pin:
            raise ValueError('输出目录已绑定到其它批次')
        packet = _accept(share, root, name, pin, release)
        try:
            report('accepted', count=len(packet['jobs']))
            for index, job in enumerate(packet['jobs'], 1):
                def progress(done, total):
                    report('rendering', shot=job['id'], index=index,
                           count=len(packet['jobs']), done=done, total=total)
                render.render(blender, child(root, job['id']), job, device, progress)
            report('publishing')
            for job in packet['jobs']:
                _publish(output, root, job, pin, device)
            report('done', count=len(packet['jobs']))
        except (Exception, KeyboardInterrupt) as exc:
            report('failed', error=type(exc).__name__)
            raise


def remote_status(run, share):
    info = read_json(child(share, 'outbox', run.name, 'status.json'))
    if info.get('batch') != digest(run/'batch.json'):
        raise ValueError('回传状态属于其它批次')
    return info


def collect(run, share, packet):
    info = remote_status(run, share)
    if info['state'] != 'done' or info['device'] not in render.DEVICES:
        raise ValueError('等待工作机确认批次已完成')
    for job in packet['jobs']:
        ready = child(share, 'outbox', run.name, job['id'] + '.ready')
        manifest = read_json(child(ready, 'result.json'))
        hashes = manifest.get('frames')
        if (manifest.get('batch') != info['batch'] or manifest.get('id') != job['id']
                or manifest.get('device') != info['device'] or not isinstance(hashes, dict)
                or set(hashes) != set(_names(job))):
            raise ValueError('回传镜头、设备或帧清单不匹配')
        folder = child(run, 'shots', job['id'])
        frames = child(folder, 'frames')
        frames.mkdir(exist_ok=True)
        for name in _names(job):
            dest = child(frames, name)
            copy_checked(child(ready, 'frames', name), dest, _sha(hashes[name]),
                         max_bytes=4 * job['width'] * job['height'] + 1024**2)
            if not render.valid_png(dest, job['width'], job['height']):
                raise ValueError(f"回传图像损坏 {job['id']}/{name}")
        write_json(folder/'result.json', manifest)
    status(run, 'collected', device=info['device'])

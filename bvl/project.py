"""Declarative project schema, timeline and run snapshots."""
from datetime import datetime, timezone
from pathlib import Path
import secrets

from . import assets, scenes
from .storage import child, copy_checked, digest, identifier, read_json, write_json

RENDER = {'width': (16, 8192), 'height': (16, 8192), 'fps': (1, 240), 'samples': (1, 4096)}
AUDIO = {'.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac'}


def integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{name} 应为 {low} 到 {high} 的整数')
    return value


def check_render(settings):
    if not isinstance(settings, dict) or settings.keys() != RENDER.keys():
        raise ValueError('render 需包含 width、height、fps、samples')
    for key, bounds in RENDER.items():
        integer(settings[key], key, *bounds)
    if settings['width'] % 2 or settings['height'] % 2:
        raise ValueError('H.264 输出宽高应为偶数')


def text(value, name):
    if not isinstance(value, str) or not value.strip() or '\0' in value:
        raise ValueError(f'{name} 应为非空文字')


def plan(p):
    required = {'schema', 'id', 'version', 'title', 'render', 'shots'}
    if not required <= p.keys() or p.keys() - required - {'script', 'audio', 'require_approval', 'require_look', 'references'}:
        raise ValueError('项目字段缺失或包含未知字段，请对照 examples 下的 project.json')
    for key in ('require_approval', 'require_look'):
        if type(p.get(key, False)) is not bool:
            raise ValueError(key + ' 必须为布尔值')
    if 'references' in p:
        identifier(p['references'],55)
        if not p.get('require_look'):
            raise ValueError('指定参考时必须启用 require_look')
    integer(p['schema'], 'schema', 1, 1)
    identifier(p['id'])
    integer(p['version'], 'version', 1, 999999)
    text(p['title'], 'title')
    if 'script' in p:
        text(p['script'], 'script')
    if 'audio' in p:
        name = p['audio']
        text(name, 'audio')
        if (Path(name).suffix.lower() not in AUDIO or '\\' in name or ':' in name
                or any(part in ('', '.', '..') for part in name.split('/'))):
            raise ValueError('audio 应为项目内的相对音频路径')
    check_render(p['render'])
    if not isinstance(p['shots'], list) or not 1 <= len(p['shots']) <= 500:
        raise ValueError('请提供 1 至 500 个有序镜头')
    seen, timeline, total = set(), [], 0
    for shot in p['shots']:
        if not isinstance(shot, dict) or shot.keys() & RENDER.keys():
            raise ValueError('镜头应为一个对象，画质统一由 render 设置')
        key = identifier(shot.get('id'))
        if key in seen:
            raise ValueError(f'镜头编号重复 {key}')
        seen.add(key)
        n = integer(shot.get('frames'), 'frames', 1, 9999)
        for field in ('description', 'subtitle'):
            if field in shot:
                text(shot[field], field)
        scenes.validate({**shot, **p['render']})
        timeline.append({**shot, 'first': total + 1, 'last': total + n})
        total += n
    return {'title': p['title'], 'id': p['id'], 'version': p['version'],
            'require_approval': p.get('require_approval', False),
            'require_look': p.get('require_look', False),
            'render': p['render'], 'frames': total, 'seconds': total / p['render']['fps'],
            'timeline': timeline}


def source(path):
    p = read_json(path)
    plan(p)
    if 'audio' in p:
        audio = child(path.parent, *p['audio'].split('/'))
        if not audio.is_file() or not audio.stat().st_size:
            raise ValueError('音轨不存在或为空')
    return p


def asset_refs(p):
    refs = {}
    for shot in p['shots']:
        for ref, kind in scenes.layout.references(shot).items():
            if refs.setdefault(ref, kind) != kind:
                raise ValueError(f'资产在不同镜头中类型冲突 {ref}')
    return refs


def asset_hashes(records):
    return {ref: entry['sha256'] for ref, entry in records.items()}


def check_snapshot(run, p, expected):
    refs = asset_refs(p)
    if refs or 'assets' in expected:
        if asset_hashes(assets.verify(run, refs)) != expected.get('assets'):
            raise ValueError('资产快照不符合构建记录')


def preflight(p, root):
    result = plan(p)
    if 'references' in p:
        from .reference_gate import freeze
        result['reference_sets'] = freeze(root/'runs', p)
    refs = asset_refs(p)
    if not refs:
        return result
    entries = assets.verify(root, refs)
    for shot in p['shots']:
        for obj in shot.get('instances', ()):
            if 'detail' in obj:
                for ref in [obj['model'], obj.get('material')]:
                    if ref and scenes.layout.DETAIL.index(obj['detail']) < scenes.layout.DETAIL.index(entries[ref]['detail']):
                        raise ValueError(f"{shot['id']} 的 {ref} 不适合 {obj['detail']} 景别")
    result['assets'] = {ref: dict(kind=e['kind'], name=e['name'], sha256=e['sha256'],
                                  license=e['license'], usage=e['usage'], detail=e['detail'],
                                  bytes=sum(info['bytes'] for info in e['files'].values()))
                        for ref, e in entries.items()}
    return result


def create(path, runs):
    p = source(path)
    refs = asset_refs(p)
    checks = preflight(p, runs.parent) if refs or 'references' in p else {}
    if refs:
        planned = checks['assets']
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    run = child(runs, f"{p['id']}-v{p['version']}-{stamp}-{secrets.token_hex(4)}")
    run.mkdir(parents=True)
    if 'audio' in p:
        audio = child(path.parent, *p['audio'].split('/'))
        p['audio'] = 'audio' + audio.suffix.lower()
        copy_checked(audio, run / p['audio'], digest(audio))
    write_json(run / 'project.json', p)
    files = ['project.json']
    if 'audio' in p:
        files.append(p['audio'])
    snap = {name: digest(run / name) for name in files}
    snap['inspection'] = 1
    if 'references' in p:
        snap['reference_sets'] = checks['reference_sets']
    if refs:
        snap['assets'] = asset_hashes(assets.snapshot(runs.parent, run, refs))
        if snap['assets'] != asset_hashes(planned):
            raise ValueError('准备快照时资产已发生变化，请重新核验')
    write_json(run / 'snapshot.json', snap)
    return run


def load(run):
    expected = read_json(run / 'snapshot.json')
    if expected.get('project.json') != digest(run / 'project.json'):
        raise ValueError('项目快照已修改，请新建运行')
    p = source(run / 'project.json')
    if 'references' in p or 'reference_sets' in expected:
        from .reference_gate import verify
        verify(run.parent, p, expected)
    check_snapshot(run, p, expected)
    if 'audio' in p and expected.get(p['audio']) != digest(run / p['audio']):
        raise ValueError('音轨快照已修改')
    return p

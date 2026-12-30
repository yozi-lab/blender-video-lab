"""Immutable local asset revisions. No Blender imports, code loading or network calls."""
import hashlib
import json
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

from .storage import child, copy_checked, digest, identifier, lock, plain, read_json, write_json

_KINDS = ('model', 'pbr', 'hdri')
_UNITS = ('m', 'cm', 'mm')
_DETAIL = ('close', 'medium', 'wide')
_MAPS = ('base_color', 'roughness', 'metallic', 'normal')
_TEXTURES = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.webp'}
_FIELDS = {'id', 'version', 'kind', 'name', 'source', 'license', 'usage', 'unit',
           'detail', 'collection', 'files', 'sha256'}
_MAGIC = {'.png': (b'\x89PNG\r\n\x1a\n',), '.jpg': (b'\xff\xd8\xff',),
          '.jpeg': (b'\xff\xd8\xff',), '.tif': (b'II*\0', b'MM\0*'), '.tiff': (b'II*\0', b'MM\0*'),
          '.hdr': (b'#?RADIANCE', b'#?RGBE'), '.exr': (b'v/1\x01',),
          '.blend': (b'BLENDER', b'\x28\xb5\x2f\xfd', b'\x1f\x8b')}


def reference(ref):
    if not isinstance(ref, str) or not re.fullmatch(r'[a-z0-9_-]+@[1-9][0-9]{0,5}', ref):
        raise ValueError('资产编号须为 id@版本，例如 chair@1')
    identifier(ref.partition('@')[0])
    return ref


def _asset_id(ref):
    key, _, version = reference(ref).partition('@')
    return key, int(version)


def _fingerprint(record):
    body = {k: v for k, v in record.items() if k != 'sha256'}
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False,
                         allow_nan=False, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def _space(role):
    if role == 'model':
        return None
    if role == 'hdri':
        return 'Linear Rec.709'
    return 'sRGB' if role == 'base_color' else 'Non-Color'


def _source(path):
    # Only local plain files. Check directory components before following the final name.
    path = path.expanduser().absolute()
    if '..' in path.parts:
        raise ValueError('请提供不含 .. 的素材路径')
    for entry in reversed(path.parents):
        if str(entry) in ('/var', '/tmp') and entry.resolve() == Path('/private'+str(entry)):
            continue  # macOS system aliases for TMPDIR
        plain(entry)
    if not plain(path).is_file() or path.stat().st_size < 1:
        raise ValueError(f'素材缺失或为空 {path.name}')
    return path


def _reject_external(pairs):
    """Object-pairs hook also examines extension payloads and duplicate keys."""
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError('GLB 的 JSON 字段不能重复')
        if key == 'uri' and not (isinstance(value, str) and value.startswith('data:')
                                 and ';base64,' in value):
            raise ValueError('GLB 含外链，请将贴图与缓冲区内嵌后重新导出')
        data[key] = value
    return data


def _check_glb(stream, size):
    header = stream.read(20)
    if len(header) != 20:
        raise ValueError('GLB 文件头不完整')
    magic, version, length, n, kind = struct.unpack('<4sIII4s', header)
    if (magic != b'glTF' or version != 2 or length != size or kind != b'JSON'
            or not 0 < n <= min(size-20, 64*1024**2) or n % 4):
        raise ValueError('需要 GLB 2.0，JSON 区块须完整且不超过 64 MiB')
    try:
        data = json.loads(stream.read(n).decode('utf-8'), object_pairs_hook=_reject_external)
    except RecursionError as exc:
        raise ValueError('GLB 的 JSON 嵌套过深') from exc
    if (not isinstance(data, dict) or not isinstance(data.get('asset'), dict)
            or data['asset'].get('version') != '2.0'):
        raise ValueError('缺少 GLB 2.0 资产声明')
    binary = 0
    if stream.tell() != size:
        header = stream.read(8)
        if len(header) != 8:
            raise ValueError('GLB 二进制区块不完整')
        binary, kind = struct.unpack('<I4s', header)
        if kind != b'BIN\0' or stream.tell()+binary != size or binary % 4:
            raise ValueError('仅支持一个内嵌的 GLB 二进制区块')
    for section in ('buffers', 'images'):
        entries = data.get(section, [])
        if not isinstance(entries, list):
            raise ValueError('GLB 依赖列表无效')
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError('GLB 依赖项无效')
            if 'uri' in entry:
                continue  # data URI only, checked by the JSON hook
            if section == 'buffers':
                length = entry.get('byteLength')
                if index or type(length) is not int or not 0 < length <= binary:
                    raise ValueError('GLB 缺少内嵌缓冲区')
            elif type(entry.get('bufferView')) is not int:
                raise ValueError('GLB 贴图未内嵌')


def _check_header(path):
    suffix = path.suffix.lower()
    with path.open('rb') as stream:
        if suffix == '.glb':
            return _check_glb(stream, path.stat().st_size)
        header = stream.read(16)
        if suffix == '.webp':
            good = header.startswith(b'RIFF') and header[8:12] == b'WEBP'
        else:
            good = header.startswith(_MAGIC[suffix])
        if not good:
            raise ValueError(f'素材文件头与格式不符 {path.name}')


def _filename(role, suffix):
    formats = {'model': {'.glb', '.blend'}, 'hdri': {'.hdr', '.exr'}}.get(role, _TEXTURES)
    if suffix not in formats:
        raise ValueError(f'{role} 不支持此格式，可用 {sorted(formats)}')
    return role + suffix


def _text(value, name):
    if (not isinstance(value, str) or not value.strip() or len(value) > 1024
            or any(ord(c) < 32 for c in value)):
        raise ValueError(f'资产 {name} 需要非空、无控制字符且不超过 1024 字的说明')


def _validate(record, ref):
    key, version = _asset_id(ref)
    if (set(record) != _FIELDS or record['id'] != key or type(record['version']) is not int
            or record['version'] != version or record['unit'] not in _UNITS
            or record['detail'] not in _DETAIL or not isinstance(record['files'], dict)):
        raise ValueError(f'资产版本、字段或单位无效 {ref}')
    for field in ('source', 'name', 'license', 'usage'):
        _text(record[field], field)
    files, kind = record['files'], record['kind']
    if kind == 'pbr':
        if 'base_color' not in files or files.keys()-set(_MAPS):
            raise ValueError('PBR 必须有 base_color，且只能搭配已知贴图')
    elif kind not in ('hdri', 'model') or set(files) != {kind}:
        raise ValueError('资产类别与文件不符')
    for role, info in files.items():
        if (not isinstance(info, dict) or set(info) != {'file', 'bytes', 'sha256', 'color_space'}
                or not isinstance(info['file'], str) or info['color_space'] != _space(role)
                or type(info['bytes']) is not int or info['bytes'] < 1
                or not isinstance(info['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', info['sha256'])
                or info['file'] != _filename(role, Path(info['file']).suffix)):
            raise ValueError(f'资产文件信息无效 {ref}/{role}')
    if kind == 'model' and files['model']['file'] == 'model.blend':
        _text(record['collection'], 'collection')
    elif record['collection'] is not None:
        raise ValueError('只有 .blend 模型可指定集合')
    if record['sha256'] != _fingerprint(record):
        raise ValueError(f'资产登记摘要不符 {ref}')


def _read(folder, ref, *, media):
    record = read_json(child(folder, 'asset.json'))
    _validate(record, ref)
    if media:
        for info in record['files'].values():
            path = child(folder, info['file'])
            if not path.is_file() or path.stat().st_size != info['bytes'] or digest(path) != info['sha256']:
                raise ValueError(f"资产缺失或已变动 {ref}/{info['file']}")
            _check_header(path)
    return record


def verify(root, refs):
    """root is the repository or a frozen run. A mapping additionally checks kinds."""
    if isinstance(refs, str):
        refs = [refs]
    records = {}
    for ref in sorted({reference(r) for r in refs}):
        record = _read(child(root, 'assets', ref), ref, media=True)
        if isinstance(refs, dict) and record['kind'] != refs[ref]:
            raise ValueError(f'资产类型不符 {ref}，镜头需要 {refs[ref]}')
        records[ref] = record
    return records


def snapshot(root, run, refs):
    """Publish only the requested revisions as a fresh, self-contained directory."""
    records = verify(root, refs)
    if not records:
        return {}
    target = child(run, 'assets')
    if target.exists():
        raise ValueError('运行的资产快照已存在')
    with TemporaryDirectory(dir=run, prefix='.assets-') as temp:
        stage = Path(temp)
        for ref, record in records.items():
            dest = stage/ref
            dest.mkdir()
            for info in record['files'].values():
                name = info['file']
                copy_checked(child(root, 'assets', ref, name), dest/name, info['sha256'])
            write_json(dest/'asset.json', record)
        stage.rename(target)
    return records


def _add(library, args):
    key, version = _asset_id(args.ref)
    kind = 'model' if args.model else 'hdri' if args.hdri else 'pbr'
    files = {role: getattr(args, role) for role in ('model', 'hdri', *_MAPS) if getattr(args, role)}
    if kind != 'pbr' and len(files) > 1:
        raise ValueError('模型或环境不能混入材质贴图')
    target = child(library, args.ref)
    library.mkdir(exist_ok=True)
    with lock(library), TemporaryDirectory(dir=library, prefix='.asset-') as temp:
        if target.exists():
            raise FileExistsError(f'资产 {args.ref} 已登记，请使用新版本号')
        stage = Path(temp)
        record = dict(id=key, version=version, kind=kind, name=args.name, source=args.source,
                      license=args.license, usage=args.usage, unit=args.unit, detail=args.detail,
                      collection=args.collection, files={})
        for role, path in files.items():
            name = _filename(role, path.suffix.lower())
            source = _source(path)
            _check_header(source)
            sha = digest(source)
            copy_checked(source, stage/name, sha)
            record['files'][role] = dict(file=name, bytes=(stage/name).stat().st_size,
                                         sha256=sha, color_space=_space(role))
        record['sha256'] = _fingerprint(record)
        write_json(stage/'asset.json', record)
        # copy_checked already digested the destination; reread just the catalog.
        _read(stage, args.ref, media=False)
        stage.rename(target)
    return record


def _swatch(root, refs):
    import os
    import subprocess
    from . import render, tools
    records = verify(root, refs)
    folder = child(root, 'assets', 'catalog')
    outputs = []
    for ref, record in records.items():
        if record['kind'] not in ('hdri', 'pbr'):
            raise ValueError(f'{ref} 是模型，请使用独立静帧作为缩略图')
        dest = child(folder, ref+'.png')
        if dest.exists():
            raise FileExistsError(f'缩略图已存在，保留原图 {dest.name}')
        outputs.append(dest)
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder, prefix='.swatch-') as temp:
        command = [tools.blender(), '--background', '--factory-startup', '--disable-autoexec',
                   '--python-exit-code', '1', '--python', str(Path(__file__).with_name('swatch.py').resolve()),
                   '--', str(root.absolute()), str(Path(temp).absolute()), *records]
        try:
            subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'Blender 静态缩略图生成失败，退出码 {exc.returncode}') from exc
        for dest in outputs:
            if not render.valid_png(child(Path(temp), dest.name), 560, 315):
                raise ValueError(f'缩略图缺失或无效 {dest.name}')
        for dest in outputs:
            os.link(Path(temp)/dest.name, dest)  # Do not replace a concurrent thumbnail.
    return {'images': [str(dest) for dest in outputs]}


def register_parser(commands):
    main = commands.add_parser('assets', help='本地模型、PBR 和环境资产库')
    actions = main.add_subparsers(dest='asset_action', required=True)
    add = actions.add_parser('add', help='登记新的不可变版本')
    add.add_argument('ref', help='资产编号，例如 camera@1')
    for key in ('name', 'source', 'license', 'usage'):
        add.add_argument('--'+key, required=True)
    add.add_argument('--detail', choices=_DETAIL, default='medium', help='最近适用景别')
    add.add_argument('--unit', choices=_UNITS, default='m', help='每个模型单位代表的实际长度')
    add.add_argument('--collection', help='.blend 内需导入的集合全名')
    kind = add.add_mutually_exclusive_group(required=True)
    kind.add_argument('--model', type=Path)
    kind.add_argument('--base-color', type=Path)
    kind.add_argument('--hdri', type=Path)
    for role in _MAPS[1:]:
        add.add_argument('--'+role, type=Path)
    show = actions.add_parser('show', help='核验并显示一个资产的完整信息')
    show.add_argument('ref')
    check = actions.add_parser('check', help='核验指定版本，省略编号核验整个库')
    check.add_argument('refs', nargs='*')
    actions.add_parser('catalog', help='全库核验并刷新离线资产浏览页')
    actions.add_parser('swatch', help='启动 Blender 为指定 PBR/HDRI 渲染静态缩略图').add_argument(
        'refs', nargs='+', metavar='id@版本')
    browse = actions.add_parser('list', help='列出登记信息，不扫描媒体内容')
    browse.add_argument('--query', default='')
    browse.add_argument('--kind', choices=_KINDS)
    browse.add_argument('--detail', choices=_DETAIL)


def command(root, args):
    library = child(root, 'assets')
    if args.asset_action == 'swatch':
        return _swatch(root, args.refs)
    if args.asset_action == 'add':
        return _add(library, args)
    if args.asset_action == 'show':
        return verify(root, [args.ref])[args.ref]
    if args.asset_action == 'check' and args.refs:
        return {'verified': list(verify(root, args.refs))}
    refs = sorted((p.name for p in library.iterdir() if '@' in p.name and not p.name.startswith('.')),
                  key=_asset_id) if library.exists() else []
    if args.asset_action == 'check':
        return {'verified': list(verify(root, refs))}
    if args.asset_action == 'catalog':
        from .catalog import publish
        records = verify(root, refs)
        return publish(library, {ref: records[ref] for ref in refs})
    result = []
    for ref in refs:
        record = _read(child(library, ref), ref, media=False)
        if args.kind and record['kind'] != args.kind:
            continue
        if args.detail and record['detail'] != args.detail:
            continue
        search = [ref, *(record[k] for k in ('name', 'source', 'license', 'usage'))]
        if args.query.casefold() in ' '.join(search).casefold():
            result.append(dict(ref=ref, **record))
    return {'assets': result}

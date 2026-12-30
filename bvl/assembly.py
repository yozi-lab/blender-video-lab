"""Independent, data-only component packages with a common metre-based interface."""
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import parts, tools
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json


def _fields(row, required, optional=()):
    if (not isinstance(row, dict) or not set(required) <= row.keys()
            or row.keys() - set(required) - set(optional)):
        raise ValueError(f'请核对字段，必填 {required}，可选 {optional}')


def _list(rows, low, high):
    if not isinstance(rows, list) or not low <= len(rows) <= high:
        raise ValueError(f'需要含 {low} 至 {high} 项的数组')
    return rows


def _value(x, scale):
    if type(x) not in (float, int) or not -10000000 <= x <= 10000000 or abs(x*scale) > 10000:
        raise ValueError('尺寸或角度超限')
    return x*scale


def _xyz(vec, scale):
    return [_value(x, scale) for x in _list(vec, 3, 3)]


def _rotation(row):
    return _xyz(row.get('rotation', [0,0,0]), math.pi/180)


def _modules(team):
    _fields(team, ('units','modules'), ('joints',))
    if team['units'] not in tuple(parts.SCALES):
        raise ValueError('单位必须为 m、cm 或 mm')
    scale = parts.SCALES[team['units']]
    modules = {}
    for item in _list(team['modules'], 1, 128):
        _fields(item, ('id','owner','origin'), ('parent','rotation','visible_frames'))
        key = identifier(item['id'], 24)
        parent, frames = item.get('parent'), item.get('visible_frames')
        if key in modules or ('parent' in item and (not isinstance(parent,str)
                or not 0 < len(parent.encode()) <= 255 or '\0' in parent)):
            raise ValueError(f'{key} 模块重复或父对象名不合法')
        if 'visible_frames' in item:
            if (any(type(n) is not int for n in _list(frames, 2, 2))
                    or not 1 <= frames[0] <= frames[1] <= 9999):
                raise ValueError('可见帧必须是连续帧段 [起点, 终点]')
        modules[key] = dict(owner=identifier(item['owner'], 64), origin=_xyz(item['origin'],scale),
                            parent=parent, rotation=_rotation(item), visible_frames=frames)
    return modules


def _part(item, scale):
    schema = {'box':('size',), 'cylinder':('size',),
              'mesh':('vertices','faces'), 'tube':('points','radius')}
    if not isinstance(item,dict) or item.get('shape') not in tuple(schema):
        raise ValueError('不支持的部件形状')
    shape = item['shape']
    _fields(item, ('id','shape','material') + schema[shape],
            ('center','rotation') if shape=='tube' else ('center','rotation','bevel'))
    if item['material'] not in tuple(parts.PRESETS):
        raise ValueError('使用 parts materials 中的材质')
    p = dict(shape=shape, material=item['material'], rotation=_rotation(item),
             center=_xyz(item.get('center',[0,0,0]),scale))
    if shape == 'tube':
        points = [_xyz(v,scale) for v in _list(item['points'],2,8192)]
        radius = _value(item['radius'],scale)
        if radius < 1e-5 or any(math.dist(a,b)<1e-5 for a,b in zip(points,points[1:])):
            raise ValueError('管径太小或路径包含重合邻点')
        return dict(p, points=points, radius=radius)
    if shape == 'mesh':
        vertices = [_xyz(v,scale) for v in _list(item['vertices'],3,32768)]
        faces = _list(item['faces'],1,32768)
        for face in faces:
            if (any(type(i) is not int or not 0 <= i < len(vertices)
                    for i in _list(face,3,4096)) or len(set(face)) != len(face)):
                raise ValueError('网格面索引重复或超出范围')
        p.update(vertices=vertices, faces=faces)
    else:
        size = _xyz(item['size'],scale)
        if min(size)<1e-5 or (shape=='cylinder' and size[0]!=size[1]):
            raise ValueError('检查长宽高和圆柱直径')
        p.update(size=size)
    bevel = _value(item.get('bevel',0),scale)
    if bevel < 0 or ('size' in p and 2*bevel >= min(p['size'])):
        raise ValueError('倒角无效')
    return dict(p, bevel=bevel)


def _transform(xyz, angles, offset):
    (x,y,z), (a,b,c) = xyz, angles
    cos, sin = math.cos, math.sin
    y,z = y*cos(a)-z*sin(a), y*sin(a)+z*cos(a)
    z,x = z*cos(b)-x*sin(b), z*sin(b)+x*cos(b)
    x,y = x*cos(c)-y*sin(c), x*sin(c)+y*cos(c)
    return [v+t for v,t in zip((x,y,z),offset)]


def _anchor(endpoint, modules, scale):
    name, *coords = _list(endpoint,4,4)
    if not isinstance(name,str) or name.count('.') != 1:
        raise ValueError('接口须引用 模块.零件')
    key, part = name.split('.')
    module = modules[key]
    p = module['parts'][part]
    local = _xyz(coords,scale)
    point = _transform(local,p['rotation'],p['center'])
    return [name,*local], _transform(point,module['rotation'],module['origin']), module['parent']


def plan(file):
    team = read_json(file)
    modules = _modules(team)
    scale = parts.SCALES[team['units']]
    count = 0
    for key, module in modules.items():
        source = child(file.parent,key+'.json')
        packet = read_json(source)
        _fields(packet, ('id','owner','parts'))
        if packet['id'] != key or packet['owner'] != module['owner']:
            raise ValueError(f'{key} 模块身份或分工不符')
        items = module['parts'] = {}
        for row in _list(packet['parts'],1,1024):
            item = _part(row, scale)
            pid = identifier(row['id'],24)
            if pid in items:
                raise ValueError(f'{key} 零件名重复 {pid}')
            items[pid] = item
            count += 1
            if count > 2048:
                raise ValueError('最多装配 2048 个零件')
    joints = []
    for joint in _list(team.get('joints',[]),0,2048):
        _fields(joint, ('a','b','gap'))
        a,x,left = _anchor(joint['a'],modules,scale)
        b,y,right = _anchor(joint['b'],modules,scale)
        low,high = [_value(v,scale) for v in _list(joint['gap'],2,2)]
        distance = math.dist(x,y)
        if (left != right or a[0] == b[0] or not 0 <= low <= high
                or not low-1e-9 <= distance <= high+1e-9):
            raise ValueError(f'{a[0]} 和 {b[0]} 接口坐标系不一致或超差，实算 {distance:.7f} m')
        joints.append(dict(a=a,b=b,gap=[low,high],distance_m=distance))
    return dict(modules=modules, joints=joints)


def rebuild(old, new, key):
    def frozen(job):
        if key not in job['modules']:
            raise ValueError('重建目标不在原装配或新装配中')
        return (dict(job['modules'], **{key:dict(job['modules'][key],parts=None)}),
                [dict(j,distance_m=None) for j in job['joints']])
    if frozen(old) != frozen(new):
        raise ValueError('装配接口、分工或其他模块发生变化，请完整构建')
    if old == new:
        raise ValueError('模块没有变化')


def split(root, name, file):
    team = read_json(file)
    modules = _modules(team)
    dest = child(root, identifier(name,64))
    root.mkdir(parents=True, exist_ok=True)
    if file.stem in modules or 'team' in modules:
        raise ValueError('模块名与分工文件名冲突')
    with lock(root), TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        write_json(work/'team.json',team)
        for key,module in modules.items():
            write_json(work/(key+'.json'),dict(id=key,owner=module['owner'],parts=[]))
        if dest.exists():
            raise FileExistsError(dest)
        work.rename(dest)
    return dict(folder=str(dest),owners={k:m['owner'] for k,m in modules.items()})


SCRIPT = Path(__file__).with_name('assembly_blender.py')
FILES = ('scene.blend','job.json','measured.json')


def check(folder):
    receipt = read_json(child(folder,'receipt.json'))
    if receipt['files'] != {n:digest(child(folder,n)) for n in FILES}:
        raise ValueError('装配工程或测量记录已变化')
    return dict(receipt,scene=str(folder/'scene.blend'))


def _run(action, folder):
    subprocess.run([tools.blender(),'-b','--factory-startup','--disable-autoexec',
                    '--python-exit-code','1','-P',str(SCRIPT),'--',action,str(folder.resolve())],
                   cwd=folder, check=True, stdout=subprocess.DEVNULL)


def build(root, args, model):
    if bool(args.from_run) != bool(args.module):
        raise ValueError('局部重建同时指定 --from-run 与 --module')
    dest = child(root,identifier(args.name,64))
    root.mkdir(parents=True, exist_ok=True)
    with lock(root), TemporaryDirectory(dir=root) as tmp:
        if dest.exists():
            raise FileExistsError(dest)
        work = Path(tmp)
        base, make, remove = args.base, list(model['modules']), []
        if args.from_run:
            prior = child(root,identifier(args.from_run,64))
            old = check(prior)
            before = json.loads((prior/'job.json').read_bytes())['model']
            rebuild(before, model, args.module)
            make = [args.module]
            remove = list(before['modules'][args.module]['parts'])
            base = prior/'scene.blend'
        if base and base.suffix.lower() != '.blend':
            raise ValueError('请指定可信的已打包 .blend 文件')
        sha = old['files']['scene.blend'] if args.from_run else (digest(base) if base else None)
        if base:
            copy_checked(base,work/'base.blend',sha)
        job = dict(model=model, make=make, remove=remove, base_sha=sha)
        # Each input packet is size-limited separately. A merged job can exceed 4 MiB.
        (work/'job.json').write_text(json.dumps(job,allow_nan=False),encoding='utf8')
        _run('build', work)
        _run('inspect', work)
        if base:
            (work/'base.blend').unlink()
        report = read_json(work/'measured.json')
        if args.from_run:
            before = read_json(prior/'measured.json')
            for key,values in before['modules'].items():
                if key != args.module and report['modules'][key] != values:
                    raise ValueError(f'未选择模块 {key} 实测发生变化')
        write_json(work/'receipt.json',dict(base_sha=sha,rebuilt=make,
                   files={n:digest(work/n) for n in FILES}))
        if dest.exists():
            raise FileExistsError(dest)
        work.rename(dest)
    return check(dest)


def register(commands):
    sub = commands.add_parser('assembly',help='分工、装配与模块替换').add_subparsers(
        dest='assembly_action',required=True)
    sub.add_parser('plan').add_argument('file',type=Path)
    sub.add_parser('check').add_argument('name')
    split_cmd = sub.add_parser('split')
    split_cmd.add_argument('file',type=Path)
    split_cmd.add_argument('--name',required=True)
    b = sub.add_parser('build')
    b.add_argument('file',type=Path)
    b.add_argument('--name',required=True)
    source = b.add_mutually_exclusive_group()
    source.add_argument('--base',type=Path)
    source.add_argument('--from-run')
    b.add_argument('--module')


def command(runs, args):
    root = child(runs,'assemblies')
    if args.assembly_action == 'split':
        return split(child(runs,'assignments'),args.name,args.file)
    if args.assembly_action == 'check':
        return check(child(root,identifier(args.name,64)))
    model = plan(args.file)
    if args.assembly_action == 'plan':
        return model
    return build(root,args,model)

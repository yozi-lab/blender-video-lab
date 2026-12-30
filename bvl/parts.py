"""Metric assembly plans and isolated builds. Blender code lives in parts_blender."""
from pathlib import Path
import math
import subprocess
from tempfile import TemporaryDirectory

from . import tools
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json

# Linear albedo, metallic fraction, roughness interval, variation wavelength and bump in metres.
PRESETS = {
    'wet_stone': ((.115, .126, .141), 0., (.18, .59), .135, .0024),
    'lacquer': ((.32, .018, .012), .07, (.20, .38), .034, .000105),
    'snow': ((.76, .842, .913), 0., (.54, .84), .025, .00076),
    'brass': ((.63, .342, .113), .96, (.18, .46), .016, .000075),
    'steel': ((.25, .287, .314), .94, (.27, .58), .032, .00017),
    'rubber': ((.019, .022, .023), 0., (.47, .72), .006, .000082),
}
SCALES = {'m': 1., 'cm': .01, 'mm': .001}
SCRIPT = Path(__file__).with_name('parts_blender.py')


def _length(value, scale):
    if type(value) not in (int,float) or not -1000000 <= value <= 1000000:
        raise ValueError('长度应为有限数值')
    result = value * scale
    if abs(result) > 100:
        raise ValueError('单项长度不能超过 100 米')
    return result


def _vec(values, scale, count=3):
    if not isinstance(values,list) or len(values) != count:
        raise ValueError(f'需要 {count} 个长度')
    return [_length(v,scale) for v in values]


def _overlap(a,b,skip=None):
    """Axial solids, ignoring bevels. Positive area required on the mating face."""
    distance = [abs(x-y) for x,y in zip(a['world'],b['world'])]
    if skip in (0,1) or a['shape'] == b['shape'] == 'box':
        return all(distance[i] < (a['size'][i]+b['size'][i])/2 - 1e-9
                   for i in range(3) if i != skip)
    if skip != 2 and distance[2] >= (a['size'][2]+b['size'][2])/2 - 1e-9:
        return False
    circle, other = (a,b) if a['shape'] == 'cylinder' else (b,a)
    radius = circle['size'][0]/2
    if other['shape'] == 'cylinder':
        radius += other['size'][0]/2
    else:
        distance = [max(0,distance[i]-other['size'][i]/2) for i in range(2)]
    return math.hypot(*distance[:2]) < radius - 1e-9


def _fit(key, part, parent):
    axis = 'xyz'.index(part['face'][1])
    if axis != 2 and 'cylinder' in (part['shape'],parent['shape']):
        raise ValueError(f'{key} 圆柱只支持端面装配')
    direction = 1 if part['face'][0]=='+' else -1
    delta = direction*(part['world'][axis]-parent['world'][axis])
    gap = delta - (part['size'][axis]+parent['size'][axis])/2
    low,high = part['gap']
    def footprint(item):
        return dict(item, size=[s-2*item['bevel'] for s in item['size']])
    if not low - 1e-9 <= gap <= high + 1e-9 or not _overlap(footprint(part),footprint(parent),axis):
        raise ValueError(f'{key} 接触面错位或间隙超限，实算 {gap*1000:.4f} mm')
    return gap


def plan(spec):
    if set(spec) != {'units','parts'} or spec['units'] not in tuple(SCALES):
        raise ValueError('需提供 units (m/cm/mm) 和 parts')
    scale, rows = SCALES[spec['units']], spec['parts']
    if not isinstance(rows,list) or not 1 <= len(rows) <= 512:
        raise ValueError('每个装配含 1 到 512 件零件')
    parts = {}
    for row in rows:
        required = {'id','size','center','material','shape'}
        if parts:
            required.update(('parent','face','gap'))
        if not isinstance(row,dict) or set(row)-{'bevel'} != required:
            raise ValueError('请按父件在前、子件在后的顺序填写完整零件清单')
        key = identifier(row['id'])
        shape = row['shape']
        if (key in parts or shape not in ('box','cylinder')
                or row['material'] not in tuple(PRESETS)):
            raise ValueError(f'{key} 名称重复、形状或材料无效')
        size = _vec(row['size'],scale)
        bevel = _length(row.get('bevel',0),scale)
        if (min(size) < .0001 or not 0 <= bevel < min(size)/2
                or (shape=='cylinder' and size[0]!=size[1])):
            raise ValueError(f'{key} 尺寸、直径或倒角不合法')
        local = _vec(row['center'],scale)
        item = dict(shape=shape, material=row['material'], size=size, bevel=bevel,
                    parent=None, world=local)
        if parts:
            parent = identifier(row['parent'])
            gap,face = _vec(row['gap'],scale,2),row['face']
            if (parent not in parts or face not in ('+x','-x','+y','-y','+z','-z')
                    or not 0 <= gap[0] <= gap[1]):
                raise ValueError(f'{key} 父件、装配面或间隙范围无效')
            world = [x+y for x,y in zip(local,parts[parent]['world'])]
            if max(map(abs,world)) > 100:
                raise ValueError(f'{key} 超过道具坐标范围')
            item.update(parent=parent,world=world,gap=gap,face=face)
            item['gap_m'] = _fit(key,item,parts[parent])
            for name,other in parts.items():
                if _overlap(item,other):
                    raise ValueError(f'{key} 与 {name} 发生穿插')
        parts[key] = item
    return parts


def select(plan, key):
    if key not in plan:
        raise ValueError(f'零件不存在 {key}')
    result = {key:plan[key]}
    for k, item in plan.items():
        if item['parent'] in result:
            result[k] = item
    return result


def rebuild_ids(before, after, key):
    """Limit edits to the selected subtree, preserving its original attachment."""
    original, revised = select(before,key),select(after,key)
    if (original[key]['parent'] != revised[key]['parent'] or
            {k:v for k,v in before.items() if k not in original} !=
            {k:v for k,v in after.items() if k not in revised}):
        raise ValueError('选择范围外有改动，请改选公共父件或做完整构建')
    if original == revised:
        raise ValueError('所选部件未发生变化')
    return list(revised)


def verify(plan, measured):
    if not isinstance(measured,dict) or measured.keys()!=plan.keys():
        raise ValueError('工程与清单零件数或名称不符')
    for key, item in plan.items():
        actual = measured[key]
        for field in ('size','world'):
            values = _vec(actual[field],1)
            if any(abs(x-y) > .00002 for x,y in zip(item[field], values)):
                raise ValueError(f'{key} 实测 {field} 超出 0.02 mm')
        if item['parent']:
            parent = measured[item['parent']]
            axis = 'xyz'.index(item['face'][1])
            gap = (abs(actual['world'][axis]-parent['world'][axis]) -
                   (actual['size'][axis]+parent['size'][axis])/2)
            if not item['gap'][0]-.00002 <= gap <= item['gap'][1]+.00002:
                raise ValueError(f'{key} 实测间隙超差')
        if actual['parent'] != item['parent'] or actual['material'] != item['material']:
            raise ValueError(f'{key} 父件或材质不符')


def _run(folder, action):
    subprocess.run([tools.blender(), '-b','--factory-startup','--disable-autoexec',
                    '--python-exit-code','1','-P',str(SCRIPT),'--',action,str(folder.resolve())],
                   check=True, cwd=folder,stdout=subprocess.DEVNULL)


FILES = ('scene.blend','spec.json','job.json','measured.json')


def check(folder):
    receipt = read_json(child(folder,'receipt.json'))
    if receipt['files'] != {name:digest(child(folder,name)) for name in FILES}:
        raise ValueError('零件工程或记录发生变化')
    job = read_json(child(folder,'job.json'))
    verify(job['parts'],read_json(child(folder,'measured.json')))
    return dict(receipt,scene=str(folder/'scene.blend'))


def build(root, args, spec, assembly):
    full = not args.part or bool(args.from_run)
    selected = select(assembly,args.part) if args.part else assembly
    if args.from_run and not args.part:
        raise ValueError('局部重建需同时指定 --part')
    dest = child(root, identifier(args.name))
    if dest.exists():
        raise FileExistsError(dest)
    root.mkdir(parents=True,exist_ok=True)
    with lock(root), TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        job = dict(parts=assembly if full else selected, make=list(selected), remove=[])
        if args.from_run:
            prior = child(root,identifier(args.from_run))
            old = check(prior)
            if not old['full']:
                raise ValueError('只能从完整装配重建')
            before = plan(read_json(child(prior,'spec.json')))
            job['make'] = rebuild_ids(before,assembly,args.part)
            job['remove'] = list(select(before,args.part))
            job['base_sha'] = old['files']['scene.blend']
            copy_checked(child(prior,'scene.blend'),work/'base.blend',job['base_sha'])
        elif args.part:
            job['parts'][args.part] = dict(selected[args.part],parent=None)
        write_json(work/'spec.json',spec)
        write_json(work/'job.json',job)
        _run(work,'build')
        if args.from_run:
            (work/'base.blend').unlink()
        _run(work,'inspect')
        verify(job['parts'],read_json(work/'measured.json'))
        write_json(work/'receipt.json',dict(full=full, rebuilt=job['make'],
                   files={name:digest(work/name) for name in FILES}))
        if dest.exists():
            raise FileExistsError(dest)
        work.rename(dest)
    return check(dest)


def register(commands):
    parser = commands.add_parser('parts',help='尺寸清单、装配检查和独立零件工程')
    sub = parser.add_subparsers(dest='parts_action',required=True)
    sub.add_parser('materials')
    sub.add_parser('check').add_argument('name')
    sub.add_parser('plan').add_argument('file',type=Path)
    b = sub.add_parser('build')
    b.add_argument('file',type=Path)
    b.add_argument('--name',required=True)
    b.add_argument('--part',help='仅试制该零件和下属部件')
    b.add_argument('--from-run',help='在已有完整装配的副本中仅替换所选部件')


def command(runs, args):
    root = child(runs,'parts')
    if args.parts_action == 'materials':
        return {k:dict(color=v[0],metal=v[1],roughness=v[2],texture_m=v[3],bump_m=v[4])
                for k,v in PRESETS.items()}
    if args.parts_action == 'check':
        return check(child(root,identifier(args.name)))
    spec = read_json(args.file)
    assembly = plan(spec)
    if args.parts_action == 'plan':
        return assembly
    return build(root,args,spec,assembly)

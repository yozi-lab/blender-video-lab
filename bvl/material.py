"""Offline PBR studies, always in a fresh workspace. No edits to shots or user profiles."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import assets, hardware, render, tools
from .storage import child, digest, identifier, lock, read_json, write_json

PRESETS = ('gold','silver','copper','iron','aluminum','chrome','titanium','brass',
           'plastic','rubber','wood','concrete','glass','water','skin','fabric','paint','ceramic')
LAYERS = ('wear','grime','dust','rust')
IMAGES = ('neutral.png','grazing.png')
FILES = (*IMAGES,'material.blend','recipe.json','inspection.json')
SCRIPT = Path(__file__).with_name('material_blender.py')


def register(commands):
    cmd = commands.add_parser('material', help='创建 PBR 材质试样，重开工程并在两种灯光下试渲')
    cmd.add_argument('name')
    mode = cmd.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preset',choices=PRESETS,help='内置 Principled BSDF 起点')
    mode.add_argument('--asset',help='使用已登记的 PBR 版本，如 oak@1')
    mode.add_argument('--check',action='store_true',help='只复核已有试样的文件与记录')
    cmd.add_argument('--color',nargs=3,type=float,metavar=('R','G','B'),help='预设底色，sRGB 0–1')
    cmd.add_argument('--roughness',type=float,help='预设粗糙度，0–1')
    cmd.add_argument('--dx-normal',action='store_true',help='已有资产使用 DirectX 法线，翻转绿色通道')
    cmd.add_argument('--tile',type=float,help='纹理 UV 平铺倍率，0.01–100')
    for key in LAYERS:
        cmd.add_argument('--'+key,type=float,help='表面效果强度，0–1')


def _recipe(args):
    layers = {k:getattr(args,k) or 0.0 for k in LAYERS}
    values = list(layers.values()) + (args.color or [])
    if args.roughness is not None:
        values.append(args.roughness)
    if not all(0 <= v <= 1 for v in values):
        raise ValueError('颜色、粗糙度和表面效果须在 0 到 1 之间')
    if args.asset is not None:
        assets.reference(args.asset)
        if args.color or args.roughness is not None:
            raise ValueError('使用已登记的贴图时不覆盖底色或粗糙度')
    elif args.dx_normal or args.tile is not None:
        raise ValueError('--dx-normal 和 --tile 仅适用于贴图资产')
    if args.tile is not None and not .01 <= args.tile <= 100:
        raise ValueError('--tile 应为 0.01 到 100 之间')
    return dict(schema=1, name=args.name, preset=args.preset, asset=args.asset,
                color=args.color, roughness=args.roughness, layers=layers,
                dx_normal=args.dx_normal, tile=args.tile or 1., maps={})


def _validate_files(folder):
    for name in IMAGES:
        if not render.valid_png(child(folder,name), 720, 540):
            raise ValueError('材质灯光试帧缺失或损坏 ' + name)
    if digest(folder/IMAGES[0]) == digest(folder/IMAGES[1]):
        raise ValueError('两个光位的试帧文件完全相同')
    if not child(folder,'material.blend').stat().st_size:
        raise ValueError('材质工程文件为空')
    report = read_json(child(folder,'inspection.json'))
    recipe = read_json(child(folder,'recipe.json'))
    if (report.get('material') != 'BVL_'+recipe['name'] or not report.get('reopened')
            or report.get('packed_maps') != sorted(recipe['maps'])):
        raise ValueError('重开记录与材质不一致')
    return {f:digest(child(folder,f)) for f in FILES}


def check(folder):
    record = read_json(child(folder,'receipt.json'))
    if (record.get('name') != folder.name or record.get('files') != _validate_files(folder)
            or read_json(folder/'recipe.json')['name'] != folder.name):
        raise ValueError('材质文件或试渲记录已改变')
    return dict(verified=True, name=folder.name, blender=record['blender'],
                blend=str(folder/'material.blend'), images=[str(folder/n) for n in IMAGES],
                inspection=read_json(folder/'inspection.json'))


def _blender(work, phase):
    result = work/'output'
    cmd = [tools.blender(), '-b', '--factory-startup', '--offline-mode', '--disable-autoexec']
    if phase == 'inspect':
        cmd.append(str(result/'material.blend'))
    cmd += ['--python-exit-code','1','-P',str(SCRIPT),'--',phase,str(work)]
    try:
        subprocess.run(cmd, check=True, cwd=work, env=hardware.isolated_env(work/'profile'),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    except subprocess.CalledProcessError as exc:
        detail = exc.stdout.decode('utf-8',errors='replace')[-1400:]
        raise RuntimeError('Blender 材质检查失败 ' + detail) from exc


def command(root,args):
    parent = child(root,'runs','materials')
    dest = child(parent,identifier(args.name))
    if args.check:
        if (args.color or args.roughness is not None or args.dx_normal or args.tile is not None
                or any(getattr(args,k) is not None for k in LAYERS)):
            raise ValueError('--check 不能同时传入创建参数')
        return check(dest)
    recipe = _recipe(args)
    if dest.exists():
        raise FileExistsError(dest)
    parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=parent,prefix='.study-') as temp:
        work = Path(temp).resolve()
        out = work/'output'
        out.mkdir()
        if args.asset:
            item = assets.snapshot(root,work,{args.asset:'pbr'})[args.asset]
            if args.dx_normal and 'normal' not in item['files']:
                raise ValueError('--dx-normal 需要法线贴图')
            recipe.update(asset_sha256=item['sha256'],
                          maps={role:f['file'] for role,f in item['files'].items()})
        release = tools.version()
        write_json(out/'recipe.json',recipe)
        _blender(work,'build')
        before = digest(out/'material.blend')
        if args.asset:
            # Reopening must not be able to find the original staging textures.
            (work/'assets').rename(work/'hidden-inputs')
        _blender(work,'inspect')
        files = _validate_files(out)
        if before != files['material.blend'] or read_json(out/'recipe.json') != recipe:
            raise ValueError('材质重开期间工程或参数已改变')
        write_json(out/'receipt.json',dict(name=args.name,blender=release,files=files))
        with lock(parent):
            if dest.exists():
                raise FileExistsError(dest)
            out.rename(dest)
    return check(dest)

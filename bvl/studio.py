"""Keep optional add-ons separate from the user's normal Blender configuration."""
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory

from . import hardware, tools
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json

ADDONS = {'shot-desk': 'bvl_shot_desk', 'node-wrangler': 'node_wrangler', 'rigify': 'rigify'}
SOURCE = Path(__file__).resolve().parents[1]/'addons/bvl_shot_desk.py'


def _selection(names):
    if not names or any(key not in ADDONS for key in names):
        raise ValueError('请从 setup --help 选择插件')
    return list(dict.fromkeys(names))


def _receipt(names):
    return {'schema': 1, 'addons': _selection(names),
            'shot_desk_sha256': digest(SOURCE) if 'shot-desk' in names else None}


def _copy(root, receipt):
    sha = receipt['shot_desk_sha256']
    return child(root, '.local', 'addons', sha, SOURCE.name) if sha else None


def installed(root):
    receipt = read_json(child(root, '.local', 'studio.json'))
    if receipt != _receipt(receipt['addons']):
        raise ValueError('插件版本变化，请重新执行 setup --addon ... --apply')
    file = _copy(root, receipt)
    if file and digest(file) != receipt['shot_desk_sha256']:
        raise ValueError('Shot Desk 安装文件与源码不符，拒绝加载')
    return receipt


def _launch(root, receipt, *, background=False, scene=None):
    # Load exactly the verified copy and bundled modules in a fresh profile.
    with TemporaryDirectory(prefix='bvl-studio-') as temp:
        folder = Path(temp).resolve()
        file = _copy(root, receipt)
        if file:
            target = folder/'scripts/addons'
            target.mkdir(parents=True)
            copy_checked(file, target/file.name, receipt['shot_desk_sha256'])
        enabled = ','.join(ADDONS[name] for name in _selection(receipt['addons']))
        cmd = [tools.blender()]
        if background:
            cmd.append('-b')
        cmd.extend(['--factory-startup','--offline-mode','--disable-autoexec'])
        if scene:
            cmd.append(str(scene))
        cmd.extend(['--python-exit-code','1','-P',str(Path(__file__).with_name('studio_enable.py')),
                    '--',enabled])
        try:
            result = subprocess.run(cmd, cwd=folder, env=hardware.isolated_env(folder),
                                    stdout=subprocess.PIPE if background else None,
                                    stderr=subprocess.STDOUT if background else None,
                                    timeout=100 if background else None, check=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stdout or b'').decode('utf-8', errors='replace')[-900:]
            raise RuntimeError('Blender 插件加载失败，保留原配置。' + detail) from exc
        if background and b'BVL_ADDONS_OK' not in result.stdout.splitlines():
            raise RuntimeError('未收到 Blender 插件检查回执')


def check(root, receipt):
    _launch(root, receipt, background=True)


def install(root, names):
    receipt = _receipt(names)
    folder = child(root, '.local')
    folder.mkdir(mode=0o700, exist_ok=True)
    with lock(folder):
        file = _copy(root, receipt)
        if file:
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            copy_checked(SOURCE, file, receipt['shot_desk_sha256'])
        check(root, receipt)
        write_json(child(folder,'studio.json'), receipt)
    return receipt


def command(root, args):
    if args.reset:
        child(root,'.local','studio.json').unlink(missing_ok=True)
        return {'disabled': True}
    try:
        config = installed(root)
    except FileNotFoundError as exc:
        raise ValueError('请先执行 python -m bvl setup --addon shot-desk --apply') from exc
    if args.check:
        check(root, config)
        return dict(config, verified=True)
    scene = None
    if args.run or args.shot:
        from . import pipeline, project
        if not args.run or not args.shot:
            raise ValueError('请同时指定 --run 和 --shot')
        run = child(root,'runs',identifier(args.run,80))
        batch = pipeline.batch(run, project.load(run))
        job = next((j for j in batch['jobs'] if j['id'] == args.shot), None)
        if not job:
            raise ValueError('未找到该镜头')
        dest = child(root,'runs','studio',secrets.token_hex(8))
        dest.mkdir(parents=True)
        scene = dest/(job['id']+'.blend')
        copy_checked(child(run,'shots',job['id'],'scene.blend'),scene,job['sha256'])
    _launch(root,config,scene=scene)
    return {'closed': True, 'copy': str(scene) if scene else None}

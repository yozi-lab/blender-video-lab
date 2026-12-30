"""Independent, trusted local .blend files. No batch can be dispatched from here."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import approval, look, project, tools
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json

# Only trusted checkout code runs. The isolated .blend supplies data, never Python.
PROBE = """
import bpy, sys
from pathlib import Path
sys.path.insert(0,sys.argv[-2])
from bvl.scenes.audit import delivery_errors
from bvl.storage import write_json
s = bpy.context.scene
r = s.render
issues = delivery_errors(bpy,s)
if issues:
    raise ValueError('、'.join(issues))
if (not s.camera or len(s.view_layers) != 1 or s.frame_start != 1 or s.frame_step != 1
        or r.resolution_percentage != 100 or r.use_border or r.engine != 'CYCLES'):
    raise ValueError('需要单图层 Cycles，相机、完整画幅、100% 分辨率、从 1 开始连续帧')
write_json(Path(sys.argv[-1]), dict(width=r.resolution_x,height=r.resolution_y,frames=s.frame_end))
"""


def _register(root, dest, source, events, references=None, clearance=None):
    if dest.exists():
        raise FileExistsError('该试制名称已使用，请另取名称')
    if source.suffix.lower() != '.blend':
        raise ValueError('请指定可信的本地 .blend 文件')
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix='.study-') as tmp:
        work = Path(tmp)
        folder = work/'shots'/'scene'
        folder.mkdir(parents=True)
        scene = folder/'scene.blend'
        sha = digest(source)
        copy_checked(source, scene, sha)
        release = tools.version()
        subprocess.run([tools.blender(), '-b', '--factory-startup', '--disable-autoexec', str(scene),
                        '--python-exit-code', '1', '--python-expr', PROBE, '--',
                        str(Path(__file__).resolve().parents[1]), str(work/'spec.json')],
                       cwd=work, check=True, stdout=subprocess.DEVNULL)
        spec = read_json(work/'spec.json')
        for dim in ('width', 'height'):
            project.integer(spec[dim], dim, 16, 8192)
        count = project.integer(spec['frames'], '帧数', 1, 9999)
        if len(events) > 64 or len(set(events)) != len(events):
            raise ValueError('最多追加 64 个不重复的事件帧')
        p = dict(shots=[dict(id='scene', frames=count, look_frames=events)])
        look._selection(p)
        checks = {}
        if references is not None:
            from .reference_gate import freeze
            p['references'] = references
            checks['reference_sets'] = freeze(root.parent, p)
        if clearance is not None:
            from .clearance import require
            p['clearance'] = identifier(clearance,64)
            checks['clearance'] = require(root.parent, clearance, scene)['sha256']
        write_json(work/'project.json', p)
        write_json(work/'batch.json', dict(blender=release, jobs=[dict(spec, id='scene',sha256=sha)],
                                          project=digest(work/'project.json'), **checks))
        work.rename(dest)


def command(runs, args):
    root = child(runs, 'studies')
    run = child(root, identifier(args.run, 64))
    if args.blend:
        _register(root, run, args.blend, args.event, args.references, args.clearance)
    elif args.references is not None or args.clearance is not None:
        raise ValueError('--references 和 --clearance 仅在 --blend 登记时使用')
    elif args.event:
        raise ValueError('--event 仅在 --blend 登记时使用')
    with lock(run):
        packet = read_json(child(run, 'batch.json'))
        source = child(run, 'shots', 'scene', 'scene.blend')
        config = child(run, 'project.json')
        if (packet['project'] != digest(config) or len(packet['jobs']) != 1 or
                packet['jobs'][0]['id'] != 'scene' or packet['jobs'][0]['sha256'] != digest(source)):
            raise ValueError('独立工程或取帧记录已变化')
        if args.check and digest(args.check) != packet['jobs'][0]['sha256']:
            raise ValueError('待渲染文件与已检查工程不一致')
        p = read_json(config)
        if 'references' in p or 'reference_sets' in packet:
            from .reference_gate import verify
            verify(runs, p, packet)
        if 'clearance' in p or 'clearance' in packet:
            from .clearance import require
            if 'clearance' not in p or require(runs, p['clearance'], source)['sha256'] != packet.get('clearance'):
                raise ValueError('动态净空依据已变化')
        result = look._status(run, p, args, study=packet)
        if args.check and result['state'] != 'passed':
            raise approval.Pending('独立工程美术检查未通过')
        return result

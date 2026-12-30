"""Two takes from a checked static study, changing only camera roll."""
from argparse import Namespace
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import look_study, tools
from .project import integer
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json


def track(p):
    """A straight run with a smooth lateral sidestep and a damped bank response."""
    if p.keys() != {'study','start','frames','fps','width','samples','forward_m',
                    'left_m','drop_m','bank_fraction','obstacles'}:
        raise ValueError('航线字段与 examples/flight/north.json 不符')
    identifier(p['study'], 64)
    integer(p['start'], '起始机位', 1, 9999)
    n = integer(p['frames'], '每段帧数', 12, 240)
    fps = integer(p['fps'], '帧率', 12, 60)
    integer(p['samples'], '预演采样', 1, 16)
    if integer(p['width'], '预演宽度', 320, 960) % 32:
        raise ValueError('16:9 预演宽度需为 32 的倍数')
    obstacles = p['obstacles']
    if (not isinstance(obstacles, list) or not 1 <= len(obstacles) <= 1024 or
            not all(isinstance(o,str) and o.strip() for o in obstacles) or
            len(set(obstacles)) != len(obstacles)):
        raise ValueError('指定航线附近待检查的具名网格')
    forward = p['forward_m']
    if not isinstance(forward,list) or len(forward) != 2:
        raise ValueError('forward_m 需为水平位移 [x,y]')
    left, drop, fraction = p['left_m'], p['drop_m'], p['bank_fraction']
    if any(type(x) not in (float,int) or not -10000 <= x <= 10000
           for x in [*forward,left,drop,fraction]) or not 0 <= fraction <= 1:
        raise ValueError('航线长度或倾斜比例异常')
    x,y = forward
    length = math.hypot(x,y)
    if length < 1:
        raise ValueError('前进距离至少一米')
    duration = (n-1)/fps
    bank = 0.
    rows = []
    for i in range(n):
        u = i/(n-1)
        s = u**3*(10-15*u+6*u*u)
        # First and second derivatives of the quintic offset wrt seconds.
        v = 30*left*u*u*(1-u)**2/duration
        a = 60*left*u*(1-u)*(1-2*u)/duration**2
        forward_speed = length/duration
        lateral = a*forward_speed/math.hypot(forward_speed,v)
        target = fraction*math.degrees(math.atan2(lateral,9.81))
        bank += (max(-24,min(24,target))-bank)*(-math.expm1(-1/(fps*.14)))
        # Hold height over the lip of the launch platform, then level out.
        d = max(0., (u-.07)/(1-.07))
        offset = [u*x-s*left*y/length, u*y+s*left*x/length, -drop*d*d*(3-2*d)]
        rows.append(dict(offset=offset, bank=bank, lateral_mps2=lateral))
    return rows


def register(commands):
    parser = commands.add_parser('flight', help='从已验收的静态工程创建双版本飞行试镜或核对动态预演')
    parser.add_argument('name')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--trace', type=Path, help='只计算正负侧倾峰值与建议帧，不需要已有工程')
    mode.add_argument('--plan', type=Path, help='创建新的航线工程')
    mode.add_argument('--preview', help='通过三关且绑定净空的试制名')
    mode.add_argument('--check', action='store_true', help='复核已生成预演和来源')


def checked(runs, study, path):
    return look_study.command(runs, Namespace(run=study, blend=None, references=None, clearance=None,
        check=path, render=False, submit=None, event=[], critique=None))


def build(runs, root, dest, p):
    rows = track(p)
    source = child(runs,'studies',p['study'],'shots','scene','scene.blend')
    sha = digest(source)
    checked(runs,p['study'],source)
    worker = Path(__file__).with_name('flight_blender.py')
    with TemporaryDirectory(dir=root) as tmp:
        job = Path(tmp)
        work = job/'flight'
        work.mkdir()
        copy_checked(source, job/'base.blend', sha)
        write_json(work/'plan.json', p)
        write_json(work/'track.json', {'rows':rows})
        proc = subprocess.run([tools.blender(),'-b','--factory-startup','--disable-autoexec',
            str(job/'base.blend'),'--python-exit-code','1','-P',str(worker),'--',str(work)],
            cwd=job, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode:
            raise RuntimeError(proc.stdout[-1500:])
        travel = read_json(work/'travel.json')
        write_json(work/'clearance.json',dict(frames=[1,len(rows)*2],checks=[
            dict(kind='clearance', id='camera', moving=[travel['probe']],
                 against=p['obstacles'], minimum_m=.27, surface=True)]))
        files = {k:digest(work/k) for k in ('scene.blend','plan.json','track.json','travel.json','clearance.json')}
        write_json(work/'build.json',dict(files=files,source=sha,blender=tools.version()))
        with lock(root):
            if dest.exists():
                raise FileExistsError(dest)
            work.rename(dest)
    return dict(folder=str(dest), events=_events(rows)['events'],
                next='用 clearance.json 检查 scene.blend，在 look-study 登记净空与参考')


def _events(rows):
    def extreme(fn):
        i = fn(range(len(rows)), key=lambda i: rows[i]['bank'])
        return dict(frame=i+1, level_frame=i+1, banked_frame=len(rows)+i+1,
                    bank_deg=rows[i]['bank'])
    high, low = extreme(max), extreme(min)
    n = len(rows)
    events = sorted({index + offset for index in (1, high['frame'], low['frame'], n)
                     for offset in (0, n)})
    return dict(positive=high, negative=low, events=events)


def command(runs, args):
    root = child(runs,'flights').absolute()
    dest = child(root, identifier(args.name,64))
    if args.trace:
        plan = read_json(args.trace)
        rows = track(plan)
        return dict(state='trajectory_only', name=args.name, frames_per_take=len(rows),
                    seconds_per_take=len(rows)/plan['fps'], fps=plan['fps'], **_events(rows))
    if args.plan:
        if dest.exists():
            raise FileExistsError(dest)
        root.mkdir(parents=True,exist_ok=True)
        return build(runs,root,dest,read_json(args.plan))
    from .flight_preview import preview
    return preview(runs.absolute(),dest,args.preview)

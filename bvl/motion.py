"""Inspect existing scenes without running builders or producing frames."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import project, review, tools
from .storage import child, digest, read_json, write_json

PROBE = Path(__file__).parent/'scenes'/'motion_probe.py'


def _name(name):
    if (not isinstance(name,str) or not 0 < len(name) <= 128 or name.strip()!=name or
            not name.isprintable() or any(c in name for c in '/\\:')):
        raise ValueError('动作检查需要精确的场景对象名')
    return name


def _limit(value, signed=False):
    if type(value) not in (int,float) or not (-1e12 if signed else 0) <= value <= 1e12:
        raise ValueError('动作阈值无效')
    return value


def _window(item, count, allowed):
    if not isinstance(item,dict) or set(item)-{'start','end'}-allowed:
        raise ValueError('动作检查区间或字段无效')
    start=project.integer(item.get('start',1),'开始帧',1,count)
    end=project.integer(item.get('end',count),'结束帧',start,count)
    return dict(item,start=start,end=end)


def rules(spec, count):
    if not isinstance(spec,dict) or set(spec)-{'camera','objects','limits','ground','pairs'}:
        raise ValueError('动作检查字段无效')
    out={}
    for name in ('camera','limits'):
        values=spec.get(name,{})
        if not isinstance(values,dict) or set(values)-{'max_step_deg','max_speed','max_acceleration'}:
            raise ValueError('运动阈值字段无效')
        out[name]={k:_limit(v) for k,v in values.items()}
    out['camera'].setdefault('max_step_deg',15)
    for key in ('objects','ground','pairs'):
        if not isinstance(spec.get(key,[]),list) or len(spec.get(key,[]))>64:
            raise ValueError(f'{key} 需要至多 64 项的数组')
    names=[_name(n) for n in spec.get('objects',[])]
    if len(names)!=len(set(names)):
        raise ValueError('不能重复检查同一对象')
    out.update(objects=names,ground=[],pairs=[])
    for entry in spec.get('ground',[]):
        g=_window(entry,count,{'object','z','gap_m','slide_m'})
        _name(g.get('object'))
        g.update(z=_limit(g.get('z',0), True), gap_m=_limit(g.get('gap_m',.001)),
                 slide_m=_limit(g.get('slide_m',.005)))
        out['ground'].append(g)
    for entry in spec.get('pairs',[]):
        q=_window(entry,count,{'a','b','mode','gap_m'})
        if _name(q.get('a'))==_name(q.get('b')) or q.get('mode') not in ('contact','clear'):
            raise ValueError('两个不同网格须指定 contact 或 clear')
        if q['mode']=='clear' and 'gap_m' in q:
            raise ValueError('clear 仅检查表面相交，不接受 gap_m')
        if q['mode']=='contact':
            q['gap_m']=_limit(q.get('gap_m',.001))
        out['pairs'].append(q)
    return out


def _inspect(scene, job, fps, release, config):
    with TemporaryDirectory(prefix='bvl-motion-') as tmp:
        root=Path(tmp)
        source, report=root/'request.json',root/'report.json'
        write_json(source,dict(frames=job['frames'],fps=fps,blender=release,rules=config))
        cmd=[tools.blender(),'-b','--factory-startup','--disable-autoexec',str(scene.resolve()),
             '--python-exit-code','2','-P',str(PROBE.resolve()),'--',str(source),str(report)]
        try:
            subprocess.run(cmd,check=True,cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,timeout=900)
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"{job['id']} 的 Blender 运动检查未完成") from exc
        data=read_json(report)
        if 'error' in data:
            raise ValueError(f"{job['id']} 运动检查失败：{data['error']}")
        if digest(scene)!=job['sha256']:
            raise ValueError('检查期间工程发生变化')
        return data


def analyze(run, spec):
    """Check every source shot, preserving one-based cut boundaries."""
    p,packet,_=review._archive(run)
    jobs=packet['jobs']
    if not isinstance(spec,dict) or set(spec)-{j['id'] for j in jobs}:
        raise ValueError('动作检查指定了未知镜头')
    plans=[rules(spec.get(j['id'],{}), j['frames']) for j in jobs]
    offset=0
    result=dict(run=run.name,fps=p['render']['fps'],shots=[],issues=[])
    for job,config in zip(jobs,plans):
        key=job['id']
        scene=child(run,'shots',key,'scene.blend')
        data=_inspect(scene,job,result['fps'],packet['blender'],config)
        data.update(id=key,first=offset+1,last=offset+job['frames'],frames=job['frames'],
                    sceneHash=job['sha256'],rules=config)
        for issue in data['issues']:
            issue.update({'shot':key,'global':offset+issue['frame'],
                          'globalStart':offset+issue.get('start',issue['frame']),
                          'globalEnd':offset+issue.get('end',issue['frame'])})
        result['issues'].extend(data['issues'])
        result['shots'].append(data)
        offset=data['last']
    result['total']=offset
    result['status']='review' if result['issues'] else (
        'unverified' if any(s['frames']<2 for s in result['shots']) else 'measured')
    return result

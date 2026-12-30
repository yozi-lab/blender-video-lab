"""Offline A/B screening. Control reels are deliberately not importable takes."""
import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import candidate, local_video, providers, review
from .storage import child, digest, identifier, read_json, write_json


def page(path, name, films, demo=False):
    template = Path(__file__).with_name('assist.html').read_text(encoding='utf8')
    script = template.split('<script>')[1].split('</script>')[0]
    token = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    data = json.dumps(dict(name=name, demo=demo, films=films), ensure_ascii=False,
                      allow_nan=False).replace('<', r'\u003c')
    body = '<script id="data" type="application/json">'+data+'</script>'
    path.write_bytes(template.replace('SCRIPT_HASH',token).replace('ASSIST_JSON',body).encode('utf8'))


def _compatibility(info, size, shots):
    w,h,fps,n = (info[k] for k in ('width','height','fps','frames'))
    rows = []
    for model in ('seedance-2.6-flash','happywan'):
        m = providers.MODELS[model]
        issues = providers.reference_issues(model,w,h,fps,n/fps,size)
        lengths = [s['last']-s['first']+1 for s in shots]
        if any(k%fps or not m['min_seconds'] <= k//fps <= m['max_seconds'] for k in lengths):
            issues.append(f"单镜输出要求 {m['min_seconds']}～{m['max_seconds']} 整秒")
        if info['audio'] or info['subtitles']:
            issues.append('需另备无声、无字幕参考片')
        if not any((w,h) in providers._PIXELS[r] for r in m['resolutions']):
            issues.append('无同尺寸固定输出档位，自适应无法保证对齐')
        rows.append(dict(name=model,ok=not issues,detail='。'.join(issues) or '仍需批准素材和费用'))
    for shot in shots:
        length=shot['last']-shot['first']+1
        t = local_video.timing(length,fps)
        rows.append(dict(name='本机 Wan VACE · '+shot['id'],ok=False,detail=(
            f"原镜 {length} 帧，深度输入 {t['model_frames']} 帧，预计输出 {t['output_frames']} 帧。"
            "需另备深度素材并核对端点。"),timing=t))
    return rows


def demo(runs, names, name):
    if len(names)!=2 or len(set(names))!=2:
        raise ValueError('演练需指定两部不同的已验收影片')
    root=child(runs,'comparisons')
    dest=child(root,identifier(name,64))
    if dest.exists():
        raise FileExistsError('对照页已存在，请换名称')
    paths=[child(runs,identifier(n,80)) for n in names]
    films=[]
    for i,run in enumerate(paths):
        source=review.inspect_run(run,{})
        if not source['video'] or source['valid']!=source['total']:
            raise ValueError('需要完整的验收原片')
        path=child(run,'film.mp4')
        n=source['total']
        a=candidate.inspect(path,path,1,n)
        other=candidate.inspect(child(paths[1-i],'film.mp4'),path,1,n)
        errors=['跨片测试 · '+e for e in other['errors']]
        if n>1:
            extra=candidate.inspect(path,path,1,n-1)
            if extra['passed']:
                raise ValueError('多一帧反例未能拦截')
            errors.extend('边界测试 · '+e for e in extra['errors'])
        if not a['passed'] or not a['comparison']['identical_pixels']:
            raise ValueError('同片对照未通过')
        rows=_compatibility(a['source'],path.stat().st_size,source['shots'])
        films.append(dict(title=source['title'],run=run.name,evidence=source['evidence'],
                          source=source['video']['path'], candidate=source['video']['path'],
                          first=1,last=n,fps=source['render']['fps'],report=a,negative=errors,
                          providers=rows,problem='检查参考规格、时码与切点。左右两侧均使用原片。',
                          keep=['主体外形','运动方向','遮挡关系','切点和时长','可修改性'],
                          model='本地自检',actual_fen=0,adoptable=False))
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root,prefix='.demo-') as tmp:
        stage=Path(tmp)
        page(stage/'index.html',name,films,True)
        data=dict(schema=1, demo=True, name=name, films=films,page_sha256=digest(stage/'index.html'))
        write_json(stage/'comparison.json',dict(data,sha256=review._fingerprint(data)))
        stage.rename(dest)
    return dict(page=str(dest/'index.html'),manifest=str(dest/'comparison.json'),
                controls=len(films),generated=0,charged_fen=0)


def verify_demo(runs,name):
    root=child(runs,'comparisons',identifier(name,64))
    data=read_json(child(root,'comparison.json'))
    token=data.pop('sha256',None)
    if (token!=review._fingerprint(data) or data.get('name')!=name or data.get('demo') is not True
            or len(data['films'])!=2 or digest(child(root,'index.html'))!=data['page_sha256']):
        raise ValueError('演练页已变化')
    for f in data['films']:
        run=child(runs,identifier(f['run'],80))
        if review.inspect_run(run,{})['evidence']!=f['evidence']:
            raise ValueError('原片版本已变化')
    return dict(verified=True, demo=True, films=[f['title'] for f in data['films']])

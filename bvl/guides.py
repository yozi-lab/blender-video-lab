"""Create an explicitly requested, local-only visual reference from a trusted shot."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import candidate, local_video, project, render, review, tools
from .storage import child, copy_checked, digest, identifier, read_json, write_json

SCRIPT = Path(__file__).resolve().parent / 'scenes' / 'guide.py'


def samples(first, last, fps, kind, hold_boundary=False):
    project.integer(first,'起始帧',1,9999)
    project.integer(last,'结束帧',first,9999)
    project.integer(fps,'帧率',1,240)
    if type(hold_boundary) is not bool or kind not in ('clay','depth'):
        raise ValueError('参考类型或端点选项无效')
    if kind=='clay':
        if hold_boundary:
            raise ValueError('灰模按原帧率，不使用端点保持')
        return list(range(first,last+1))
    mapping=local_video.timing(last-first+1,fps)
    extra=mapping['extra_frames']
    if extra not in (0,1):
        raise ValueError('深度采样不能与原区间对齐，请调整区间或帧率')
    if extra==1 and not hold_boundary:
        raise ValueError('深度采样多出一个右端点，需显式决定是否保持末帧')
    if not extra and hold_boundary:
        raise ValueError('已精确对齐，不需要保持末帧')
    # Never read the next shot or request a pose beyond the selected interval.
    return [min(first+i*fps/16,last) for i in range(mapping['model_frames'])]


def _encode(work, output, fps, frames):
    cmd=['ffmpeg','-nostdin','-v','error','-xerror','-n','-f','image2','-framerate',str(fps),
         '-start_number','1','-start_number_range','1','-i','frame_%06d.png','-frames:v',str(frames),
         '-an','-sn','-dn','-map_metadata','-1','-c:v','libx264','-crf','12',
         '-pix_fmt','yuv420p','-movflags','+faststart',str(output)]
    subprocess.run(cmd,cwd=work,check=True,stdin=subprocess.DEVNULL,stderr=subprocess.PIPE)


def make(run,shot,first,last,kind,name,*,hold_boundary=False):
    """The caller must have explicit production approval before calling this."""
    root=child(run.parent,'guides')
    dest=child(root,identifier(name,64))
    if dest.exists():
        raise FileExistsError('该参考版本已存在')
    key=identifier(shot)
    _,packet,_=review._archive(run)
    job=next((j for j in packet['jobs'] if j['id']==key),None)
    if not job or type(last) is not int or last>job['frames']:
        raise ValueError('镜头不存在或所选区间越界')
    times=samples(first,last,job['fps'],kind,hold_boundary)
    w,h=job['width'],job['height']
    if kind=='depth' and (w%16 or h%16):
        raise ValueError('本机深度控制要求宽高为 16 的倍数')
    if tools.version()!=packet['blender']:
        raise ValueError('Blender 版本与工程不符')
    rate=job['fps'] if kind=='clay' else 16
    src=child(run,'shots',key,'scene.blend')
    batch=child(run,'batch.json')
    batch_sha=digest(batch)
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root,prefix='.guide-') as tmp:
        work=Path(tmp).resolve()
        stage=work/'publish'
        stage.mkdir()
        video=stage/'reference.mp4'
        copy=work/'input.blend'
        copy_checked(src,copy,job['sha256'])
        request=work/'request.json'
        report=work/'inspection.json'
        write_json(request,dict(kind=kind,times=times,width=w,height=h,fps=job['fps']))
        cmd=[tools.blender(),'-b','--factory-startup','--disable-autoexec',str(copy),
             '--python-exit-code','2','-P',str(SCRIPT),'--',str(request),str(report)]
        try:
            subprocess.run(cmd,cwd=work,check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)
            info=read_json(report)
            for i in range(1,len(times)+1):
                if not render.valid_png(child(work,f'frame_{i:06d}.png'),w,h):
                    raise ValueError(f'参考图像缺失或损坏 F{i}')
            _encode(work,video,rate,len(times))
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('参考制作失败，未发布') from exc
        media=candidate.probe(video)
        if ((media['width'],media['height'],media['fps'],media['frames'])!=(w,h,rate,len(times))
                or media['audio'] or media['subtitles']):
            raise ValueError('参考文件规格或音轨检查失败')
        if digest(src)!=job['sha256'] or digest(batch)!=batch_sha:
            raise ValueError('参考制作期间源工程或批次变化')
        record=dict(schema=1,run=run.name,shot=key,first=first,last=last,kind=kind,
                    blender=packet['blender'],scene_sha256=job['sha256'],batch_sha256=batch_sha,
                    source_fps=job['fps'],hold_boundary=hold_boundary,times=times,inspection=info,
                    file='reference.mp4',**media)
        write_json(stage/'guide.json',record)
        if child(root,name).exists():
            raise FileExistsError('该参考版本已存在')
        stage.rename(dest)
    return dict(video=str(dest/'reference.mp4'),manifest=str(dest/'guide.json'),
                frames=media['frames'],fps=rate,kind=kind,sha256=media['sha256'])

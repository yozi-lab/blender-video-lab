"""Render the complete approved draft in order; retain raw frames and measured roll."""
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import clearance, flight, flight_measure, look, render, tools
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json


def _verify_inputs(runs, folder, study):
    meta = read_json(child(folder,'build.json'))
    files = ('scene.blend','plan.json','track.json','travel.json','clearance.json')
    if meta['files'] != {key:digest(child(folder,key)) for key in files}:
        raise ValueError('航线或试镜工程发生变化')
    p = read_json(folder/'plan.json')
    rows = flight.track(p)
    if read_json(folder/'track.json')['rows'] != rows:
        raise ValueError('记录与当前轨迹算法不一致')
    original = child(runs,'studies',p['study'],'shots','scene','scene.blend')
    if meta['source'] != digest(original) or meta['blender'] != tools.version():
        raise ValueError('底稿或 Blender 版本已更换')
    flight.checked(runs,p['study'],original)
    config = read_json(child(runs,'studies',identifier(study,64),'project.json'))
    if not config.get('references') or not config.get('clearance'):
        raise ValueError('试镜应绑定原参考和相机净空')
    clearance.require(runs,config['clearance'],folder/'scene.blend',folder/'clearance.json')
    gate = flight.checked(runs,study,folder/'scene.blend')
    return p, rows, dict(study=study,build=digest(folder/'build.json'),gate=gate,
                         scene=meta['files']['scene.blend'])


def _encode(work,p):
    n,fps,w = p['frames'],p['fps'],p['width']
    for title,starts in [('level',[1]),('bank',[n+1]),('pair',[1,n+1])]:
        file = work/(title+'.mp4')
        command = ['ffmpeg','-nostdin','-v','error','-xerror','-n']
        for start in starts:
            command += ['-framerate',str(fps),'-start_number',str(start),'-i','frames/frame_%04d.png']
        if len(starts)==2:
            command += ['-filter_complex','[0:v][1:v]hstack=shortest=1']
        subprocess.run(command+['-frames:v',str(n),'-an','-c:v','libx264','-crf','15',
                       '-pix_fmt','yuv420p','-movflags','+faststart',file.name],cwd=work,check=True)
        data = json.loads(tools.output('ffprobe','-v','error','-count_frames','-show_streams',
                                      '-of','json',str(file)))['streams']
        if (len(data)!=1 or data[0]['codec_name']!='h264' or int(data[0]['nb_read_frames'])!=n
                or Fraction(data[0]['avg_frame_rate'])!=fps or data[0]['width']!=w*len(starts)
                or data[0]['height']!=w*9//16):
            raise ValueError('编码复核失败 '+file.name)


def _files(work,n):
    frames = child(work,'frames')
    names = {f'frame_{i:04d}.png' for i in range(1,2*n+1)}
    if {f.name for f in frames.iterdir()} != names:
        raise ValueError('双版本帧序列不完整或有多余文件')
    return {name:digest(child(frames,name)) for name in names} | {
        name:digest(child(work,name)) for name in ('level.mp4','bank.mp4','pair.mp4','roll.json')}


def preview(runs,folder,study):
    out = child(folder,'preview')
    if study is None:
        receipt = read_json(child(out,'receipt.json'))
        p,_,binding = _verify_inputs(runs,folder,receipt['inputs']['study'])
        if receipt['inputs'] != binding or receipt['files'] != _files(out,p['frames']):
            raise ValueError('预演来源或画面已变动')
        result = read_json(out/'roll.json')
    else:
        if out.exists():
            raise FileExistsError(out)
        p,rows,binding = _verify_inputs(runs,folder,study)
        device = look._trial_device()
        worker = Path(__file__).with_name('flight_render.py')
        with TemporaryDirectory(dir=folder) as temp:
            job = Path(temp)
            work = job/'draft'
            frames = work/'frames'
            frames.mkdir(parents=True)
            src = job/'scene.blend'
            copy_checked(folder/'scene.blend',src,binding['scene'])
            with (work/'render.log').open('xb') as log:
                proc = subprocess.run([tools.blender(),'-b','--factory-startup','--disable-autoexec',
                    str(src),'--python-exit-code','1','-P',str(worker),'--',str(frames)],
                    stdout=log,stderr=subprocess.STDOUT,cwd=job)
            if proc.returncode:
                raise RuntimeError((work/'render.log').read_text(errors='replace')[-1200:])
            for i in range(1,2*len(rows)+1):
                if not render.valid_png(frames/f'frame_{i:04d}.png',p['width'],p['width']*9//16):
                    raise ValueError(f'预演 PNG 格式错误，帧 {i}')
            result = flight_measure.measure(frames,[r['bank'] for r in rows])
            write_json(work/'roll.json',result)
            _encode(work,p)
            if _verify_inputs(runs,folder,study)[2]!=binding:
                raise ValueError('输出期间航线证据变化')
            write_json(work/'receipt.json',dict(inputs=binding,files=_files(work,len(rows)),device=device,
                       renderer=digest(worker),meter=digest(Path(flight_measure.__file__))))
            with lock(folder):
                if out.exists():
                    raise FileExistsError(out)
                work.rename(out)
    return dict(preview=str(out),pairs=p['frames'],roll=result['status'],
                max_error_deg=result['max_error_deg'],attention=[
                    row['frame'] for row in result['frames'] if row['status']!='matched'],
                reason=result.get('reason'),scope='本机无声运镜预演，未作成片审批')

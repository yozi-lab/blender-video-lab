"""Local, silent motion proof of the packed Alpine study. No worker, no publication."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bvl import cli, tools
from bvl.render import valid_png
from bvl.storage import child, copy_checked, digest, identifier, write_json


def verify_frames(folder):
    checks = {}
    for n in range(1,265):
        p = child(folder, f'f{n:04d}.png')
        if not valid_png(p,640,320):
            raise ValueError(f'F{n} 缺帧或尺寸错误')
        checks[p.name] = digest(p)
    return checks


def render(folder, device):
    import bpy
    s = bpy.context.scene
    r = s.render
    if ((s.frame_start,s.frame_end,s.frame_step)!=(1,264,1) or
            r.fps/r.fps_base!=24 or r.resolution_x!=r.resolution_y*2):
        raise ValueError('Expected an 11s Alpine scene in 2:1 at 24 fps')
    r.engine = 'CYCLES'
    s.cycles.device='CPU'
    if device=='METAL':
        prefs=bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type='METAL'
        prefs.get_devices()
        for d in prefs.devices:
            d.use=d.type=='METAL'
        if not any(d.use for d in prefs.devices):
            raise RuntimeError('No Metal device')
        s.cycles.device='GPU'
    s.cycles.samples=4
    s.cycles.use_animated_seed=False
    s.cycles.use_denoising=True
    r.use_persistent_data=True
    r.resolution_x,r.resolution_y,r.resolution_percentage=640,320,100
    r.image_settings.file_format='PNG'
    r.image_settings.color_depth='8'
    r.image_settings.color_mode='RGB'
    r.use_stamp=r.use_sequencer=r.use_border=r.use_overwrite=False
    for n in range(1,265):
        s.frame_set(n)
        p=folder/f'f{n:04d}.png'
        if p.exists():
            raise FileExistsError(p)
        r.filepath=str(p)
        if 'FINISHED' not in bpy.ops.render.render(write_still=True) or not p.is_file():
            raise RuntimeError(f'F{n} failed')
        if n%12==0:
            print('preview',n,flush=True)


def draft(study, source, folder, device='CPU'):
    if folder.exists():
        raise FileExistsError(folder)
    check = ['look-study',study,'--check',str(source)]
    sha = digest(source)
    gate = cli.main(check)
    if gate['state']!='passed':
        raise ValueError('Incomplete study')
    folder.mkdir(parents=True)
    frames = folder/'images'
    frames.mkdir()
    with TemporaryDirectory(dir=folder) as temp:
        scene=Path(temp)/'scene.blend'
        copy_checked(source,scene,sha)
        subprocess.run([tools.blender(),'-b','--factory-startup','--disable-autoexec',str(scene),
                        '--python-exit-code','1','-P',str(Path(__file__).resolve()),'--',
                        'render',str(frames.resolve()),device],check=True,cwd=temp)
    checks = verify_frames(frames)
    if digest(source)!=sha or cli.main(check)!=gate:
        raise ValueError('Study changed during preview')
    video=folder/'preview.mp4'
    subprocess.run(['ffmpeg','-v','error','-nostdin','-n','-framerate','24','-start_number','1',
                    '-i',str(frames/'f%04d.png'),'-frames:v','264','-an','-c:v','libx264',
                    '-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(video)],check=True)
    result=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_entries',
                      'stream=codec_type,width,height,nb_read_frames,avg_frame_rate','-of','json',str(video)]))
    stream,=result['streams']
    if (stream['codec_type'],stream['width'],stream['height'],stream['nb_read_frames'],
            stream['avg_frame_rate']) != ('video',640,320,'264','24/1'):
        raise ValueError('Preview stream does not match the draft')
    write_json(folder/'preview.json',dict(study=study,source=sha,device=device,pictures=checks,
                                        video=digest(video),stream=stream))
    return video


if __name__=='__main__':
    if '--' in sys.argv and sys.argv[sys.argv.index('--')+1:][:1]==['render']:
        render(Path(sys.argv[-2]),sys.argv[-1])
    else:
        parser=argparse.ArgumentParser()
        parser.add_argument('study')
        parser.add_argument('source',type=Path)
        parser.add_argument('name')
        parser.add_argument('--metal',action='store_true')
        args=parser.parse_args()
        out=child(ROOT,'runs','alpine-previews',identifier(args.name,64))
        print(draft(args.study,args.source.resolve(),out,'METAL' if args.metal else 'CPU'))

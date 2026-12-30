"""Decode approved picture-only replacements in the private conform directory."""
import subprocess

from . import render
from .storage import child, digest, identifier


def extract(work, run, records, settings):
    frames = {}
    for r in records:
        name = identifier(r['name'],64)
        key = identifier(r['shot'])
        movie = child(run.parent,'assist',name,'candidate.mp4')
        if digest(movie) != r['sha256']:
            raise ValueError('候选文件已改变')
        dest = child(work,'replacements',name)
        dest.mkdir(parents=True)
        count = r['last']-r['first']+1
        # One extra frame is enough to detect a duration overrun. Never pad or resample.
        cmd = ['ffmpeg','-nostdin','-v','error','-xerror','-n','-protocol_whitelist','file',
               '-format_whitelist','mov','-enable_drefs','0','-use_absolute_path','0',
               '-i',str(movie),'-map','0:v:0','-an','-sn','-dn','-fps_mode','passthrough',
               '-frames:v',str(count+1),'-pix_fmt','rgb24','-c:v','png','-f','image2',
               '-start_number','1',str(dest/'frame_%04d.png')]
        result = subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE)
        if (result.returncode or result.stderr or len(list(dest.iterdir()))!=count
                or digest(movie)!=r['sha256']):
            raise ValueError('候选画面解码、帧数或版本不符')
        for index in range(count):
            output = child(dest,f'frame_{index+1:04d}.png')
            slot = (key,r['first']+index)
            if slot in frames or not render.valid_png(output,settings['width'],settings['height']):
                raise ValueError('候选区间重叠、帧损坏或尺寸不符')
            frames[slot] = output
    return frames

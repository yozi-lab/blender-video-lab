"""Conform only supplied local recordings to an integer-frame edit. Never invoke TTS."""
from array import array
from contextlib import ExitStack
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

from .project import AUDIO, integer, text
from .storage import child, digest, plain

RATE = 48000
BLOCK = 8192
STRIDE = 8  # interleaved float32 stereo
ATTACK, RELEASE = 3840, 7200  # 80 ms before speech and 150 ms after it


def sample(frame_count, fps):
    """Round an absolute boundary, never the length of each individual shot."""
    return (frame_count * RATE + fps // 2) // fps


def spans(project, clips):
    """Return original bed offset and exact output sample count for every selected shot."""
    fps = integer(project['render']['fps'], 'fps', 1, 240)
    offsets = {}
    start = 0
    for shot in project['shots']:
        offsets[shot['id']] = start, shot['frames']
        start += shot['frames']
    if not isinstance(clips, list) or not clips:
        raise ValueError('混音需要剪辑表')
    result, cursor = [], 0
    for clip in clips:
        if (not isinstance(clip, dict) or not isinstance(clip.get('shot'),str)
                or clip['shot'] not in offsets):
            raise ValueError('找不到源镜头')
        base, frames = offsets[clip['shot']]
        left = integer(clip.get('in'), '源入点', 1, frames)
        right = integer(clip.get('out'), '源出点', left, frames)
        if (type(clip.get('first')) is not int or clip['first'] != cursor+1
                or type(clip.get('last')) is not int or clip['last'] != cursor+right-left+1):
            raise ValueError('剪辑表帧号不连续或改变了速度')
        count = sample(clip['last'],fps) - sample(cursor,fps)
        result.append((sample(base+left-1,fps), count))
        cursor = clip['last']
    return result


def _file(root, name):
    if not isinstance(name,str) or Path(name).suffix.lower() not in AUDIO:
        raise ValueError('音频格式不支持')
    return child(root,*name.split('/'))


def _schedule(cues, frames, fps):
    result = []
    required = {'file','start','end'}
    for cue in cues:
        if (not isinstance(cue,dict) or not required <= cue.keys()
                or cue.keys() - required - {'text','gain_db','duck_db'}):
            raise ValueError('配音字段仅支持 file、start、end、text、gain_db、duck_db')
        start = integer(cue['start'],'配音首帧',1,frames)
        end = integer(cue['end'],'配音末帧',start,frames)
        if 'text' in cue:
            text(cue['text'],'配音文字')
        item = dict({'gain_db':0, 'duck_db':-12}, **cue)
        for key, limit in [('gain_db',24),('duck_db',0)]:
            if type(item[key]) not in (int,float) or not -60 <= item[key] <= limit:
                raise ValueError(f'{key} 超出范围 [-60, {limit}]')
        at = sample(start-1,fps)
        result.append(dict(item,start_sample=at,window_samples=sample(end,fps)-at))
    result.sort(key=lambda c:c['start'])
    if any(a['end'] >= b['start'] for a,b in zip(result,result[1:])):
        raise ValueError('配音窗口重叠，请调整剪辑或录音')
    return result


def _db(value):
    return round(20 * math.log10(value), 4) if value else None


class _Level:
    def __init__(self):
        self.peak = self.power = self.samples = 0

    def feed(self, pcm):
        self.samples += len(pcm)//2
        self.peak = max(self.peak,max(pcm),-min(pcm))
        self.power += sum(x*x for x in pcm)
        if not math.isfinite(self.power):
            raise ValueError('音频包含非有限样本')

    def report(self):
        rms = math.sqrt(self.power/(self.samples*2))
        return dict(samples=self.samples,duration=self.samples/RATE,
                    peak_db=_db(self.peak),rms_db=_db(rms))


def _read(source, start, count):
    source.seek(start * STRIDE)
    data = array('f',source.read(count * STRIDE))
    if sys.byteorder != 'little':
        data.byteswap()
    return data


def _decode(src, dest, limit, label):
    if not src.is_file() or not src.stat().st_size:
        raise ValueError(f'{label}文件缺失或为空')
    sha = digest(src)
    command = ['ffmpeg','-nostdin','-v','error','-xerror','-n',
               '-protocol_whitelist','file','-format_whitelist','wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,flac,ogg,aac',
               '-i',str(src.resolve()),'-map','0:a:0','-vn','-ac','2','-ar',str(RATE),
               '-fs',str((limit+1)*STRIDE),'-c:a','pcm_f32le','-f','f32le',str(dest)]
    try:
        subprocess.run(command,check=True,stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f'{label}无法完整解码') from exc
    size = dest.stat().st_size
    if not size or size % STRIDE or sha != digest(src):
        raise ValueError(f'{label}解码不完整或文件已变化')
    count = size//STRIDE
    if count > limit:
        raise ValueError(f'{label}超出窗口 {limit/RATE:.6f} 秒，拒绝截尾或变速')
    meter = _Level()
    with dest.open('rb') as stream:
        for i in range(0,count,BLOCK):
            meter.feed(_read(stream,i,BLOCK))
    return dict(meter.report(),sha256=sha)


def envelope(start, stop, ratio):
    """Return a linear duck envelope. The speech itself stays at native speed."""
    def at(n):
        depth = max(0,min(1, (n-start+ATTACK)/ATTACK, (stop+RELEASE-n)/RELEASE))
        return 1-(1-ratio)*depth
    return at


def _overlay(pcm, at, stack, cues, paths):
    end = at+len(pcm)//2
    gains = [1.0] * (end-at)
    active = []
    for cue, path in zip(cues, paths):
        start = cue['start_sample']
        stop = start+cue['samples']
        if start-ATTACK >= end:
            break
        if stop+RELEASE <= at:
            continue
        duck = envelope(start,stop,10**(cue['duck_db']/20))
        for i in range(max(start-ATTACK,at),min(stop+RELEASE,end)):
            gains[i-at] = min(gains[i-at],duck(i))
        if start < end and stop > at:
            first = max(at,start)
            stream = stack.enter_context(path.open('rb'))
            samples = _read(stream,first-start,min(end,stop)-first)
            active.append(((first-at)*2,samples,10**(cue['gain_db']/20)))
    for i,gain in enumerate(gains):
        pcm[2*i] *= gain
        pcm[2*i+1] *= gain
    for offset, samples, gain in active:
        for i,x in enumerate(samples,offset):
            pcm[i] += gain*x


def _render(output, segments, bed_path, cues, paths):
    meter = _Level()
    with ExitStack() as stack:
        bed = stack.enter_context(bed_path.open('rb')) if bed_path else None
        dest = stack.enter_context(wave.open(str(output),'wb'))
        dest.setparams((2,2,RATE,0,'NONE','not compressed'))
        for base, duration in segments:
            for i in range(0,duration,BLOCK):
                n = min(BLOCK,duration-i)
                pcm = _read(bed,base+i,n) if bed else array('f')
                pcm.extend(array('f',[0])*(n*2-len(pcm)))
                if cues:
                    with ExitStack() as chunk:
                        _overlay(pcm,meter.samples,chunk,cues,paths)
                meter.feed(pcm)
                if meter.peak > 1 or max(pcm) > 32767/32768:
                    raise ValueError('混音峰值会削波，请降低 gain_db 或加强底声压低')
                data = array('h',(round(x*32768) for x in pcm))
                if sys.byteorder != 'little':
                    data.byteswap()
                dest.writeframesraw(data.tobytes())
    return meter.report()


def mix(run: Path, project: dict, clips: list, cues: list, voice_root, destination: Path):
    """Write an audio-only candidate beside the edit, never under the source run."""
    run, target = Path(run), Path(destination)
    if target.suffix.lower() != '.wav' or target.resolve().is_relative_to(run.resolve()):
        raise ValueError('混音需使用原运行目录之外的独立 WAV 路径')
    if child(target.parent,target.name).exists():
        raise FileExistsError(target)
    fps = project['render']['fps']
    segments = spans(project,clips)
    if not isinstance(cues,list):
        raise ValueError('配音应为列表')
    schedule = _schedule(cues,clips[-1]['last'],fps)
    total = sum(n for _,n in segments)
    bed = project.get('audio')
    result = dict(audio=bool(bed or schedule),rate=RATE,channels=2,timeline_samples=total,
                  samples=0,duration=0,peak_db=None,rms_db=None,cues=schedule,warnings=[])
    if not result['audio']:
        return result
    if schedule and not voice_root:
        raise ValueError('需要配音根目录')
    if total*4+44 > 2**32-1:
        raise ValueError('混音过长，请分段')
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent,prefix='.mix-') as temp:
        folder = Path(temp)
        paths = []
        for i,cue in enumerate(schedule):
            src = _file(Path(voice_root),cue['file'])
            path = folder/f'voice-{i}.pcm'
            info = _decode(src,path,cue['window_samples'],f'配音 F{cue["start"]}')
            if info['peak_db'] is None:
                raise ValueError('配音全静音，请检查原录音')
            cue.update(info)
            paths.append(path)
        bed_path = None
        if bed:
            bed_path = folder/'bed.pcm'
            original = sample(sum(s['frames'] for s in project['shots']),fps)
            info = _decode(_file(run,bed),bed_path,original,'底声')
            if info['samples'] < original:
                result['warnings'].append('底声短于原时间线，空缺部分按静音处理')
            result['bed'] = info
        output = folder/'candidate.wav'
        result.update(_render(output,segments,bed_path,schedule,paths))
        with wave.open(str(output),'rb') as check:
            if check.getnframes()!=total or result['samples']!=total or check.getframerate()!=RATE:
                raise ValueError('混音样本数或采样率不符')
        result['sha256'] = digest(output)
        os.link(output,target)
    return result

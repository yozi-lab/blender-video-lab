"""Inspect trusted local video candidates. All decoders use read-only streams."""
from contextlib import contextmanager, closing
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from . import cuts
from .storage import digest, plain

_COLORS = ('color_range','color_space','color_primaries','color_transfer')
_INPUT = ['-v','error','-protocol_whitelist','file','-format_whitelist','mov',
          '-enable_drefs','0','-use_absolute_path','0']
_SIZE = 96*54


def _local(value):
    raw = str(value)
    path = Path(raw).absolute()
    if (path.suffix.lower() != '.mp4' or raw.startswith('//') or '\\' in raw
            or ':' in raw or '..' in path.parts or '\0' in raw):
        raise ValueError('请使用本机普通 MP4 文件')
    for parent in reversed(path.parents):
        if str(parent) in ('/tmp','/var') and parent.resolve()==Path('/private'+str(parent)):
            continue
        plain(parent)
    if not plain(path).is_file():
        raise ValueError('视频文件不存在')
    with path.open('rb') as source:
        if source.read(12)[4:8] != b'ftyp':
            raise ValueError('MP4 文件头无效')
    return path


def _run(cmd):
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    if result.returncode or result.stderr:
        raise ValueError('视频解码失败，检查是否为独立、完整的 MP4')
    return result.stdout


@contextmanager
def _pipe(cmd):
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as reader:
        try:
            yield reader.stdout
            if reader.wait():
                raise ValueError('视频解码失败')
        finally:
            if reader.poll() is None:
                reader.kill()


def _rows(path):
    fields = 'pts,duration,width,height,pix_fmt,interlaced_frame,repeat_pict,'+','.join(_COLORS)
    cmd = ['ffprobe', *_INPUT, '-select_streams','v:0','-show_frames','-show_entries',
           'frame='+fields+':frame_side_data=', '-of','compact','-i',str(path)]
    with _pipe(cmd) as stream:
        for line in stream:
            if line.startswith(b'frame|'):
                yield dict(s.split('=',1) for s in line.decode().strip().split('|') if '=' in s)


def _timing(rows, meta, time_base):
    rate = Fraction(meta['fps'])
    period = 1 / (Fraction(time_base)*rate)
    count, cfr, stable = 0, True, True
    for row in rows:
        # Permit timebase quantisation, never silently drop or duplicate a frame.
        if abs(int(row['pts']) - count*period) > Fraction(1,2):
            cfr = False
        if 'duration' in row and abs(int(row['duration'])-period) >= 1:
            cfr = False
        if (int(row['width'])!=meta['width'] or int(row['height'])!=meta['height']
                or row['pix_fmt']!=meta['pix_fmt'] or int(row.get('interlaced_frame',0))
                or int(row.get('repeat_pict',0))
                or any(row.get(k,meta['color'][k])!=meta['color'][k] for k in _COLORS)):
            stable = False
        count += 1
    return count, cfr, stable


def _measure(path):
    sha = digest(path)
    fields = ('stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,time_base,'
              'duration,sample_aspect_ratio,start_pts,nb_frames,'+','.join(_COLORS)+
              ':stream_side_data=rotation:stream_disposition=attached_pic:format=duration')
    data = json.loads(_run(['ffprobe', *_INPUT, '-show_entries',fields,'-of','json','-i',str(path)]))
    streams = data['streams']
    videos = [v for v in streams if v['codec_type']=='video']
    if len(videos)!=1 or videos[0].get('disposition',{}).get('attached_pic'):
        raise ValueError('需要且仅允许一条普通视频流')
    v = videos[0]
    fps = Fraction(v['avg_frame_rate'])
    if not 0 < fps <= 240 or not all(1 <= v[k] <= 8192 for k in ('width','height')):
        raise ValueError('视频帧率或尺寸超出项目范围')
    errors = []
    duration = Fraction(v['duration'])
    info = dict(width=v['width'],height=v['height'],codec=v['codec_name'],pix_fmt=v['pix_fmt'],
                fps=int(fps) if fps.denominator==1 else float(fps),duration=float(duration),
                sha256=sha,audio=any(s['codec_type']=='audio' for s in streams),
                subtitles=any(s['codec_type']=='subtitle' for s in streams),
                color={k:v.get(k,'unknown') for k in _COLORS})
    if v.get('sample_aspect_ratio','1:1')!='1:1' or any(
            s.get('rotation',0) for s in v.get('side_data_list',[])):
        errors.append('不支持非方形像素或旋转元数据')
    with closing(_rows(path)) as rows:
        count,cfr,stable = _timing(rows,info,v['time_base'])
    if not count:
        raise ValueError('未解码出有效视频帧')
    info.update(frames=count,cfr=cfr and v.get('start_pts',0)==0)
    if not stable:
        errors.append('镜内存在画幅、像素格式、色彩变化或隔行扫描')
    if 'nb_frames' in v and int(v['nb_frames'])!=count:
        errors.append('解码帧数与容器声明不一致')
    if abs(duration-count/fps)>Fraction(1,1000):
        errors.append('视频流时长和解码帧数不符')
    if abs(Fraction(data['format']['duration'])-duration)>Fraction(3,1000):
        errors.append('容器与画面时长不符')
    return info,errors


def _command(path, first, last):
    return ['ffmpeg','-nostdin','-xerror',*_INPUT,'-i',str(path),'-map','0:v:0',
            '-fps_mode','passthrough','-vf',f'trim=start_frame={first-1}:end_frame={last}']


def _proxy(path, first, last):
    cmd = _command(path, first, last)
    cmd[-1] += ',scale=96:54:flags=area,format=gray'
    with _pipe(cmd+['-f','rawvideo','pipe:1']) as pipe:
        for _ in range(last-first+1):
            frame=pipe.read(_SIZE)
            if len(frame)!=_SIZE:
                raise ValueError('候选对比解码帧数不足')
            yield frame
        if pipe.read(1):
            raise ValueError('候选对比出现多余帧')


def _rgb_hash(path,first,last):
    cmd = _command(path, first, last)
    cmd[-1] += ',format=rgb24'
    return _run(cmd+['-f','hash','-hash','sha256','pipe:1'])


def _stats(left,right,first,last):
    from itertools import zip_longest
    count=acc=peak=0
    index=1
    tracks=[dict(cuts=[],black=[],duplicates=[],flicker=[],mean_step=0) for _ in range(2)]
    prev,before,prior=[None,None],[None,None],[0,0]
    for count, pair in enumerate(zip_longest(left,right),1):
        a,b=pair
        if a is None or b is None or len(a)!=len(b):
            raise ValueError('源片段与候选帧数或尺寸不同')
        delta=cuts._delta(a,b)
        acc+=delta
        if delta>peak:
            index,peak=count,delta
        for k,(frame,track) in enumerate(zip(pair,tracks)):
            if sum(v<=10 for v in frame)>=len(frame)*.99:
                cuts._mark(track['black'],count)
            if prev[k] is not None:
                d=cuts._delta(frame,prev[k])
                track['mean_step']+=d
                if d==0:
                    cuts._mark(track['duplicates'],count)
                if d>=20:
                    track['cuts'].append(count)
                if min(prior[k],d)>=12 and cuts._delta(frame,before[k]) < min(prior[k],d)*.25:
                    track['flicker'].append(count-1)
                prior[k]=d
            before[k],prev[k]=prev[k],frame
    if count!=last-first+1:
        raise ValueError('对照区间帧数不符')
    for track in tracks:
        track['mean_step']=round(track['mean_step']/max(1,count-1),4)
    return dict(first=first,last=last,frames=count,mean_luma_delta=round(acc/count,4),
                peak_luma_delta=round(peak,4),peak_frame=index,source=tracks[0],candidate=tracks[1])


def _compare(source,path,first,last):
    n=last-first+1
    with closing(_proxy(source,first,last)) as a,closing(_proxy(path,1,n)) as b:
        report=_stats(a,b,first,last)
    report['identical_pixels']=(path==source and first==1) or (
        _rgb_hash(source,first,last)==_rgb_hash(path,1,n))
    return report


def probe(path: Path):
    """Read and validate one local full clip. Audio and subtitle flags are inventory."""
    path = _local(path)
    try:
        data, errors = _measure(path)
    except (KeyError,ZeroDivisionError,TypeError,OverflowError) as exc:
        raise ValueError('缺少有效视频规格、时戳或帧时长') from exc
    if not data['cfr']:
        errors.append('时戳不是从零开始的恒定帧率')
    if errors:
        raise ValueError('，'.join(errors))
    if digest(path) != data['sha256']:
        raise ValueError('检查过程中视频文件已变化')
    return data


def inspect(path: Path, source: Path, first: int, last: int, *, strict=True):
    """Compare a whole candidate with an inclusive one-based source interval."""
    if type(first) is not int or type(last) is not int or not 1<=first<=last or type(strict) is not bool:
        raise ValueError('原片起止帧或检查选项无效')
    source,path = _local(source), _local(path)
    try:
        src,problems=_measure(source)
        if last>src['frames']:
            raise ValueError('所选区间超过原片')
        media,other = (src,[]) if path==source else _measure(path)
    except (KeyError,ZeroDivisionError,TypeError,OverflowError) as exc:
        raise ValueError('缺少有效视频规格、时戳或帧时长') from exc
    errors=['原片：'+m for m in problems]+['候选：'+m for m in other]
    warnings=[]
    n=last-first+1
    if media['frames']!=n:
        diff=media['frames']-n
        errors.append(f"帧数不符：预计 {n}，实测 {media['frames']}，{'多' if diff>0 else '少'} {abs(diff)} 帧")
    if not src['cfr'] or not media['cfr']:
        errors.append('时戳不是从零开始的恒定帧率')
    if media['fps']!=src['fps']:
        errors.append('帧率不符')
    if abs(media['duration']-n/src['fps'])>.001:
        errors.append('时长不符')
    if (media['width'],media['height'])!=(src['width'],src['height']):
        errors.append('分辨率不符')
    if media['pix_fmt']!=src['pix_fmt']:
        (errors if strict else warnings).append('像素格式不符')
    if media['color']!=src['color']:
        (errors if strict else warnings).append('色彩声明不一致，需人工确认转换')
    if 'unknown' in media['color'].values() or 'unknown' in src['color'].values():
        warnings.append('色彩声明不完整，需人工核对')
    if media['audio'] or media['subtitles']:
        warnings.append('只采用画面，忽略候选音轨与字幕')
    if (src['audio'],src['subtitles'])!=(media['audio'],media['subtitles']):
        warnings.append('音轨或字幕配置不同')
    comparison={}
    if not errors:
        comparison=_compare(source,path,first,last)
        left,right=comparison['source'],comparison['candidate']
        if comparison['identical_pixels']:
            warnings.append('候选与基准解码画面相同，仅作对照')
        if left['cuts']!=right['cuts']:
            warnings.append('疑似切点位置变化，需回看')
        if any(right[k] for k in ('black','duplicates','flicker')):
            warnings.append('候选存在近黑、重复或闪烁提示，需回看')
    if digest(source)!=src['sha256'] or digest(path)!=media['sha256']:
        raise ValueError('检查过程中视频文件已变化')
    return dict(passed=not errors,errors=errors,warnings=warnings,source=src,media=media,comparison=comparison)

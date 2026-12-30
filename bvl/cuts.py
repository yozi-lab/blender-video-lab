"""Read-only shot analysis and frame-accurate edit decisions. No rendering or muxing."""
import heapq
from pathlib import Path
import subprocess

from . import edit, project as schema
from .storage import child, identifier

_WIDTH, _HEIGHT = 96, 54


def _decode(run, key, start, count):
    """Read an exact contiguous PNG window. No alternate input or fallback frames."""
    folder = child(run, 'shots', identifier(key), 'frames')
    for i in range(start, start+count):
        path = child(folder, f'frame_{i:04d}.png')
        if not path.is_file():
            raise ValueError(f'缺少正式帧 {key} F{i}')
    cmd = ['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file,pipe',
           '-f','image2','-start_number',str(start),'-start_number_range','1',
           '-c:v','png','-i','frame_%04d.png','-frames:v',str(count),
           '-vf',f'scale={_WIDTH}:{_HEIGHT}:flags=area,format=gray',
           '-fps_mode','passthrough','-f','rawvideo','pipe:1']
    size = _WIDTH * _HEIGHT
    with subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE) as reader:
        for i in range(count):
            pixels = reader.stdout.read(size)
            if len(pixels) != size:
                raise ValueError(f'正式帧解码不完整 {key} F{start+i}')
            yield pixels
        if reader.stdout.read(1) or reader.wait():
            raise ValueError(f'解码失败或多余画面 {key}')


def _delta(a,b):
    return sum(abs(x-y) for x,y in zip(a,b))/len(a)


def _mark(intervals,n):
    if intervals and intervals[-1][1] == n-1:
        intervals[-1][1] = n
    else:
        intervals.append([n,n])


def _scan(run, shot, retain):
    key, count = shot['id'], shot['frames']
    # Keep only actual cut endpoints and the last two proxy images.
    before = last = None
    saved, change, black, repeated, flicker = {}, [], [], [], []
    for n, current in enumerate(_decode(run,key,1,count),1):
        if n in retain:
            saved[n] = current
        if sum(v<=10 for v in current) >= len(current)*.99:
            _mark(black,n)
        if last is not None:
            d = _delta(current,last)
            if d == 0:
                _mark(repeated,n)
            if before is not None:
                strength = min(d,change[-1])
                if strength >= 12 and _delta(before,current) < strength*.25:
                    _mark(flicker,n-1)
            change.append(d)
        before, last = last, current

    def hold(values):
        for k,d in enumerate(values):
            if d > .75:
                return k
        return len(change)

    peak = max(change,default=0)
    report = dict(shot=key, frames=count, mean_delta=round(sum(change)/max(1,len(change)),4),
                  peak_delta=round(peak,4), peak_frame=change.index(peak)+2 if peak else None,
                  black=black, duplicates=repeated, flicker=flicker,
                  head=hold(change), tail=hold(reversed(change)))
    return report, change, saved


def _interval(item, shots, allow_text):
    required = {'shot','in','out'}
    if (not isinstance(item,dict) or not required <= item.keys()
            or set(item)-required-({'subtitle'} if allow_text else set())):
        raise ValueError('片段应提供 shot、in、out，只有剪辑表允许另填 subtitle')
    k = identifier(item['shot'])
    if k not in shots:
        raise ValueError(f'原片中无镜头 {k}')
    a = schema.integer(item['in'],'入点',1,shots[k]['frames'])
    schema.integer(item['out'],'出点',a,shots[k]['frames'])
    sub = item.get('subtitle','')
    if not isinstance(sub,str) or any(x in sub for x in ('<','>','\0')):
        raise ValueError('字幕请用纯文本，留空可移除该段字幕')
    return item


def _validate(spec, shots, original, total):
    if not isinstance(spec,dict) or set(spec)-{'events','protect','clips','target_frames'}:
        raise ValueError('剪辑计划支持 events、protect、clips 和 target_frames')
    if 'clips' in spec and 'target_frames' in spec:
        raise ValueError('指定 clips 时不同时指定 target_frames')
    clips = spec.get('clips',original)
    events, protect = spec.get('events',[]), spec.get('protect',[])
    if (not isinstance(clips,list) or not 1 <= len(clips) <= 500
            or not isinstance(events,list) or not isinstance(protect,list)):
        raise ValueError('需要 1～500 个剪辑片段，events 和 protect 须为列表')
    for c in clips:
        _interval(c, shots, True)
    protected = [_interval(c, shots, False) for c in protect]
    for e in events:
        if not isinstance(e,dict) or set(e) != {'shot','frame','label'}:
            raise ValueError('事件应提供 shot、frame、label')
        schema.text(e['label'],'事件名')
        protected.append(_interval({'shot':e['shot'],'in':e['frame'],'out':e['frame']},shots,False))

    limits = {}
    for item in protected:
        k,a,b = item['shot'],item['in'],item['out']
        if not any(c['shot']==k and c['in']<=a<=b<=c['out'] for c in clips):
            raise ValueError(f'{k} F{a}–{b} 的关键事件或保护区被裁剪')
        low,high = limits.get(k,(a,b))
        limits[k] = min(low,a),max(high,b)
    if 'target_frames' in spec:
        minimum = sum((limits[k][1]-limits[k][0]+1) if k in limits else 1 for k in shots)
        schema.integer(spec['target_frames'],'保留全部镜头及事件的目标帧数',minimum,total)
    return [dict(c) for c in clips], limits


def _trim(clips, changes, limits, remove):
    """Peel the least active available edge one frame at a time, retaining protected spans."""
    queue = []
    def offer(index, side):
        c = clips[index]
        k, a, b = c['shot'],c['in'],c['out']
        if a >= b:
            return
        low,high = limits.get(k,(b,a))
        if (side=='in' and a>=low) or (side=='out' and b<=high):
            return
        d = changes[k][a-1 if side=='in' else b-2]
        trimmed = a-1 if side=='in' else len(changes[k])+1-b
        heapq.heappush(queue, (d,trimmed,index,side))
    for i in range(len(clips)):
        offer(i,'in')
        offer(i,'out')
    while remove and queue:
        d,_,i,side = heapq.heappop(queue)
        c = clips[i]
        if c['in'] == c['out']:
            continue
        c[side] += 1 if side=='in' else -1
        c['max_removed'] = max(c.get('max_removed',0),d)
        offer(i,side)
        remove -= 1
    if remove:
        raise ValueError('目标时长与事件保护冲突')


def analyze(run: Path, project: dict, spec: dict) -> dict:
    """Inspect a preverified archive and return JSON-compatible decisions, never media."""
    shots = {s['id']:s for s in project['shots']}
    fps = project['render']['fps']
    total = sum(s['frames'] for s in shots.values())
    original = [{'shot':k,'in':1,'out':s['frames']} for k,s in shots.items()]
    clips,limits = _validate(spec,shots,original,total)
    mode = 'edl' if 'clips' in spec else 'auto' if 'target_frames' in spec else 'original'
    reports, changes, endpoints, suggestions = [], {}, {}, []
    for k,s in shots.items():
        retain = {c[side] for c in clips if c['shot']==k for side in ('in','out')}
        report, changes[k], endpoints[k] = _scan(run,s,retain)
        reports.append(report)
        for field, side in [('head','片头'), ('tail','片尾')]:
            if report[field] >= max(2, (fps+3)//4):
                suggestions.append(f"{k} {side}有 {report[field]} 个连续低变化间隔，核对是否有意停留。")
        for field,label in [('black','近黑'),('duplicates','疑似重帧'),('flicker','单帧突变')]:
            if report[field]:
                a,b = report[field][0]
                suggestions.append(f'{k} F{a}–{b} {label}，共 {len(report[field])} 段，建议回看。')
    if mode == 'auto':
        _trim(clips,changes,limits,total-spec['target_frames'])

    def edge(c,side):
        k,i = c['shot'],c[side]
        if i not in endpoints[k]:
            endpoints[k][i], = _decode(run,k,i,1)
        return endpoints[k][i]

    offset, cues, events, cuts = 0, [], [], []
    for index,c in enumerate(clips):
        key,a,b = c['shot'],c['in'],c['out']
        n = b-a+1
        subtitle = ' '.join(c.get('subtitle',shots[key].get('subtitle','')).split())
        reason = '按指定剪辑表采用' if mode=='edl' else '保留原镜头'
        if 'max_removed' in c:
            delta = c.pop('max_removed')
            dropped = shots[key]['frames']-b
            reason = f'按目标帧数，头部缩短 {a-1} 帧、尾部缩短 {dropped} 帧，最大邻帧差 {delta:.2f}/255'
            if delta > .75:
                suggestions.append(f'{key} 为满足目标长度已裁到活动区，请检查入出点。')
        c.update(first=offset+1,last=offset+n,subtitle=subtitle,reason=reason)
        cues.append(dict(frames=n,subtitle=subtitle))
        if index:
            previous = clips[index-1]
            d = _delta(edge(previous,'out'),edge(c,'in'))
            cuts.append(dict(at=offset+1,left=previous['shot'],right=key,delta=round(d,4)))
        for e in spec.get('events',[]):
            if e['shot']==key and a<=e['frame']<=b:
                events.append({**e,'global':offset+1+e['frame']-a})
        if subtitle and len(subtitle)*fps > n*8:
            suggestions.append(f'{key} 字幕超过每秒 8 字符，复查阅读时长。')
        offset += n
    srt = edit._captions(dict(render=project['render'],shots=cues))
    return dict(clips=clips,total=offset,source_total=total,seconds=offset/fps,fps=fps,
                mode=mode,shots=reports,cuts=cuts,events=sorted(events,key=lambda e:e['global']),
                suggestions=suggestions,srt=srt)

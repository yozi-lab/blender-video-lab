"""Compare a verified RGB master to the existing MP4, without making a movie."""
from fractions import Fraction
import json
import math
from statistics import mean

from . import candidate, cuts, project
from .storage import child

FF = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror']
PNG = ['-protocol_whitelist', 'file', '-f', 'image2', '-c:v', 'png',
       '-start_number_range', '1']
PROFILES = {'default': 'format=rgb24'}
for _n in ('601', '709'):
    _base = f'scale=in_color_matrix=bt{_n}:in_range=tv:out_range=pc'
    PROFILES['bt'+_n] = _base+',format=rgb24'
    PROFILES['center'+_n] = (_base+':flags=lanczos+accurate_rnd+full_chroma_int'
                            ':in_h_chr_pos=128:in_v_chr_pos=128,format=rgb24')
# Neither of these filter-only controls includes a video codec.
for _sub in ('420', '444'):
    PROFILES['sim'+_sub] = ('scale=out_color_matrix=bt709:in_range=pc:out_range=tv,'
                            f'format=yuv{_sub}p,'+PROFILES['center709'])


def _read(cmd):
    return candidate._run(cmd)


def db(mse):
    """Null represents an exact match (no non-finite numbers in JSON)."""
    return round(10*math.log10(255**2/mse), 4) if mse else None


def summary(values, first=1):
    pooled = mean(values)
    worst = max(values)
    return dict(mse=round(pooled, 5), db=db(pooled), worst=first+values.index(worst),
                worst_db=db(worst))


def parse_stats(data, count, field='mse_avg'):
    values = []
    for i, line in enumerate(data.decode().splitlines(), 1):
        fields = dict(pair.split(':', 1) for pair in line.split())
        mse = float(fields[field])
        if int(fields['n']) != i or not 0 <= mse <= 255**2:
            raise ValueError('逐帧误差无效或帧号不连续')
        values.append(mse)
    if len(values) != count:
        raise ValueError(f'画面对照应有 {count} 帧，实测 {len(values)} 帧')
    return values


def measure(movie, pattern, fps, first, count, profile):
    """Use frame indices only after candidate.probe has checked each original PTS."""
    inputs = [*PNG, '-framerate', str(fps), '-start_number', '1', '-i', str(pattern)]
    grid = f'settb=1/{fps},setpts=N'
    if profile.startswith('sim'):
        source = f'[0:v]trim=end_frame={count},{grid},split[raw][ref];[raw]'
    else:
        inputs = [*candidate._INPUT, '-i', str(movie), *inputs]
        source = (f'[1:v]trim=end_frame={count},{grid}[ref];'
                  f'[0:v]trim=start_frame={first-1}:end_frame={first-1+count},{grid},')
    graph = (source + PROFILES[profile] + ',format=gbrp[test];[ref]format=gbrp[master];'
             '[test][master]psnr=stats_file=-:shortest=1:repeatlast=0')
    cmd = [*FF, *inputs, '-filter_complex', graph, '-an', '-sn', '-f', 'null', '-']
    return parse_stats(_read(cmd), count)


def yuv(movie, pattern, fps, first, count, matrix):
    # The encoder input did not survive. Compare native decoded planes with
    # a reconstructed 4:2:0 control, not a claim about pure codec loss.
    grid = f'settb=1/{fps},setpts=N'
    graph = (f'[1:v]trim=end_frame={count},{grid},scale=out_color_matrix={matrix}:'
             'in_range=pc:out_range=tv,format=yuv420p[ref];'
             f'[0:v]trim=start_frame={first-1}:end_frame={first-1+count},{grid}[test];'
             '[test][ref]psnr=stats_file=-:shortest=1:repeatlast=0')
    data = _read([*FF,*candidate._INPUT,'-i',str(movie),*PNG,'-framerate',str(fps),
                  '-start_number','1','-i',str(pattern),'-filter_complex',graph,
                  '-an','-sn','-f','null','-'])
    return {k:parse_stats(data,count,'mse_'+k) for k in 'yuv'}


def select(metrics, spans, matrix):
    """Choose once on the first five frames of each shot. Never tune on holdout."""
    training = [i for a,b in spans for i in range(a-1, min(a+4,b))]
    held = [list(range(a+4, b)) for a,b in spans]
    tests = [i for group in held for i in group]
    base = metrics['default']
    matrices = {'bt709': ['bt709'], 'smpte170m': ['bt601'], 'bt470bg': ['bt601'],
                'unknown': ['bt601','bt709']}[matrix]
    best = min(matrices, key=lambda k: sum(metrics[k][i] for i in training))
    profile = 'center'+best[2:]
    trial = metrics[profile]

    def better(indices):
        return bool(indices) and sum(trial[i]-base[i] for i in indices) < 0

    ok = better(training) and all(better(group) for group in held)
    return dict(matrix=best, trial=profile, profile=profile if ok else 'default',
                training=len(training), holdout=len(tests),
                improved=sum(trial[i] < base[i] for i in tests),
                baseline_db=db(mean(base[i] for i in tests)) if tests else None,
                holdout_db=db(mean(trial[i] for i in tests)) if tests else None)


def alignment(original, decoded):
    """96 x 54 luma screen, including both sides of shot cuts. Ties are ambiguous."""
    if len(original) != len(decoded) or not original:
        raise ValueError('源片与解码帧数不符')
    suspect, steps = [], []
    for i, frame in enumerate(decoded):
        same = cuts._delta(frame, original[i])
        other = min((cuts._delta(frame, original[j]) for j in (i-1, i+1)
                     if 0 <= j < len(original)), default=same)
        if same-other > .25 and other < .8*same:
            suspect.append(i+1)
        steps.append([round(x, 4) for x in (
            cuts._delta(original[i], original[i-1]) if i else 0,
            cuts._delta(frame, decoded[i-1]) if i else 0, same, other)])
    return dict(suspect=suspect, steps=steps)


def focus(items, count, w, h):
    if not isinstance(items, list) or len(items) > 24:
        raise ValueError('每片最多检查 24 处指定细节')
    result = {}
    for item in items:
        if not isinstance(item, dict) or item.keys() != {'frame','box','label'}:
            raise ValueError('每处细节须有 frame、box、label')
        n = project.integer(item['frame'], '源帧', 1, count)
        if n in result:
            raise ValueError('细节帧重复')
        project.text(item['label'], '说明')
        x,y,width,height = item['box']
        project.integer(x, 'x', 0, w-1)
        project.integer(y, 'y', 0, h-1)
        project.integer(width, '框宽', 1, w-x)
        project.integer(height, '框高', 1, h-y)
        result[n] = item
    return result


def _png_info(pattern, count):
    fields = 'pix_fmt,color_range,color_space,color_primaries,color_transfer'
    info = _read(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-f', 'image2',
                  '-start_number', '1', '-start_number_range', '1', '-read_intervals', '%+#'+str(count),
                  '-show_entries', 'frame='+fields, '-of', 'json', '-i', str(pattern)])
    rows = json.loads(info)['frames']
    if len(rows) != count or any(row != rows[0] for row in rows):
        raise ValueError('正式帧色彩声明或数量不一致')
    return {k:rows[0][k] for k in fields.split(',')}


def _frame_hashes(pattern, first, count, vf):
    data = _read([*FF, *PNG, '-start_number', str(first), '-i', str(pattern),
                  '-frames:v', str(count), '-vf', vf+',format=rgb24',
                  '-fps_mode', 'passthrough', '-f', 'framehash', '-hash', 'sha256', '-'])
    hashes = [s.rsplit(b',',1)[-1].strip() for s in data.splitlines() if not s.startswith(b'#')]
    if len(hashes) != count:
        raise ValueError('预览像素校验帧数不符')
    return hashes


def verify_preview(pattern, preview, first, count, w, h):
    expected = _frame_hashes(pattern, 1, count, f'scale={w}:{h}:flags=area')
    actual = _frame_hashes(preview, first, count, 'null')
    for n, (a,b) in enumerate(zip(expected,actual), first):
        if a != b:
            raise ValueError(f'预览与正式帧缩小后的像素不符 F{n}')


def _audio(movie, frames, fps):
    data = _read(['ffprobe', *candidate._INPUT, '-select_streams', 'a:0', '-show_entries',
                  'stream=sample_rate,channels,start_pts,duration_ts,time_base', '-of', 'json',
                  '-i', str(movie)])
    row, = json.loads(data)['streams']
    duration = Fraction(row['time_base'])*int(row['duration_ts'])
    if (int(row['start_pts']) or int(row['sample_rate']) != 48000
            or abs(duration - Fraction(frames,fps)) > Fraction(1,48000)):
        raise ValueError('原片音轨起点、采样率或时长不符')
    return dict(channels=row['channels'], samples=round(duration*48000))


def analyze(run, source, preview_root, preview):
    movie = child(run, 'film.mp4')
    video = candidate.probe(movie)
    n, fps = source['total'], source['render']['fps']
    if any(video[k] != source['video'][k] for k in
           ('width','height','fps','frames','sha256','audio','subtitles')):
        raise ValueError('成片复核信息不一致')
    tags = video['color']
    if (tags['color_range'] != 'tv' or tags['color_space'] not in
            ('unknown','bt709','smpte170m','bt470bg') or video['pix_fmt'] != 'yuv420p'):
        raise ValueError('当前诊断只支持有限范围 8 位 4:2:0 和 601/709 矩阵')
    details = {k: [] for k in PROFILES}
    spans, original, shots = [], [], []
    png = None
    for shot in source['shots']:
        key, a, b = shot['id'], shot['first'], shot['last']
        count = b-a+1
        pattern = child(run, 'shots', key, 'frames')/'frame_%04d.png'
        info = _png_info(pattern, count)
        if (info['pix_fmt'] != 'rgb24' or info.get('color_range') != 'pc'
                or any(info.get(k) != tags[k] for k in ('color_primaries','color_transfer'))
                or (png and info != png)):
            raise ValueError('源 PNG 格式或色彩声明与诊断条件不符')
        png = info
        verify_preview(pattern, preview_root/'frame_%06d.png', a, count,
                       preview['width'], preview['height'])
        original.extend(cuts._decode(run, key, 1, count))
        spans.append((a, b))
        for profile, values in details.items():
            values.extend(measure(movie, pattern, fps, a, count, profile))
        shots.append(dict(shot=key, first=a, last=b,
                          profiles={k:summary(v[a-1:b], a) for k,v in details.items()}))
    temporal = alignment(original, list(candidate._proxy(movie,1,n)))
    if temporal['suspect']:
        raise ValueError(f"邻帧更接近画面，需核实错帧 {temporal['suspect'][:10]}")
    selected = select(details, spans, tags['color_space'])
    planes = {k:[] for k in 'yuv'}
    for shot,(a,b) in zip(shots,spans):
        pattern = child(run,'shots',shot['shot'],'frames')/'frame_%04d.png'
        for k,errs in yuv(movie, pattern, fps, a, b-a+1, selected['matrix']).items():
            planes[k].extend(errs)
    chroma = _read(['ffprobe', *candidate._INPUT, '-select_streams','v:0',
                    '-show_entries','stream=chroma_location','-of','json','-i',str(movie)])
    location = json.loads(chroma)['streams'][0].get('chroma_location','unknown')
    return dict(video=video, png=png, preview_pixels=n, temporal=temporal,
                chroma_location=location, yuv_mse=planes,
                yuv={k:summary(v) for k,v in planes.items()},
                audio=_audio(movie,n,fps) if video['audio'] else None,
                selected=selected, shots=shots, mse=details,
                profiles={k:summary(v) for k,v in details.items()})


def version():
    return _read(['ffmpeg','-version']).decode().splitlines()[0]


def voice_samples(path):
    """Decode the recording to a sample count only, never synthesize or play it."""
    raw = _read([*FF, '-protocol_whitelist','file','-format_whitelist',
                 'wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,flac,ogg,aac','-i',str(path),
                 '-map','0:a:0','-vn','-ac','2','-ar','48000','-f','s16le','-'])
    if not raw or len(raw)%4:
        raise ValueError('配音采样不完整')
    return len(raw)//4


def _one(movie, frame, profile, path):
    graph = f'trim=start_frame={frame-1}:end_frame={frame},'+PROFILES[profile]
    png = _read([*FF, *candidate._INPUT, '-i',str(movie), '-map','0:v:0', '-vf',graph,
                 '-frames:v','1','-c:v','png','-f','image2pipe','-'])
    with path.open('xb') as out:
        out.write(png)


def _compare_png(master, still, box=None):
    prefix = 'format=gbrp'
    if box:
        x,y,w,h = box
        prefix += f',crop={w}:{h}:{x}:{y}'
    graph = f'[0:v]{prefix}[a];[1:v]{prefix}[b];[a][b]psnr=stats_file=-:shortest=1:repeatlast=0'
    cmd = [*FF, '-protocol_whitelist','file','-i',str(master),
           '-protocol_whitelist','file','-i',str(still), '-filter_complex',graph,
           '-f','null','-']
    return parse_stats(_read(cmd),1)[0]


def proofs(run, source, quality, boxes, output, recheck):
    """Re-read every still and match its measured error to the full sequence."""
    from . import render
    movie = child(run, 'film.mp4')
    fps = source['render']['fps']
    w,h = source['render']['width'],source['render']['height']
    worst = quality['profiles']['default']['worst']
    boxes.setdefault(worst,dict(frame=worst,box=[w//4,h//4,w//2,h//2],label='默认解码整帧误差最大'))
    samples = []
    for n,item in boxes.items():
        shot = next(s for s in source['shots'] if s['first'] <= n <= s['last'])
        local = n-shot['first']+1
        master = child(run,'shots',shot['id'],'frames',f'frame_{local:04d}.png')
        row = dict(item, shot=shot['id'], local=local, seconds=(n-1)/fps,
                   master='../../'+master.relative_to(run.parent).as_posix())
        for key,profile in [('before','default'),('after',quality['selected']['profile'])]:
            path = child(output,f'{run.name}-{n}-{key}.png')
            if not recheck:
                _one(movie,n,profile,path)
            if (not render.valid_png(path,w,h)
                    or _compare_png(master,path) != quality['mse'][profile][n-1]):
                raise ValueError(f'静帧与逐帧测量不一致 F{n} {profile}')
            error = _compare_png(master,path,item['box'])
            row[key] = dict(path=path.name, mse=error, db=db(error))
        samples.append(row)
    return samples

"""Offline Wan 2.1 VACE layout plus explicitly gated ComfyUI loopback calls.

The graph is rebuilt from typed fields, never accepted from a file or a service.
No server discovery, polling, global interrupt, retries or model installation.
"""
from fractions import Fraction
import hashlib
import http.client
import json
from pathlib import Path
import re
import secrets

from .project import integer
from .storage import plain


MODEL_FPS = 16
WINDOW = 81
MAX_BYTES = 256 * 1024 ** 2
DEPTH_RE = r'bvl-[0-9a-f]{16}\.mp4'
JOB_RE = r'[A-Za-z0-9_-]{1,128}'


def timing(frames, fps):
    """Keep input duration (N/fps) distinct from the last sampled time ((N-1)/fps)."""
    integer(frames, '源帧数', 1, 9999)
    integer(fps, '源帧率', 1, 240)
    # Match the upstream 4n+1 grid. Integer fractions avoid floating-point ties.
    samples = 4 * max(1, round(Fraction(4 * frames, fps))) + 1
    rate = 24 if fps == 24 else MODEL_FPS
    generated = (samples - 1) * rate // MODEL_FPS + 1
    return dict(source_frames=frames, source_fps=fps, model_frames=samples,
                model_fps=MODEL_FPS, output_frames=generated, output_fps=rate,
                extra_frames=generated-frames if rate == fps else None,
                last_depth_offset=(samples-1)*fps/MODEL_FPS, duration=frames/fps)


def _graph(t, w, h, prompt, depth, seed, steps, drop):
    graph = {}

    def node(key, kind, **inputs):
        graph[key] = dict(class_type=kind, inputs=inputs)
        return [key, 0]

    unet = node('model', 'UNETLoader', unet_name='wan2.1_vace_1.3B_fp16.safetensors',
                weight_dtype='default')
    model = node('shift', 'ModelSamplingSD3', model=unet, shift=8.0)
    clip = node('clip', 'CLIPLoader', clip_name='umt5_xxl_fp8_e4m3fn_scaled.safetensors',
                type='wan', device='default')
    vae = node('vae', 'VAELoader', vae_name='wan_2.1_vae.safetensors')
    positive = node('positive', 'CLIPTextEncode', clip=clip, text=prompt)
    negative = node('negative', 'CLIPTextEncode', clip=clip,
                    text='flicker, distorted geometry, oversaturation, watermark')
    source = node('depth', 'LoadVideo', file=depth)
    controls = node('images', 'GetVideoComponents', video=source)
    count = t['model_frames']
    conditioned = node('vace', 'WanVaceToVideo', positive=positive, negative=negative,
                       vae=vae, width=w, height=h, length=count, batch_size=1,
                       strength=1., control_video=controls)
    if count > WINDOW:
        model = node('windows', 'WanContextWindowsManual', model=model, context_length=WINDOW,
                     context_overlap=30, context_schedule='standard_uniform', context_stride=1,
                     closed_loop=False, fuse_method='pyramid', freenoise=True,
                     retain_first_frame=False, split_conds_to_windows=False)
    generated = node('sample', 'KSampler', model=model, positive=conditioned,
                     negative=['vace',1], latent_image=['vace',2], seed=seed, steps=steps,
                     cfg=6., sampler_name='uni_pc', scheduler='simple', denoise=1.)
    latent = node('trim', 'TrimVideoLatent', samples=generated, trim_amount=['vace',3])
    frames = node('decode', 'VAEDecode', samples=latent, vae=vae)
    if t['output_fps'] == 24:
        rife = node('rife', 'FrameInterpolationModelLoader', model_name='rife_v4.26.safetensors')
        times3 = node('interp', 'FrameInterpolate', interp_model=rife, images=frames, multiplier=3)
        high = node('high', 'CreateVideo', images=times3, fps=48.)
        chosen = node('pick', 'VideoFrameSample', video=high, num_frames=t['output_frames'],
                      strategy='uniform', seed=0)
        frames = node('interpolated', 'GetVideoComponents', video=chosen)
    if drop:
        frames = node('boundary', 'ImageFromBatch', image=frames, batch_index=0,
                      length=t['source_frames'])
    video = node('video', 'CreateVideo', images=frames, fps=float(t['output_fps']))
    node('save', 'SaveVideo', video=video, filename_prefix='bvl/vace', format='mp4', codec='h264')
    return graph


def plan(*, frames, fps, width, height, prompt, depth_file='depth.mp4', seed=0, steps=20,
         endpoint='strict'):
    """Build the isolated ComfyUI API graph; never read media or call HTTP."""
    t = timing(frames, fps)
    integer(width, '宽度', 16, 8192)
    integer(height, '高度', 16, 8192)
    integer(seed, '种子', 0, 2**53-1)
    integer(steps, '采样步数', 1, 100)
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>16000 or '\0' in prompt:
        raise ValueError('提示词为空或无效')
    if not isinstance(depth_file,str) or (depth_file!='depth.mp4' and not re.fullmatch(DEPTH_RE,depth_file)):
        raise ValueError('深度素材须使用指定的本机文件名')
    if endpoint not in ('strict','drop_boundary'):
        raise ValueError('只支持严格对齐或显式丢弃区间右端点')
    blockers = []
    if fps not in (16,24):
        blockers.append('仅支持 16 或 24 fps，不自动转速')
    if width%16 or height%16:
        blockers.append('VACE 宽高须为 16 的倍数，不能静默缩放')
    drop = endpoint=='drop_boundary' and t['extra_frames']==1
    if t['extra_frames']==1 and not drop:
        blockers.append('额外 1 帧位于区间右端点，需要明确选择是否舍弃')
    elif t['extra_frames'] not in (None,0,1):
        blockers.append('模型采样网格与片段长度不符，需重选区间')
    t['selected_frames'] = t['output_frames'] - int(drop)
    t['dropped_boundary'] = drop
    workflow = _graph(t,width,height,prompt,depth_file,seed,steps,drop) if not blockers else None
    return dict(provider='wan-vace-1.3b', timing=t, allowed=not blockers,
                blockers=blockers, endpoint=endpoint, workflow=workflow,
                depth=dict(file=depth_file,frames=t['model_frames'],fps=MODEL_FPS,
                           width=width,height=height))


def _request(method, route, body=None, content_type='application/json', verify=None):
    # HTTPConnection uses neither environment proxies nor redirects.
    conn = http.client.HTTPConnection('127.0.0.1',8188,timeout=60)
    try:
        conn.request(method, route, body=body, headers={'Content-Type':content_type})
        reply = conn.getresponse()
        if reply.status != 200:
            raise RuntimeError(f'本地 ComfyUI 返回 HTTP {reply.status}，需核对任务状态')
        if verify is not None:
            total = 0
            sha = hashlib.sha256()
            for block in iter(lambda: reply.read(1024**2), b''):
                total += len(block)
                if total > MAX_BYTES:
                    raise ValueError('回读的深度素材超限')
                sha.update(block)
            if total==0 or sha.hexdigest()!=verify:
                raise ValueError('本机 ComfyUI 深度素材摘要不符')
            return
        raw = reply.read(4*1024**2+1)
        if len(raw)>4*1024**2:
            raise ValueError('ComfyUI 响应过大')
        data = json.loads(raw)
        if not isinstance(data,dict):
            raise ValueError('ComfyUI 响应格式无效')
        return data
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError) as exc:
        raise RuntimeError('本机 ComfyUI 请求未确认，停止自动操作，请核对队列') from None
    finally:
        conn.close()


def _require(approved, expected_sha256):
    if approved is not True:
        raise ValueError('未明确批准本地生成')
    if not isinstance(expected_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',expected_sha256):
        raise ValueError('须指定已核验深度文件的完整摘要')
    return 'bvl-'+expected_sha256[:16]+'.mp4'


def _read_depth(path):
    path = Path(path)
    if path.suffix.lower()!='.mp4' or not plain(path).is_file() or not 0<path.stat().st_size<=MAX_BYTES:
        raise ValueError('只能上传已核验的本地深度 MP4，最大 256 MiB')
    return path.read_bytes()


def _verify_input(name, sha):
    _request('GET','/view?type=input&filename='+name,verify=sha)


def upload_depth(path, expected_sha256, *, approved=False):
    """Send the single verified file to local input. Never request overwrite."""
    name = _require(approved, expected_sha256)
    data = _read_depth(path)
    if hashlib.sha256(data).hexdigest()!=expected_sha256:
        raise ValueError('本地深度文件已变动')
    marker = 'bvl'+secrets.token_hex(16)
    body = (f'--{marker}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\nfalse\r\n'
            f'--{marker}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
            'Content-Type: video/mp4\r\n\r\n').encode()+data+f'\r\n--{marker}--\r\n'.encode()
    response = _request('POST','/upload/image',body,'multipart/form-data; boundary='+marker)
    if (response.get('name')!=name or response.get('subfolder','')!=''
            or response.get('type')!='input'):
        raise RuntimeError('本地上传未确认或文件名冲突，请检查 ComfyUI 输入区')
    _verify_input(name, expected_sha256)
    return name


def submit(*, approved=False, expected_sha256=None, **options):
    """No arbitrary user graphs, callbacks or model paths."""
    name = _require(approved, expected_sha256)
    result = plan(**options)
    if not result['allowed']:
        raise ValueError('；'.join(result['blockers']))
    if name != options.get('depth_file'):
        raise ValueError('工作流深度文件与批准摘要不一致')
    _verify_input(name, expected_sha256)
    response = _request('POST','/prompt',json.dumps({'prompt':result['workflow']}).encode())
    task = response.get('prompt_id')
    if not isinstance(task,str) or not re.fullmatch(JOB_RE,task):
        raise RuntimeError('本地生成状态未确认，请核对队列')
    return dict(id=task,status='queued')


def query(task_id):
    """Read one result. An absent history entry does not mean failure."""
    if not isinstance(task_id,str) or not re.fullmatch(JOB_RE,task_id):
        raise ValueError('任务编号无效')
    row = _request('GET','/history/'+task_id).get(task_id)
    if not isinstance(row,dict) or not isinstance(row.get('status'),dict):
        return dict(id=task_id,status='unknown',files=[])
    status = row['status']
    if status.get('status_str')=='error':
        return dict(id=task_id,status='failed',files=[])
    if not status.get('completed') or status.get('status_str')!='success':
        return dict(id=task_id,status='running',files=[])
    outputs = row.get('outputs',{})
    saved = outputs.get('save',{}) if isinstance(outputs,dict) else {}
    files = []
    if isinstance(saved,dict):
        for entries in saved.values():
            if not isinstance(entries,list):
                continue
            for item in entries:
                if not isinstance(item,dict) or item.get('type')!='output':
                    continue
                sub, name = item.get('subfolder',''),item.get('filename')
                if (not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+\.mp4',name)
                        or sub not in ('','bvl')):
                    raise RuntimeError('ComfyUI 输出名无效')
                files.append((sub+'/' if sub else '')+name)
    if not files:
        raise RuntimeError('本机生成未返回可用的视频文件名')
    return dict(id=task_id,status='succeeded',files=files)

"""Video-reference adapters. Preflight checks config. Only submit/status use HTTP.

The controller approves one request, binds media fingerprints, and keeps the
provider task ID. This module never uploads files, polls, retries, or downloads.
"""
import hashlib
import json
import math
import os
import re
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


_ARK = 'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
_ALI = 'https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api/v1'
_ALI_CREATE = '/services/aigc/video-generation/video-synthesis'
_RATIOS = ('16:9', '4:3', '1:1', '3:4', '9:16', '21:9')
_PIXELS = {
    '480p': ((854,480), (752,560), (640,640), (560,752), (480,854), (992,432)),
    '720p': ((1280,720), (1112,834), (960,960), (834,1112), (720,1280), (1470,630)),
    '1080p': ((1920,1080), (1664,1248), (1440,1440), (1248,1664), (1080,1920), (2206,946)),
    '4k': ((3840,2160), (3326,2494), (2880,2880), (2494,3326), (2160,3840), (4398,1886)),
}


def _model(model_id, resolutions, images):
    ali = model_id == 'happywan'
    return dict(model_id=model_id, provider='bailian' if ali else 'ark',
                resolutions=resolutions, max_images=images,
                min_seconds=2 if ali else 4, max_seconds=45 if ali else 30)


MODELS = {
    'seedance-2.5': _model('doubao-seedance-2-5-260628', tuple(_PIXELS), 30),
    'seedance-2.5-flash': _model('doubao-seedance-2-5-flash-261115', ('480p','720p'), 10),
    'seedance-2.6': _model('doubao-seedance-2-6-261215', ('720p','1080p','4k'), 30),
    'seedance-2.6-flash': _model('doubao-seedance-2-6-flash-261215', ('480p','720p','1080p'), 10),
    'happywan': _model('happywan', ('480p','720p','1080p'), 50),
}


def _profile(model):
    if not isinstance(model, str) or model not in MODELS:
        raise ValueError('未知云端视频模型')
    return MODELS[model]


def reference_issues(model, width, height, fps, seconds, size_bytes):
    """Local metadata check only. It cannot prove what is hosted at a remote URL."""
    m = _profile(model)
    ark = m['provider'] == 'ark'
    low, high, aspect = (300,6000,2.5) if ark else (240,4096,8)
    problems = []
    if any(type(i) is not int or not low <= i <= high for i in (width, height)):
        problems.append(f'参考视频每边需为 {low}～{high} 像素')
    else:
        if max(width,height) > min(width,height)*aspect:
            problems.append(f'参考视频长短边比不得超过 {aspect}')
        if ark and not 407696 <= width*height <= 8847360:
            problems.append('方舟参考视频总像素需在 407696 到 8847360 范围内')
    if type(fps) not in (float,int) or not 24 <= fps <= 60:
        problems.append('参考视频帧率需在 24 到 60 fps 之间')
    if type(seconds) not in (float,int) or not 2 <= seconds <= m['max_seconds']:
        problems.append(f"单个参考视频时长须为 2～{m['max_seconds']} 秒")
    if type(size_bytes) is not int or not 0 < size_bytes <= 200_000_000:
        problems.append('参考视频单文件需大于零且不超过 200 MB')
    return problems


def _body(model, prompt, seconds, resolution, ratio, video, images):
    mid = MODELS[model]['model_id']
    if model == 'happywan':
        media = [dict(type='reference_video', url=video)]
        media.extend(dict(type='reference_image', url=u) for u in images)
        return dict(model=mid, input=dict(prompt=prompt, media=media),
                    parameters=dict(reference_task_type='reference', audio=False,
                                    resolution=resolution.upper(), duration=seconds, ratio=ratio))
    content = [dict(type='text', text=prompt),
               dict(type='video_url', role='reference_video', video_url=dict(url=video))]
    content.extend(dict(type='image_url', role='reference_image', image_url=dict(url=u))
                   for u in images)
    return dict(model=mid, content=content, omni_reference_task_type='reference',
                resolution=resolution, ratio=ratio, duration=seconds, generate_audio=False)


def plan(model, prompt, seconds, resolution, ratio='16:9', *, images=0):
    """Return an auditable reference task with placeholders instead of actual URLs."""
    m = _profile(model)
    if not isinstance(prompt,str) or not prompt.strip() or '\x00' in prompt:
        raise ValueError('缺少有效提示词')
    if model == 'happywan' and len(prompt) > 25000:
        raise ValueError('HappyWan 提示词超过 25000 字符')
    if type(seconds) is not int or not m['min_seconds'] <= seconds <= m['max_seconds']:
        raise ValueError(f"{model} 输出须为 {m['min_seconds']}～{m['max_seconds']} 整秒")
    if type(images) is not int or not 0 <= images <= m['max_images']:
        raise ValueError(f"{model} 最多接受 {m['max_images']} 张参考图")
    if not isinstance(resolution,str) or resolution.lower() not in m['resolutions']:
        raise ValueError(f"{model} 支持的输出分辨率为 {', '.join(m['resolutions'])}")
    resolution = resolution.lower()
    if ratio == 'adaptive':
        width = height = None
    elif ratio in _RATIOS:
        width, height = _PIXELS[resolution][_RATIOS.index(ratio)]
    else:
        raise ValueError('不支持该输出比例。自适应模式也不保证输出尺寸与原片相同')
    payload = _body(model,prompt,seconds,resolution,ratio,'<video_url>',
                    [f'<image_url_{i+1}>' for i in range(images)])
    return dict(model=model, model_id=m['model_id'], provider=m['provider'], prompt=prompt,
                seconds=seconds, resolution=resolution, ratio=ratio, fps=24,
                width=width, height=height, images=images, manual=True, can_submit=True,
                reason='需自行备妥经授权的 HTTPS 素材地址，程序不提供上传或托管',
                endpoint=_ALI+_ALI_CREATE if model=='happywan' else _ARK, body=payload)


_LABEL = re.compile(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?')
_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,159}')


def validate_url(url):
    """Check syntax without resolving or fetching. Credentials and raw IPs are not allowed."""
    message = '素材需使用已授权的 HTTPS 域名地址，不能包含用户信息、片段或非标准端口'
    if (not isinstance(url,str) or not url.startswith('https://') or not url.isascii()
            or not url.isprintable() or any(x in url for x in (' ', '\\', '#'))):
        raise ValueError(message)
    try:
        parts = urlsplit(url)
        host = parts.hostname or ''
    except ValueError:
        raise ValueError(message) from None
    labels = host.split('.')
    if (not host or len(host)>253 or parts.netloc.lower() not in (host,host+':443')
            or len(labels)<2 or any(not _LABEL.fullmatch(s) for s in labels)
            or not re.fullmatch('[a-z]{2,63}',labels[-1])
            or labels[-1] in {'localhost','local','internal','lan','onion','arpa'}):
        raise ValueError(message)
    return url


def url_hash(url):
    return hashlib.sha256(validate_url(url).encode('ascii')).hexdigest()


def _env(key):
    return os.environ.get(key,'')


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError('模型服务发生重定向，已停止')


def _connection(model):
    ali = _profile(model)['provider']=='bailian'
    if ali:
        workspace = _env('DASHSCOPE_WORKSPACE_ID')
        if not _LABEL.fullmatch(workspace):
            raise ValueError('请配置合法的百炼北京工作空间 ID')
        api = _ALI.format(WorkspaceId=workspace)
    else:
        api = _ARK
    key = _env('DASHSCOPE_API_KEY' if ali else 'ARK_API_KEY')
    if not key or not key.isascii() or not key.isprintable() or ' ' in key:
        raise ValueError('未配置有效的模型服务密钥')
    return ali, api, key


def _request(model, task_id=None, body=None):
    ali, api, key = _connection(model)
    if ali:
        url = api + ('/tasks/'+task_id if task_id else _ALI_CREATE)
    else:
        url = api + ('/'+task_id if task_id else '')
    headers = {'Authorization':'Bearer '+key, 'Content-Type':'application/json'}
    if ali and body is not None:
        headers['X-DashScope-Async']='enable'
    payload = json.dumps(body,ensure_ascii=False).encode() if body is not None else None
    try:
        req = Request(url,data=payload,headers=headers,method='GET' if task_id else 'POST')
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        with opener.open(req,timeout=60) as response:
            raw = response.read(1024*1024+1)
        if len(raw) <= 1024*1024:
            data = json.loads(raw)
            if isinstance(data,dict):
                return data
    except (HTTPException, OSError, ValueError, RuntimeError, RecursionError):
        pass  # Exception bodies/URLs can carry authentication or signed query parameters.
    raise RuntimeError('模型请求结果未确认，请先核对服务端任务，禁止自动重发')


def _check_plan(request, count):
    if not isinstance(request,dict):
        raise ValueError('请提供已审核的完整请求')
    args = [request.get(k) for k in ('model','prompt','seconds','resolution','ratio')]
    checked = plan(*args, images=count)
    if request != checked:
        raise ValueError('模型计划已变动，请重新审核')
    return args


def preflight(request, count):
    """After authorization only. Check config without touching HTTP or returning it."""
    _check_plan(request,count)
    _connection(request['model'])


def submit(request, video, images=()):
    """One paid submission. Caller must have approved the complete plan and exact URLs."""
    if not isinstance(images,(tuple,list)):
        raise ValueError('请提供已审核的完整请求')
    args = _check_plan(request,len(images))
    body = _body(*args, validate_url(video), [validate_url(u) for u in images])
    data = _request(request['model'], body=body)
    result = data.get('output') if request['model']=='happywan' else data
    task_id = result.get('task_id' if request['model']=='happywan' else 'id') if isinstance(result,dict) else None
    if not isinstance(task_id,str) or not _ID.fullmatch(task_id):
        raise RuntimeError('无法确认模型服务的任务编号，请人工核对，禁止自动重发')
    return task_id


def validate_task(task_id):
    if not isinstance(task_id,str) or not _ID.fullmatch(task_id):
        raise ValueError('无效的任务编号')
    return task_id


def status(model, task_id):
    """A single status query. The URL is ephemeral and must not be persisted or logged."""
    validate_task(task_id)
    data = _request(model,task_id=task_id)
    ali = model=='happywan'
    content = data.get('output' if ali else 'content',{})
    state = content.get('task_status') if ali and isinstance(content,dict) else data.get('status')
    got_id = content.get('task_id') if ali and isinstance(content,dict) else data.get('id')
    states = {'PENDING':'pending','RUNNING':'pending','CANCELED':'failed',
              'FAILED':'failed','SUCCEEDED':'succeeded'} if ali else {
              'queued':'pending','running':'pending','cancelled':'failed','expired':'failed',
              'failed':'failed','succeeded':'succeeded'}
    if not isinstance(state,str) or state not in states or got_id != task_id:
        raise RuntimeError('无法确认任务状态或任务编号不匹配')
    url = None
    if states[state]=='succeeded':
        try:
            url = validate_url(content.get('video_url') if isinstance(content,dict) else None)
        except ValueError:
            raise RuntimeError('模型输出地址缺失或不符合 HTTPS 要求') from None
    usage = data.get('usage',{})
    keys = ('total_tokens','completion_tokens','video_count','duration','fps','SR',
            'input_video_duration','output_video_duration')
    safe = {k:v for k,v in usage.items() if k in keys and type(v) in (int,float)
            and 0<=v<1e16 and math.isfinite(v)} if isinstance(usage,dict) else {}
    return dict(state=states[state],url=url,usage=safe)

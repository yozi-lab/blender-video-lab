"""Prepare locally. Submit one precisely authorized request without implicit retries."""
import json
import os
import re

from . import assets, candidate, guides, local_video, providers, render
from .storage import child, copy_checked, digest, identifier, read_json

LOCAL = 'wan-vace-1.3b'


def _file(base, value):
    if not isinstance(value, str):
        raise ValueError('输入文件应相对于本次方案目录')
    return assets._source(child(base,*value.split('/')))


def _urls(count):
    try:
        images = json.loads(os.environ.get('BVL_IMAGE_URLS','[]'))
        if not isinstance(images,list) or len(images) != count:
            raise ValueError()
        return [os.environ['BVL_REFERENCE_URL'], *images]
    except (KeyError,ValueError):
        raise ValueError('请核对已授权的参考地址及图片数量') from None


def _url_hashes(count):
    return [providers.url_hash(url) for url in _urls(count)]


def _record(path, folder, name, limit=None):
    frozen = child(folder,name)
    if limit is not None and path.stat().st_size > limit:
        raise ValueError('参考素材超出允许大小')
    sha = digest(path)
    copy_checked(path, frozen, sha, max_bytes=limit)
    return dict(file=name, sha256=sha, bytes=frozen.stat().st_size)


def _guide(folder, ref, target, kind, media, item):
    """Bind generated references to their published path, source scene and sample grid."""
    runs = folder.parent.parent
    area = child(runs,'guides')
    manifest = child(ref.parent,'guide.json')
    if not manifest.exists():
        if area.resolve() in ref.resolve().parents:
            raise ValueError('工程参考目录下缺少 guide.json')
        return
    published = child(area,identifier(ref.parent.name,64),'reference.mp4')
    if ref.resolve() != published.resolve():
        raise ValueError('工程参考必须从原发布位置读取')
    snapshot = _record(manifest,folder,'guide.json',4*1024*1024)
    data = read_json(child(folder,'guide.json'))
    run = child(runs,identifier(target['run'],80))
    batch_path = child(run,'batch.json')
    batch = read_json(batch_path)
    shot = identifier(target['shot'])
    scene_sha = digest(child(run,'shots',shot,'scene.blend'))
    job = next((job for job in batch['jobs'] if job['id']==shot),None)
    if (batch.get('run') != run.name or not job or job['sha256'] != scene_sha
            or job['frames'] < target['last']
            or any(job[k] != target[k] for k in ('width','height','fps'))):
        raise ValueError('参考源工程与目标批次不符')
    times = guides.samples(target['first'],target['last'],target['fps'],kind,
                           data.get('hold_boundary'))
    expected = dict(media, schema=1, file='reference.mp4', sha256=item['sha256'],
                    run=run.name, shot=shot, first=target['first'], last=target['last'],
                    kind=kind, blender=batch['blender'], source_fps=target['fps'],
                    scene_sha256=scene_sha, batch_sha256=digest(batch_path),
                    times=times, frames=len(times), width=target['width'], height=target['height'],
                    fps=16 if kind=='depth' else target['fps'])
    if any(data.get(k)!=v or type(data.get(k))!=type(v) for k,v in expected.items()):
        raise ValueError('参考清单与源版本、镜头、区间、采样或文件不符')
    item.update(guide_sha256=snapshot['sha256'],guide_kind=kind)


def prepare(folder, spec, base, target):
    model = spec['model']
    if model == 'manual':
        if 'reference' in spec or 'images' in spec:
            raise ValueError('只读导入不发送素材，请在 origin 记录外部来源与参考版本')
        return dict(scope='manual', inputs=[])
    if model != LOCAL and model not in providers.MODELS:
        raise ValueError('未知模型')
    ref = _file(base, spec.get('reference'))
    if ref.suffix.lower()!='.mp4':
        raise ValueError('只允许本地 MP4 参考视频')
    limit = local_video.MAX_BYTES if model==LOCAL else 200_000_000
    inputs = [_record(ref, folder, 'reference.mp4',limit)]
    media = candidate.probe(child(folder,'reference.mp4'))
    if media['audio'] or media['subtitles']:
        raise ValueError('只允许明确准备的无声、无字幕参考视频')
    _guide(folder,ref,target,'depth' if model==LOCAL else 'clay',media,inputs[0])
    n = target['last']-target['first']+1
    fps, width, height = target['fps'], target['width'], target['height']
    if model == LOCAL:
        if spec.get('images') or spec['limit_fen'] or spec['estimate_fen']:
            raise ValueError('本地深度模式只接受单条参考，服务费用应填零')
        sha = inputs[0]['sha256']
        opts = dict(frames=n, fps=fps, width=width, height=height, prompt=spec['prompt'],
                    seed=spec.get('seed',0), steps=spec.get('steps',20),
                    endpoint=spec.get('endpoint','strict'), depth_file=f'bvl-{sha[:16]}.mp4')
        graph = local_video.plan(**opts)
        if not graph['allowed']:
            raise ValueError('，'.join(graph['blockers']))
        if (media['fps'], media['frames'], media['width'], media['height']) != (
                16, graph['timing']['model_frames'], width, height):
            raise ValueError('深度输入需与预定 16 fps 采样网格和画幅完全一致')
        return dict(scope='local', inputs=inputs, options=opts, adapter=graph)
    if n%fps or media['frames']*fps != n*media['fps']:
        raise ValueError('云端要求整秒且参考时长与所选源区间一致')
    images = spec.get('images',[])
    if not isinstance(images,list):
        raise ValueError('images 应为图片文件名列表')
    plan = providers.plan(model, spec['prompt'], n//fps, spec.get('resolution'),
                          spec.get('ratio','16:9'), images=len(images))
    issues = providers.reference_issues(model,media['width'],media['height'],media['fps'],
                                        media['duration'],inputs[0]['bytes'])
    if issues:
        raise ValueError('，'.join(issues))
    if plan['fps'] != fps or (plan['width'],plan['height']) != (width,height):
        raise ValueError('模型输出无法保证与原镜头的尺寸、帧率完全一致')
    if spec['estimate_fen'] <= 0:
        raise ValueError('云端任务需要已核对的非零估算费用')
    for i,item in enumerate(images):
        path = _file(base,item)
        frozen = _record(path, folder, f'image-{i+1}.png')
        if not render.valid_png(child(folder,frozen['file']),width,height):
            raise ValueError('外观参考须为与目标尺寸一致的 8 位 RGB PNG')
        inputs.append(frozen)
    return dict(scope='cloud', inputs=inputs, adapter=plan,
                addresses=_url_hashes(len(images)) if os.environ.get('BVL_REFERENCE_URL') else [])


def check_inputs(root, request):
    for f in request['inputs']:
        if digest(child(root, f['file'])) != f['sha256']:
            raise ValueError('参考素材已变化')
        if 'guide_sha256' in f and digest(child(root,'guide.json')) != f['guide_sha256']:
            raise ValueError('参考清单已变化')


def pre_send(request):
    """Public URL strings never enter the plan or display output."""
    if request['scope'] == 'cloud':
        if not request['addresses'] or not request['adapter'].get('can_submit'):
            raise ValueError('未绑定明确的 HTTPS 素材地址，或当前模型仅支持手工交接')
        if _url_hashes(len(request['inputs'])-1) != request['addresses']:
            raise ValueError('外部地址与授权清单不符')


def preflight(request):
    """Validate configuration after approval and before recording uncertain delivery."""
    if request['scope'] == 'cloud':
        pre_send(request)
        providers.preflight(request['adapter'],len(request['inputs'])-1)
        return
    if request['scope'] != 'local':
        raise ValueError('手工导入不支持提交')
    inputs = request['inputs']
    opts = request['options']
    if (len(inputs) != 1 or inputs[0]['file'] != 'reference.mp4'
            or not 0 < inputs[0]['bytes'] <= local_video.MAX_BYTES
            or opts.get('depth_file') != 'bvl-'+inputs[0]['sha256'][:16]+'.mp4'):
        raise ValueError('本地深度输入与计划不符')
    graph = local_video.plan(**opts)
    if not graph['allowed'] or graph != request['adapter']:
        raise ValueError('工作流已变更，需重新审批')


def send(root, request):
    if request['scope'] == 'cloud':
        urls = _urls(len(request['inputs'])-1)
        if [providers.url_hash(u) for u in urls] != request['addresses']:
            raise ValueError('参考地址已变化')
        return providers.submit(request['adapter'], urls[0], urls[1:])
    preflight(request)
    sha = request['inputs'][0]['sha256']
    options = request['options']
    name = local_video.upload_depth(child(root,'reference.mp4'),sha,approved=True)
    if name != options['depth_file']:
        raise ValueError('本地输入与授权版本不同')
    return local_video.submit(**options,approved=True,expected_sha256=sha)['id']


def validate_task(scope, task):
    """Validate one externally confirmed task ID without contacting the service."""
    if scope == 'cloud':
        return providers.validate_task(task)
    if scope == 'local' and isinstance(task,str) and re.fullmatch(local_video.JOB_RE,task):
        return task
    raise ValueError('无效的任务类型或编号')


def query(scope, model, task):
    validate_task(scope,task)
    if scope == 'cloud':
        response = providers.status(model,task)
        # Do not retain temporary media URLs or raw HTTP responses.
        result = dict(state=response['state'])
        if response.get('usage'):
            result['usage'] = response['usage']
        return result
    state = local_video.query(task)['status']
    return dict(state=dict(unknown='pending',running='pending',succeeded='succeeded',
                           failed='failed')[state])

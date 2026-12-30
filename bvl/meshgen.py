"""Local Hunyuan3D single-image generation and isolated GLB ingestion."""
import hashlib
import http.client
import json
from pathlib import Path
import re
import secrets
import struct
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlencode

from . import tools
from .storage import child, digest, identifier, lock, plain, read_json, write_json

PNG_LIMIT = 24 * 1024**2
GLB_LIMIT = 128 * 1024**2
CHECKPOINT = 'hunyuan3d-dit-v2_fp16.safetensors'


def register(commands):
    p = commands.add_parser('meshgen', help='本机单图生成三维网格、回收 GLB、独立导入 Blender')
    p.add_argument('name')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--reference', type=Path, help='从 PNG 离线准备本地 Hunyuan3D 工作流')
    group.add_argument('--submit', action='store_true', help='上传给本机 ComfyUI 8188 并提交一次')
    group.add_argument('--collect', action='store_true', help='只查询已提交任务并回收输出')
    group.add_argument('--import-glb', type=Path, help='离线接收独立 GLB')
    group.add_argument('--build', action='store_true', help='本地导入 GLB 并复查新工程')
    p.add_argument('--wait', type=int, default=0, help='配合 --collect，最多轮询多少秒')


def _graph(prefix):
    def node(kind, **inputs):
        return dict(class_type=kind, inputs=inputs)
    return {
        '1': node('LoadImage', image=prefix+'.png'),
        '2': node('ImageOnlyCheckpointLoader', ckpt_name=CHECKPOINT),
        '3': node('CLIPVisionEncode', clip_vision=['2',1], image=['1',0], crop='center'),
        '4': node('Hunyuan3Dv2Conditioning', clip_vision_output=['3',0]),
        '5': node('ModelSamplingAuraFlow', model=['2',0], shift=1.0),
        '6': node('EmptyLatentHunyuan3Dv2', resolution=3072, batch_size=1),
        '7': node('KSampler', seed=17, steps=20, cfg=8., sampler_name='euler',
                  scheduler='normal', denoise=1., model=['5',0], positive=['4',0],
                  negative=['4',1], latent_image=['6',0]),
        '8': node('VAEDecodeHunyuan3D', samples=['7',0], vae=['2',2],
                  num_chunks=8000, octree_resolution=256),
        '10': node('VoxelToMesh', voxel=['8',0], algorithm='surface net', threshold=.6),
        '9': node('SaveGLB', mesh=['10',0], filename_prefix='mesh/'+prefix),
    }


def _read(path, suffix, cap):
    if path.suffix.lower() != suffix or not plain(path).is_file() or not 0 < path.stat().st_size <= cap:
        raise ValueError(f'请使用合法的本地 {suffix} 文件，最大 {cap//1024**2} MiB')
    with path.open('rb') as stream:
        data = stream.read(cap+1)
    if len(data) > cap:
        raise ValueError('素材超过大小上限')
    return data


def _reference(data):
    if len(data) < 45 or data[:16] != b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR':
        raise ValueError('参考图应为 RGB 或 RGBA PNG')
    w,h,depth,mode = struct.unpack('>IIBB', data[16:26])
    if not (1 <= w <= 4096 and 1 <= h <= 4096 and depth == 8 and mode in (2,6)):
        raise ValueError('需要 8 位 RGB 或 RGBA PNG，单边至多 4096 像素')
    # Validate the actual PNG stream without letting a filename select a protocol.
    cmd = ['ffmpeg','-v','error','-xerror','-f','png_pipe','-err_detect','crccheck+explode',
           '-i','pipe:0','-frames:v','1','-f','null','-']
    if subprocess.run(cmd,input=data,stderr=subprocess.DEVNULL,timeout=20).returncode:
        raise ValueError('参考图解码失败')


def _object(pairs):
    d = dict(pairs)
    if len(pairs) != len(d) or 'uri' in d:
        raise ValueError('拒绝重复字段或外部资源，请用单文件内嵌 GLB')
    return d


def check_glb(data):
    """Check container boundaries and internal resources before invoking the importer."""
    if not 28 < len(data) <= GLB_LIMIT:
        raise ValueError('GLB 大小无效')
    tag,ver,total,n,kind = struct.unpack_from('<4sIII4s', data)
    if (tag != b'glTF' or ver != 2 or total != len(data) or kind != b'JSON'
            or not 0 < n <= min(total-28,4*1024**2) or n%4):
        raise ValueError('需要完整的 GLB 2.0')
    size,tag = struct.unpack_from('<I4s', data,20+n)
    if tag != b'BIN\0' or not size or size%4 or size+n+28 != total:
        raise ValueError('需要一个内嵌缓冲区')
    try:
        doc = json.loads(data[20:20+n].decode('utf-8'),object_pairs_hook=_object)
        if doc['asset']['version'] != '2.0' or len(doc['buffers']) != 1:
            raise ValueError('不支持该模型版本或缓冲区')
        length = doc['buffers'][0]['byteLength']
        if type(length) is not int or not 0 < length <= size or size-length > 3:
            raise ValueError('GLB 内嵌缓冲区长度不符')
        meshes,views = doc['meshes'],doc['bufferViews']
        if not isinstance(meshes,list) or not meshes or not isinstance(views,list) or not views:
            raise ValueError('GLB 缺少三维网格或缓冲区视图')
        for view in views:
            offset,count = view.get('byteOffset',0),view['byteLength']
            if (view['buffer'] != 0 or type(offset) is not int or type(count) is not int
                    or offset < 0 or count <= 0 or offset+count > length):
                raise ValueError('GLB 数据超出缓冲区')
        for image in doc.get('images',[]):
            i = image['bufferView']
            if type(i) is not int or not 0 <= i < len(views):
                raise ValueError('GLB 缺少内嵌贴图')
        for accessor in doc['accessors']:
            count = accessor['count']
            if type(count) is not int or not 0 < count <= 16_000_000:
                raise ValueError('GLB 属性数量超限')
    except (KeyError, IndexError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('GLB 结构无效') from exc


def _request(method, route, body=None, mime='application/json', *, limit=None):
    # http.client deliberately ignores environment proxies and never follows redirects.
    conn = http.client.HTTPConnection('127.0.0.1',8188,timeout=30)
    try:
        conn.request(method,route,body,{'Content-Type':mime})
        reply = conn.getresponse()
        if reply.status != 200:
            raise RuntimeError(f'本机 ComfyUI 返回 HTTP {reply.status}')
        cap = limit or 4*1024**2
        data = reply.read(cap+1)
        if len(data) > cap:
            raise ValueError('本机响应超过上限')
        if limit:
            return data
        result = json.loads(data)
        if not isinstance(result,dict):
            raise ValueError('本机响应格式无效')
        return result
    except (OSError,http.client.HTTPException,UnicodeError,json.JSONDecodeError) as exc:
        raise RuntimeError('本机服务未响应或回执不完整，先核对本机队列') from exc
    finally:
        conn.close()


def _submit(root, state):
    prefix = state['prefix']
    raw = _read(child(root,'reference.png'),'.png',PNG_LIMIT)
    if hashlib.sha256(raw).hexdigest() != state['reference_sha']:
        raise ValueError('参考图摘要已变化')
    name = prefix+'.png'
    boundary = secrets.token_hex(20)
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\nfalse\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
            'Content-Type: image/png\r\n\r\n').encode()+raw+f'\r\n--{boundary}--\r\n'.encode()
    reply = _request('POST','/upload/image',body,'multipart/form-data; boundary='+boundary)
    if (reply.get('type') != 'input' or reply.get('subfolder') != '' or reply.get('name') != name
            or _request('GET','/view?type=input&filename='+name,limit=PNG_LIMIT) != raw):
        raise ValueError('上传回执或回读图与准备记录不一致')
    # Persist ambiguity before the only non-idempotent queue call.
    write_json(root/'job.json',dict(state,state='unconfirmed'))
    reply = _request('POST','/prompt',json.dumps(dict(prompt=_graph(prefix))).encode())
    token = reply.get('prompt_id')
    if not isinstance(token,str) or not re.fullmatch('[A-Za-z0-9_-]{1,96}',token):
        raise ValueError('未取得有效的本机任务回执，请核对队列')
    state.update(state='queued',prompt_id=token)
    write_json(root/'job.json',state)


def _collect(root,state,wait):
    token = state['prompt_id']
    end = time.monotonic()+wait
    while True:
        entry = _request('GET','/history/'+token).get(token)
        if entry:
            status = entry.get('status',{}) if isinstance(entry,dict) else {}
            if not isinstance(status,dict) or status.get('status_str') != 'success' or not status.get('completed'):
                raise RuntimeError('本机生成未成功，请检查对应历史任务')
            break
        remaining = end-time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(2,remaining))
    try:
        item, = entry['outputs']['9']['3d']
        filename = item['filename']
        if (item['subfolder'] != 'mesh' or item['type'] != 'output'
                or not re.fullmatch(state['prefix']+r'_[0-9]+_?\.glb',filename)):
            raise ValueError('GLB 名称、来源或任务不匹配')
    except (KeyError,TypeError,ValueError) as exc:
        raise ValueError('保存节点未返回唯一的本任务 GLB') from exc
    query = urlencode(dict(type='output',subfolder='mesh',filename=filename))
    data = _request('GET','/view?'+query,limit=GLB_LIMIT)
    check_glb(data)
    target = child(root,'model.glb')
    with TemporaryDirectory(dir=root) as temp:
        path = Path(temp)/'model.glb'
        path.write_bytes(data)
        sha = digest(path)
        if target.exists() and digest(target) != sha:
            raise ValueError('同名模型与本机输出不符')
        if not target.exists():
            path.rename(target)
    state.update(state='downloaded',glb_sha=sha)
    write_json(root/'job.json',state)


def _build(root,state):
    folder = child(root,'asset')
    script = Path(__file__).with_name('meshgen_blender.py').resolve()
    if folder.exists():
        raise FileExistsError('已有导入结果，请先核查')
    with TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        data = _read(child(root,'model.glb'),'.glb',GLB_LIMIT)
        if hashlib.sha256(data).hexdigest() != state['glb_sha']:
            raise ValueError('模型摘要已变化')
        check_glb(data)
        (work/'input.glb').write_bytes(data)
        cmd = [tools.blender(),'-b','--factory-startup','--disable-autoexec']
        for action in ('import','check'):
            subprocess.run(cmd+['--python-exit-code','1','-P',str(script),'--',action],
                           cwd=work,check=True,stdout=subprocess.DEVNULL,timeout=300)
            if action == 'import':
                (work/'input.glb').unlink()
        info = read_json(work/'inspection.json')
        state.update(state='built',blend_sha=digest(work/'model.blend'),inspection=info)
        work.rename(folder)
    write_json(root/'job.json',state)


def _prepare(root,args):
    if root.exists():
        raise FileExistsError('此名称已使用，请换新名称')
    root.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as temp:
        work = Path(temp)
        if args.reference:
            data = _read(args.reference,'.png',PNG_LIMIT)
            _reference(data)
            (work/'reference.png').write_bytes(data)
            prefix = 'bvl-'+secrets.token_hex(12)
            write_json(work/'workflow.json',_graph(prefix))
            state = dict(state='planned',prefix=prefix,reference_sha=digest(work/'reference.png'))
        else:
            data = _read(args.import_glb,'.glb',GLB_LIMIT)
            check_glb(data)
            (work/'model.glb').write_bytes(data)
            state = dict(state='imported',glb_sha=digest(work/'model.glb'))
        write_json(work/'job.json',state)
        work.rename(root)


def command(runs,args):
    root = child(runs,'meshgen',identifier(args.name,64)).absolute()
    if not 0 <= args.wait <= 3600 or (args.wait and not args.collect):
        raise ValueError('--wait 仅配合 --collect，范围 0 到 3600 秒')
    if args.reference or args.import_glb:
        _prepare(root,args)
    with lock(root):
        state = read_json(child(root,'job.json'))
        stage = state['state']
        if stage not in ('planned','unconfirmed','queued','imported','downloaded','built'):
            raise ValueError('未知任务状态')
        if stage in ('planned','unconfirmed','queued','downloaded') or 'prefix' in state:
            if (not isinstance(state['prefix'],str) or not re.fullmatch(r'bvl-[0-9a-f]{24}',state['prefix'])
                    or read_json(child(root,'workflow.json')) != _graph(state['prefix'])
                    or digest(child(root,'reference.png')) != state['reference_sha']):
                raise ValueError('本机工作流或参考图已改变')
        if stage in ('queued','downloaded') and (not isinstance(state['prompt_id'],str)
                or not re.fullmatch('[A-Za-z0-9_-]{1,96}',state['prompt_id'])):
            raise ValueError('无效任务 ID')
        if stage in ('imported','downloaded','built') and digest(child(root,'model.glb')) != state['glb_sha']:
            raise ValueError('GLB 摘要与记录不符')
        if stage == 'built' and (digest(child(root,'asset','model.blend')) != state['blend_sha']
                                 or read_json(child(root,'asset','inspection.json')) != state['inspection']):
            raise ValueError('已生成工程或复查记录发生变化')
        if args.submit:
            if stage != 'planned':
                raise ValueError('此工作流不可重复提交')
            _submit(root,state)
        elif args.collect:
            if stage != 'queued':
                raise ValueError('缺少已确认的排队任务')
            _collect(root,state,args.wait)
        elif args.build:
            if stage not in ('imported','downloaded'):
                raise ValueError('需先取得已校验 GLB')
            _build(root,state)
        result = dict(state,folder=str(root))
        if 'glb_sha' in state:
            result['glb'] = str(root/'model.glb')
        if 'blend_sha' in state:
            result['blend'] = str(root/'asset/model.blend')
        return result

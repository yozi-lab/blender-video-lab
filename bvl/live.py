"""Private Blender session. Run python3 -m bvl.live for newline-delimited MCP stdio."""
import argparse
from contextlib import contextmanager, ExitStack
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from . import live_bridge, tools
from .storage import copy_checked, digest, read_json, _unique, _invalid


VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
LIMIT = 65536


def _stop(proc):
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


@contextmanager
def session(source, frame=1, edit=False):
    """Delay Blender launch until the first valid tool call. One command at a time."""
    with ExitStack() as stack:
        proc = None
        reply = None
        def call(name, args):
            nonlocal proc, reply
            live_bridge.validate(name, args, edit)
            if proc is None:
                if source.suffix.lower() != '.blend':
                    raise ValueError('仅接受本机可信的独立 .blend 工程')
                folder = Path(stack.enter_context(TemporaryDirectory(prefix='bvl-live-')))
                copied = folder/'copy.blend'
                copy_checked(source, copied, digest(source))
                reply = folder/'reply.json'
                proc = subprocess.Popen([
                    tools.blender(), '-b', '--factory-startup', '--disable-autoexec', '-t', '2',
                    str(copied), '--python-exit-code', '1', '-P', str(Path(live_bridge.__file__).resolve()),
                    '--', str(frame), 'edit' if edit else 'read'
                ], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                stack.callback(_stop, proc)
            if proc.poll() is not None:
                raise RuntimeError('Blender 已退出，请重启本次会话')
            proc.stdin.write((json.dumps([name,args]) + '\n').encode('ascii'))
            proc.stdin.flush()
            deadline = time.monotonic() + 180
            while not reply.exists():
                if proc.poll() is not None and not reply.exists():
                    raise RuntimeError('无法加载工程或 Blender 已退出')
                if time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError('操作超时，已关闭临时 Blender，请新建会话')
                time.sleep(.025)
            result = read_json(reply)
            reply.unlink()
            if 'error' in result:
                raise ValueError(result['error'])
            return result['data']
        yield call


def _tool_result(call, name, args):
    try:
        value = call(name, args)
    except (RuntimeError, ValueError) as exc:
        return dict(isError=True,content=[dict(type='text',text=str(exc))])
    except (OSError, subprocess.SubprocessError):
        return dict(isError=True,content=[dict(type='text',text='无法读取工程或连接本机 Blender')])
    if 'png' in value:
        item = dict(type='image',mimeType='image/png',data=value['png'])
    else:
        item = dict(type='text',text=json.dumps(value,ensure_ascii=False,allow_nan=False))
    return dict(isError=False,content=[item])


def serve(reader, writer, call, edit=False):
    state = 'new'

    def send(ident, result=None, code=None, message=None):
        obj = dict(jsonrpc='2.0', id=ident)
        if code is None:
            obj['result'] = result
        else:
            obj['error'] = dict(code=code, message=message)
        writer.write((json.dumps(obj,allow_nan=False)+'\n').encode('ascii'))
        writer.flush()

    while True:
        line = reader.readline(LIMIT+1)
        if not line:
            return
        try:
            if len(line) > LIMIT:
                while line and not line.endswith(b'\n'):
                    line = reader.readline(LIMIT+1)
                raise ValueError('请求过长')
            request = json.loads(line.decode('utf-8'),object_pairs_hook=_unique,parse_constant=_invalid)
        except (ValueError, RecursionError):
            send(None,code=-32700,message='Invalid JSON or message exceeds 64 KiB')
            continue
        if (not isinstance(request,dict) or request.get('jsonrpc') != '2.0'
                or not isinstance(request.get('method'),str)
                or ('id' in request and type(request['id']) not in (int,str))):
            send(None,code=-32600,message='Invalid Request')
            continue
        method = request['method']
        if 'id' not in request:
            if method == 'notifications/initialized' and state == 'offered':
                state = 'ready'
            continue
        ident, params = request['id'], request.get('params',{})
        if not isinstance(params,dict):
            send(ident,code=-32602,message='Invalid params')
        elif method == 'initialize' and state == 'new':
            version = params.get('protocolVersion')
            if (not isinstance(version,str) or not isinstance(params.get('clientInfo'),dict)
                    or not isinstance(params.get('capabilities'),dict)):
                send(ident,code=-32602,message='Missing protocolVersion, capabilities or clientInfo')
                continue
            state = 'offered'
            send(ident,dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                            capabilities=dict(tools={}),serverInfo=dict(name='bvl-live',version='1.0')))
        elif method == 'ping':
            send(ident,{})
        elif state != 'ready':
            send(ident,code=-32002,message='Initialize first')
        elif method == 'tools/list':
            send(ident,dict(tools=live_bridge.catalog(edit)))
        elif method == 'tools/call':
            name, args = params.get('name'), params.get('arguments',{})
            try:
                live_bridge.validate(name,args,edit)
            except ValueError as exc:
                send(ident,code=-32602,message=str(exc))
                continue
            send(ident,_tool_result(call,name,args))
        else:
            send(ident,code=-32601,message='Method not found')


def _arguments(parser):
    parser.add_argument('--blend',required=True,type=Path,help='本机可信且打包完整的 .blend')
    parser.add_argument('--frame',type=int,default=1,help='本次会话使用的帧号')
    parser.add_argument('--edit',action='store_true',help='允许临时焦距、灯光功率调整与撤销')


def register(commands):
    p = commands.add_parser('live',help='检查本地 Blender MCP 副本和试渲')
    _arguments(p)
    p.add_argument('--smoke',action='store_true',help='验证相机试渲；配合 --edit 核对调整和恢复')


def _smoke_edit(call, original):
    reason = original['camera_locked']
    if not reason and not 1 <= original['lens'] <= 5000:
        reason = '焦距超出安全调整范围'
    if not reason:
        tool = 'set_camera'
        args = dict(factor=1.05 if original['lens'] < 4700 else .95)
        report = dict(tested_camera=original['camera'])
        def value(info):
            return info['lens']
    else:
        lamp = original['editable_light']
        if not lamp:
            return dict(skipped_camera=reason, skipped_light='没有能安全调整的非零功率灯光',
                        undo=False, restore=False)
        tool = 'set_light'
        args = dict(light=lamp, factor=.95)
        report = dict(skipped_camera=reason, tested_light=lamp)
        def value(info):
            return info['lights'][lamp]
    for reset in ('undo','restore'):
        changed = call(tool,args)
        if value(changed) == value(original) or call(reset,{}) != original:
            raise ValueError('临时调整或恢复未通过检查')
        report[reset] = True
    return report


def command(runs, args):
    before = digest(args.blend)
    with session(args.blend, args.frame, args.edit) as call:
        original = call('scene_info',{})
        result = dict(scene=original,source_sha256=before)
        if args.smoke:
            if args.edit:
                result.update(_smoke_edit(call, original))
            result['preview_base64_length'] = len(call('camera_preview',{})['png'])
    if digest(args.blend) != before:
        raise ValueError('原工程在会话中发生变化')
    return result


def main():
    parser = argparse.ArgumentParser(description='Blender Video Lab MCP stdio')
    _arguments(parser)
    args = parser.parse_args()
    with session(args.blend,args.frame,args.edit) as call:
        serve(sys.stdin.buffer,sys.stdout.buffer,call,args.edit)


if __name__ == '__main__':
    main()

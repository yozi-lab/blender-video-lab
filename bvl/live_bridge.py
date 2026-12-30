"""Allow-listed operations shared by the stdio controller and its private Blender child."""
import base64
import json
from pathlib import Path
import sys


def _tool(name, description, **fields):
    return dict(name=name, description=description,
                inputSchema=dict(type='object', properties=fields, required=list(fields),
                                 additionalProperties=False))


READ = [
    _tool('scene_info', '查看当前帧、相机焦距、灯光功率与场景对象摘要。'),
    _tool('camera_preview', '用本机 CPU 试渲当前相机，返回最长边 640 像素的 PNG。'),
]
ADJUST = [
    _tool('set_camera', '按原焦距倍数调整当前透视相机，仅修改临时副本。',
          factor=dict(type='number', minimum=.75, maximum=1.25)),
    _tool('set_light', '按原功率倍数调整场景中指定名称的灯，仅修改临时副本。',
          light=dict(type='string', minLength=1, maxLength=255),
          factor=dict(type='number', minimum=0, maximum=3)),
    _tool('undo', '撤销临时副本的上一次调整。'),
    _tool('restore', '恢复临时副本内本次会话的全部相机和灯光调整。'),
]


def catalog(edit):
    return READ + ADJUST if edit else READ


def validate(name, args, edit):
    item = next((t for t in catalog(edit) if t['name'] == name), None)
    if not item:
        raise ValueError('未知工具或未启用 --edit')
    fields = item['inputSchema']['properties']
    if not isinstance(args, dict) or args.keys() != fields.keys():
        raise ValueError('操作参数与工具定义不符')
    for key, spec in fields.items():
        value = args[key]
        if spec['type'] == 'string':
            if (not isinstance(value, str) or not value.strip() or '\0' in value
                    or len(value) > spec['maxLength']):
                raise ValueError('需要灯光名称')
        elif type(value) not in (int, float) or not spec['minimum'] <= value <= spec['maximum']:
            raise ValueError('调整倍数超出范围')


def _locked(obj):
    if obj is None or (obj.type == 'CAMERA' and obj.data.type != 'PERSP'):
        return '当前帧没有透视相机'
    if obj.data.users != 1 or obj.data.animation_data or getattr(obj,'animation_data',None):
        return '无法安全调整共享或动画数据'
    return None


class Adjustments:
    """Maintain an undo stack. Factors always refer to the unmodified datablock."""
    def __init__(self, scene, edit):
        self.scene = scene
        self.edit = edit
        self.history = []

    def apply(self, name, args):
        validate(name, args, self.edit)
        if name in ('undo', 'restore'):
            while self.history:
                obj, key, value = self.history.pop()
                setattr(obj, key, value)
                if name == 'undo':
                    break
            return
        if len(self.history) >= 64:
            raise ValueError('请先撤销或恢复已有调整')
        if name == 'set_camera':
            obj = self.scene.camera
            key = 'lens'
        elif name == 'set_light':
            obj = self.scene.objects.get(args['light'])
            if not obj or obj.type != 'LIGHT':
                raise ValueError('场景中没有指定的灯')
            key = 'energy'
        else:
            raise ValueError('不是调整操作')
        reason = _locked(obj)
        if reason:
            raise ValueError(reason)
        data = obj.data
        old = getattr(data, key)
        initial = next((v for o, k, v in self.history if o == data and k == key), old)
        target = initial * args['factor']
        if key == 'lens' and not 1 <= target <= 5000:
            raise ValueError('镜头焦距超出范围')
        setattr(data, key, target)
        self.history.append((data, key, old))


def _info(scene, editor):
    cam = scene.camera
    lamps = [o for o in scene.objects if o.type == 'LIGHT']
    usable = next((o for o in lamps if o.data.energy > 0 and not _locked(o)), None)
    lights = {o.name: o.data.energy for o in lamps[:128]}
    if usable and usable.name not in lights:
        lights.popitem()
        lights[usable.name] = usable.data.energy
    names = [o.name for o in scene.objects]
    return dict(frame=scene.frame_current, camera=cam.name if cam else None,
                camera_locked=_locked(cam), editable_light=usable.name if usable else None,
                lens=cam.data.lens if cam and cam.data.type == 'PERSP' else None,
                light_count=len(lamps), lights=lights,
                object_count=len(names), objects=names[:64], changes=len(editor.history))


def _preview(bpy, scene, file):
    if not scene.camera:
        raise ValueError('当前帧没有相机')
    render = scene.render
    render.engine = 'CYCLES'
    render.use_compositing = render.use_sequencer = render.use_multiview = False
    render.use_border = render.use_stamp = render.use_motion_blur = False
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 4
    size = max(render.resolution_x, render.resolution_y)
    render.resolution_percentage = 100
    render.resolution_x = max(4, round(render.resolution_x * min(640 / size, 1)))
    render.resolution_y = max(4, round(render.resolution_y * min(640 / size, 1)))
    render.image_settings.file_format = 'PNG'
    render.image_settings.color_mode = 'RGB'
    render.image_settings.color_depth = '8'
    if 'FINISHED' not in bpy.ops.render.render(write_still=False):
        raise ValueError('相机试渲未完成')
    bpy.data.images['Render Result'].save_render(str(file), scene=scene)
    return dict(png=base64.b64encode(file.read_bytes()).decode('ascii'))


def main():
    import bpy
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from bvl.scenes.audit import delivery_errors
    from bvl.storage import write_json

    root = Path.cwd()
    frame, policy = sys.argv[sys.argv.index('--')+1:]
    scene = bpy.context.scene
    if (not bpy.app.background or Path(bpy.data.filepath).resolve() != (root/'copy.blend').resolve()
            or delivery_errors(bpy, scene)):
        write_json(root/'reply.json', dict(error='工程未通过独立打包检查，需单场景、无外部依赖、驱动或脚本'))
        return
    if not scene.frame_start <= int(frame) <= scene.frame_end:
        write_json(root/'reply.json', dict(error='请求的帧号超出工程范围'))
        return
    scene.frame_set(int(frame))
    editor = Adjustments(scene, policy == 'edit')
    for line in sys.stdin.buffer:
        name, args = json.loads(line)
        try:
            validate(name, args, editor.edit)
            if name == 'camera_preview':
                data = _preview(bpy, scene, root/'trial.png')
            else:
                if name != 'scene_info':
                    editor.apply(name, args)
                    bpy.context.view_layer.update()
                data = _info(scene, editor)
            answer = dict(data=data)
        except ValueError as exc:
            answer = dict(error=str(exc))
        except RuntimeError:
            answer = dict(error='Blender 操作失败，请检查场景')
        write_json(root/'reply.json', answer)


if __name__ == '__main__':
    main()

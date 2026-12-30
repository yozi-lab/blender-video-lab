"""CPU motion proofs. Only the copied scene and its temporary workspace are writable."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import project, render, tools
from .storage import child, copy_checked, identifier, plain


# Constant code. Project strings and paths are never interpolated into Python.
_SETTINGS = """
import bpy, os
w, h, samples = map(int, os.environ['BVL_DRAFT'].split())
scene = bpy.context.scene
scene.cycles.device = 'CPU'
scene.cycles.samples = samples
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
r.image_settings.file_format = 'PNG'
r.image_settings.color_mode = 'RGB'
r.image_settings.color_depth = '8'
r.use_overwrite = False
r.use_placeholder = False
"""


def render_frames(run: Path, job: dict, dest: Path, width: int, height: int, samples: int):
    """Render the full shot into an empty, caller-owned preview staging directory."""
    frames = project.integer(job['frames'], '帧数', 1, 9999)
    project.integer(samples, '预览采样', 1, 16)
    for key, value in [('width', width), ('height', height)]:
        project.integer(value, key, 16, min(8192, job[key]))
        if value % 2:
            raise ValueError('预览宽高必须为偶数')

    source = child(run, 'shots', identifier(job['id']), 'scene.blend')
    dest = plain(dest).resolve(strict=True)
    if (not dest.is_dir() or dest.is_relative_to(run.resolve())
            or any((p/'snapshot.json').exists() for p in dest.parents)
            or any(dest.iterdir())):
        raise ValueError('预览只允许写入运行目录之外的独立空目录')

    with TemporaryDirectory(dir=dest, prefix='draft-') as tmp:
        work = Path(tmp)
        scene = work/'scene.blend'
        copy_checked(source, scene, job['sha256'])
        args = [tools.blender(), '-b', '--factory-startup', '--disable-autoexec', str(scene),
                '-E', 'CYCLES', '--python-exit-code', '1', '--python-expr', _SETTINGS,
                '-o', '//frame_####', '-x', '1', '-s', '1', '-e', str(frames), '-j', '1',
                '-a', '--', '--cycles-device', 'CPU']
        try:
            subprocess.run(args, cwd=work, env=dict(os.environ, BVL_DRAFT=f'{width} {height} {samples}'),
                           check=True, stdout=subprocess.DEVNULL)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'预览试渲失败，Blender 退出码 {exc.returncode}') from exc

        pictures = [child(work, f'frame_{i:04d}.png') for i in range(1, frames + 1)]
        for picture in pictures:
            if not render.valid_png(picture, width, height):
                raise RuntimeError(f'预览缺帧或图像无效 {picture.name}')
        for picture in pictures:
            os.link(picture, dest/picture.name)  # Fail on a collision, never replace a frame.

"""The controller validates saved data in an independent factory Blender process."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import tools
from .storage import copy_checked, digest, read_json

SCRIPT = Path(__file__).resolve().parent/'scenes'/'audit.py'


def inspect(scene, spec, log):
    with TemporaryDirectory(prefix='bvl-inspect-') as directory:
        root = Path(directory)
        isolated = root/'scene.blend'
        scene_sha = digest(scene)
        spec_sha = digest(spec)
        copy_checked(scene, isolated, scene_sha)
        copy_checked(spec, root/'spec.json', spec_sha)
        report = root/'audit.json'
        command = [tools.blender(), '-b', '--factory-startup', '--disable-autoexec',
                   str(isolated), '--python-exit-code', '2', '-P', str(SCRIPT),
                   '--', str(root/'spec.json'), str(report)]
        try:
            subprocess.run(command, cwd=root, check=True, stdout=log, stderr=subprocess.STDOUT)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('独立重开工程失败，请检查建场日志') from exc
        data = read_json(report)
        return dict(data, scene_sha256=scene_sha, spec_sha256=spec_sha)

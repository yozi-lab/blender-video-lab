"""Build a local ZIP from committed source and a verified showcase. Never upload anything."""
import argparse
import base64
from io import BytesIO
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bvl import material, pipeline, project, skills, tools
from bvl.storage import child, copy_checked, digest, identifier, lock

TOP = {'.gitattributes','.gitignore','README.md','README.en.md','SECURITY.md','NOTICE.md','LICENSE',
       'AGENTS.md','CLAUDE.md','Start.command','Start.cmd','Start.html','scene.py',
       '.github/workflows/verify.yml', 'docs/materials.html'}
MEDIA = {'docs/media/' + name for name in ('mark.svg','model.png','surface.png','light.png','orrery.png')}
MEDIA.update(f'docs/media/materials/{key}-{light}.jpg'
             for key in material.PRESETS for light in ('neutral','grazing'))
TYPES = {'docs': {'.md','.json'}, 'tests': {'.py'}, 'scripts': {'.py'}, 'addons': {'.py'},
         'bvl': {'.py','.html'}, 'examples': {'.py','.html','.json','.md'}}


def allowed(name):
    if name in TOP or name in MEDIA or name in skills.FILES:
        return True
    path = PurePosixPath(name)
    return (not path.is_absolute() and '\\' not in name and path.as_posix() == name
            and len(path.parts) > 1 and not any(p.startswith('.') for p in path.parts)
            and path.suffix in TYPES.get(path.parts[0], set()))


def embed(template, movie):
    if template.count(b'data-film=""') != 1:
        raise ValueError('Expected one offline film slot')
    return template.replace(b'data-film=""', b'data-film="data:video/mp4;base64,' +
                            base64.b64encode(movie) + b'"')


def archive(target, movie):
    git = subprocess.check_output(['git','archive','--format=zip','HEAD'], cwd=ROOT)
    with ZipFile(BytesIO(git)) as source, ZipFile(target,'x') as dest:
        if not (TOP | MEDIA | skills.FILES).issubset(source.namelist()):
            raise ValueError('Incomplete release inputs')
        for member in source.infolist():
            if member.is_dir():
                continue
            name = member.filename
            if not allowed(name) or stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError('Check release input: ' + name)
            payload = source.read(member)
            if name == 'Start.html':
                payload = embed(payload, movie)
            elif name == 'Start.cmd':
                payload = payload.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
            info = ZipInfo('Blender-Video-Lab/' + name, member.date_time)
            info.create_system = 3
            info.external_attr = (0o100755 if name == 'Start.command' else 0o100644) << 16
            dest.writestr(info, payload, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as bundle:
        if bundle.testzip() is not None:
            raise ValueError('Archive integrity check failed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',help='Verified run from examples/showcase/project.json')
    args = parser.parse_args()
    if subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=ROOT):
        raise ValueError('Commit the reviewed source before packaging')
    skills.catalog(ROOT)
    tools.configure_path()
    run = child(ROOT,'runs',identifier(args.run,80))
    parent = child(ROOT,'dist')
    parent.mkdir(exist_ok=True)
    dest = child(parent, run.name)
    if dest.exists():
        raise FileExistsError(dest)
    with lock(run), TemporaryDirectory(dir=parent) as temp:
        plan = project.load(run)
        if plan != project.source(ROOT/'examples/showcase/project.json'):
            raise ValueError('Only the included showcase may be bundled')
        pipeline.batch(run, plan)
        receipt = pipeline.verify(run,plan)
        stage = Path(temp)/'release'
        stage.mkdir()
        film = stage/'Orrery.mp4'
        copy_checked(run/'film.mp4', film, receipt['sha256'], max_bytes=16*1024**2)
        kit = stage/'Blender-Video-Lab.zip'
        archive(kit,film.read_bytes())
        sums = ''.join(digest(path)+'  '+path.name+'\n' for path in (kit,film))
        (stage/'SHA256SUMS').write_bytes(sums.encode('ascii'))
        stage.rename(dest)
    print(dest)


if __name__ == '__main__':
    main()

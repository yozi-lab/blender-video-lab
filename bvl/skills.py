"""Exact inventory of the two bundled, project-local skill adaptations."""
from .storage import child, digest

BUNDLES = {
    'nano-code2video': dict(
        repo='NVlabs/nanolize', revision='6d45b185aeb4d3417d129741882842042037fa01',
        directory='nano-code2video/skill', license='Apache-2.0',
        license_sha256='4f321b887d0350e672e06c8a8bc85cff17ee2d1f3c360617079041ceee324c81',
        guide='docs/nano-code2video.md',
        example='python3 -m bvl flight example --trace examples/flight/north.json',
        resources=('references/blender.md',)),
    'blender-pbr-materials': dict(
        repo='EL4CTEO/blender-skills', revision='d26a1324ab74b5e1b952b1f7d5e776231d3aae8e',
        directory='skills/blender-pbr-materials', license='MIT',
        license_sha256='d81d0037e3a29a01ccfefaae420d5ba73e905cabf3995700e9075c7205c06cc5',
        guide='docs/materials.md',
        example='python3 -m bvl material brass-test --preset brass',
        resources=('references/pbr-values.md', 'references/surface-detail.md',
                   'references/trims-tiling-painting.md', 'scripts/_bpyx.py',
                   'scripts/build_pbr_material.py', 'scripts/smart_material.py', 'scripts/decal.py')),
}
COMMON = ('SKILL.md', 'agents/openai.yaml', 'LICENSE')
FILES = frozenset(f'.agents/skills/{name}/{leaf}' for name, spec in BUNDLES.items()
                  for leaf in COMMON + spec['resources'])


def catalog(root):
    """Verify bundled resources without importing any skill code or contacting GitHub."""
    entries = []
    for name, spec in BUNDLES.items():
        prefix = f'.agents/skills/{name}/'
        for path in [spec['guide'], *(prefix + leaf for leaf in COMMON + spec['resources'])]:
            file = child(root, *path.split('/'))
            if not file.is_file() or not file.stat().st_size:
                raise ValueError('缺少 Skill 文件 ' + path)
        if digest(root/prefix/'LICENSE') != spec['license_sha256']:
            raise ValueError('Skill 许可文件与固定版本不匹配 ' + name)
        entries.append(dict(name=name, entry=prefix+'SKILL.md', guide=spec['guide'],
                            license=spec['license'], license_file=prefix+'LICENSE',
                            origin=f"https://github.com/{spec['repo']}/tree/{spec['revision']}/{spec['directory']}",
                            revision=spec['revision'], example=spec['example']))
    return dict(skills=entries, scope='project')

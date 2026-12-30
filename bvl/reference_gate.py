"""Pin pre-measured targets to a run and route actual trial files to independent review."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import critique
from .review import _fingerprint
from .storage import child, digest, identifier, lock, read_json, write_json


def attached(name):
    return bool(re.fullmatch(r'gate-(?:model|surface|light)-[0-9a-f]{32}',name))


def freeze(runs, config):
    """Pin all three reference sets before creating the project or study."""
    from .look import RUBRIC, _selection

    prefix = identifier(config['references'], 55)
    selection = _selection(config)
    snapshots = {}
    for stage in RUBRIC:
        path = child(runs, 'critiques', prefix+'-'+stage, 'reference.json')
        target = read_json(path)
        if target.get('stage') != stage or not target.get('shots'):
            raise ValueError(f'{stage} 缺少对应的参考分析')
        seen = set()
        for shot in target['shots'].values():
            key, n = shot['shot'], shot['frame']
            if n not in selection.get(key, []) or (key, n) in seen:
                raise ValueError(f'{stage} 参考帧 {key} F{n} 未入选或重复，请核对事件帧')
            seen.add((key,n))
            if digest(Path(shot['reference'])) != shot['reference_sha']:
                raise ValueError(f'{stage} 参考原图已变化')
        if {k for k,_ in seen} != set(selection):
            raise ValueError(f'{stage} 缺少镜头参考')
        snapshots[stage] = _fingerprint(target)
    return snapshots


def verify(runs, config, packet):
    if 'references' in config or 'reference_sets' in packet:
        if 'references' not in config or packet.get('reference_sets') != freeze(runs, config):
            raise ValueError('独立审图的参考、目标或范围已变化，请重新登记')


def review(runs, run, config, stage, template, start=False, excluded=()):
    """Each new trial has its own immutable review. Reopening it never signs a grade."""
    prefix = identifier(config['references'],55)
    target = read_json(child(runs,'critiques',prefix+'-'+stage,'reference.json'))
    name = 'gate-'+stage+'-'+template['evidence'][:32]
    root = child(runs,'critiques',name)
    plan = dict(title=target['title'], stage=stage, builder=target['builder'], shots={})
    for k, row in target['shots'].items():
        key, n = row['shot'], row['frame']
        item = {f:row[f] for f in ('name','goal','shot','frame','reference','anchors')}
        item['source'] = str(child(run,'shots',key,'scene.blend').resolve(strict=True))
        item['render'] = str(child(run,'look',stage,key,f'frame_{n:04d}.png').resolve(strict=True))
        plan['shots'][k] = item
    if start:
        root.mkdir(exist_ok=True)
    if not root.is_dir():
        return dict(name=name,state='prepare')
    with lock(root):
        if not child(root,'01').exists():
            if not start:
                return dict(name=name,state='prepare')
            with TemporaryDirectory(dir=root) as tmp:
                path = Path(tmp)/'trial.json'
                write_json(path, plan)
                result, spec = critique._status(root, plan=path, excluded=excluded)
        else:
            result, spec = critique._status(root, check=True)
        # Check exact targets, paths and digests. A separate critique or another
        # round with the same shot IDs cannot take the place of the gated trial.
        if (result['round'] != 1 or spec.get('previous_reviewers',[]) != list(excluded)
                or critique._targets(spec) != target or
                any(spec['shots'][k][field] != s[field] for k,s in plan['shots'].items()
                    for field in ('render','source'))):
            raise ValueError('独立审图必须使用本关原图、原工程和登记的完整目标')
        if result['state'] == 'matched':
            result['reviewer'] = read_json(Path(result['repairs']))['reviewer']
        if result['state'] == 'revise':
            tasks = read_json(Path(result['repairs']))['shots']
            fixes = {}
            for k,row in tasks.items():
                key = plan['shots'][k]['shot']
                for issue in row['tasks']:
                    fixes.setdefault(key,[]).append(f"F{row['frame']} {issue['region']} {issue['fix']}")
            result['fixes'] = {key:'\n'.join(notes) for key,notes in fixes.items()}

        return dict(result,name=name)

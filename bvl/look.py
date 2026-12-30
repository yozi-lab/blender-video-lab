"""Local, staged art direction. The visual agent grades images, never the renderer."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import approval, pipeline, project, render, tools
from .review import _fingerprint
from .selection import keyframes
from .storage import child, copy_checked, digest, read_json, write_json

RUBRIC = {
    'model': ('轮廓比例', '结构连接', '接触与厚度', '细节层次'),
    'surface': ('尺度与接缝', '材质区分', '粗糙度与高光', '微表面与变化'),
    'light': ('主光逻辑', '主体分离', '明暗细节', '跨帧一致性'),
}
SCRIPT = Path(__file__).with_name('look_render.py')


def _selection(p):
    return {s['id']: keyframes(s['frames'], s.get('look_frames', [])) for s in p['shots']}


def _trial_device():
    device = os.environ.get('BVL_LOOK_DEVICE', 'CPU').upper()
    if device not in render.DEVICES:
        raise ValueError('无效的 Cycles 试渲设备')
    return device


def _draw(run, packet, stage, dest, selection):
    device = _trial_device()
    write_json(dest/'device.json',dict(device=device))
    if tools.version() != packet['blender']:
        raise ValueError('试渲与建场的 Blender 版本不同')
    for job in packet['jobs']:
        key = job['id']
        folder = child(dest, key)
        folder.mkdir()
        with TemporaryDirectory(dir=dest) as tmp:
            source = Path(tmp)/'scene.blend'
            copy_checked(child(run,'shots',key,'scene.blend'), source, job['sha256'])
            cmd = [tools.blender(), '-b', '--factory-startup', '--disable-autoexec', str(source),
                   '--python-exit-code', '1', '-P', str(SCRIPT), '--', stage, str(folder.resolve()),
                   ','.join(map(str, selection[key]))]
            subprocess.run(cmd, cwd=tmp, stdout=subprocess.DEVNULL, check=True,
                           env=dict(os.environ, BVL_LOOK_DEVICE=device))
        for n in selection[key]:
            path = child(folder, f'frame_{n:04d}.png')
            if not render.valid_png(path, job['width'], job['height']):
                raise ValueError(f'{key} 美术试帧 F{n} 缺失、格式或尺寸不符')


def _manifest(run, stage, root, selection, previous):
    pictures = {key: {str(n): digest(child(root, key, f'frame_{n:04d}.png')) for n in frames}
                for key, frames in selection.items()}
    device = child(root,'device.json')
    extra = dict(device=read_json(device)['device']) if device.exists() else {}
    return dict(run=run.name, stage=stage, project=digest(run/'project.json'),
                batch=digest(run/'batch.json'), script=digest(child(root, 'renderer.txt')), previous=previous,
                pictures=pictures, **extra)


def _template(manifest):
    stage = manifest['stage']
    return dict(stage=stage, evidence=_fingerprint(manifest), shots={
        key: dict(scores=dict.fromkeys(RUBRIC[stage]), frames=dict.fromkeys(pictures, ''),
                  blockers=[], fix='')
        for key, pictures in manifest['pictures'].items()})


def _matches(actual, expected):
    if not isinstance(actual, dict) or actual.keys() != expected.keys():
        raise ValueError('评分必须覆盖本关所有镜头、检查项和指定帧，不能多写或漏写')


def _grade(card, template):
    _matches(card, template)
    if card['stage'] != template['stage'] or card['evidence'] != template['evidence']:
        raise ValueError('评分与当前阶段或试帧不符')
    _matches(card['shots'], template['shots'])
    totals, repairs = {}, {}
    for key, spec in template['shots'].items():
        item = card['shots'][key]
        _matches(item, spec)
        for field in ('scores', 'frames'):
            _matches(item[field], spec[field])
        notes = set()
        for note in item['frames'].values():
            project.text(note, '逐帧具体观察')
            normalized = ''.join(note.split())
            if len(normalized) < 8 or normalized in notes:
                raise ValueError('逐帧写明画面位置和观察结果，不能使用占位或重复评语')
            notes.add(normalized)
        for score in item['scores'].values():
            project.integer(score, '单项评分', 0, 5)
        if not isinstance(item['blockers'], list) or not isinstance(item['fix'], str):
            raise ValueError('blockers 必须是缺陷列表，fix 必须是修改说明')
        for defect in item['blockers']:
            project.text(defect, '硬伤位置及原因')
        values = item['scores'].values()
        totals[key] = sum(values) * 5
        if item['blockers'] or min(values) < 4 or totals[key] < 85:
            project.text(item['fix'], '未通过镜头的具体返修动作')
            repairs[key] = item['fix']
    return totals, repairs


def _review_binding(runs, run, name, stage, selection):
    from .critique import require_review

    frames = {key: {n: child(run, 'look', stage, key, f'frame_{n:04d}.png') for n in numbers}
              for key, numbers in selection.items()}
    sources = {key: child(run, 'shots', key, 'scene.blend') for key in selection}
    return dict(name=name, sha256=require_review(runs, name, stage, frames, sources))


def _status(run, p, action=None, *, study=None):
    packet = pipeline.batch(run, p) if study is None else study
    command = 'look' if study is None else 'look-study'
    runs = run.parent if study is None else run.parent.parent
    selection = _selection(p)
    root = child(run, 'look')
    result = dict(run=run.name, scores={})
    previous = None
    reviewers = []
    for stage in RUBRIC:
        folder = child(root, stage)
        result.update(stage=stage)
        start_review = bool(action and action.render)
        if not folder.exists() and start_review:
            root.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=root, prefix='.trial-') as tmp:
                dest = Path(tmp)
                copy_checked(SCRIPT, dest/'renderer.txt', digest(SCRIPT))
                _draw(run, packet, stage, dest, selection)
                if digest(SCRIPT) != digest(dest/'renderer.txt'):
                    raise ValueError('试渲脚本在出图期间发生变化')
                manifest = _manifest(run, stage, dest, selection, previous)
                write_json(dest/'proof.json', manifest)
                read_json(dest/'proof.json')
                dest.rename(folder)
            action = None
        if not folder.exists():
            if action and action.submit:
                raise ValueError('请先渲染当前关的美术试帧')
            return dict(result, state='render', next=f'python3 -m bvl {command} {run.name} --render')
        manifest = _manifest(run, stage, folder, selection, previous)
        if read_json(child(folder, 'proof.json')) != manifest:
            raise ValueError(f'{stage} 美术试帧、工程或上游评分已变化，须新建运行')
        template = _template(manifest)
        signed = child(folder, 'decision')
        decision = child(signed, 'score.json')
        required = None
        if 'references' in p:
            from .reference_gate import review
            independent = review(runs, run, p, stage, template,
                                 start_review and not signed.exists(), reviewers)
            result['independent'] = independent
            if independent['state'] != 'matched':
                if signed.exists() or (action and action.submit):
                    raise ValueError(f"{stage} 独立审图未通过，不能提交评分或沿用旧回执")
                if independent['state'] == 'revise':
                    return dict(result, state='revise', repairs=independent['fixes'],
                                next=(f'python3 -m bvl look {run.name} --repair' if study is None
                                      else '按独立评语修改源工程，另存并重新登记'))
                return dict(result, state='review', folder=str(folder), card=template,
                            next=(independent.get('next') or f'python3 -m bvl {command} {run.name} --render'))
            reviewers.append(independent['reviewer'])
            required = dict(name=independent['name'], sha256=independent['based_on'])
        if not signed.exists():
            if not action or not action.submit:
                return dict(result, state='review', folder=str(folder), card=template,
                            next='逐张打开原图，填写 card 另存后用 --submit 提交')
            card = read_json(action.submit)
            name = getattr(action, 'critique', None)
            if required:
                if name is not None and name != required['name']:
                    raise ValueError('独立审图名称与本关不符')
                name, binding = required['name'], required
            elif name is not None:
                binding = _review_binding(runs, run, name, stage, selection)
            totals, repairs = _grade(card, template)
            if name is not None:
                # Only the verifier may attach this field. Both the receipt and
                # the next stage's proof cover the entire saved card.
                card['critique'] = binding
            with TemporaryDirectory(dir=folder, prefix='.grade-') as tmp:
                work = Path(tmp)
                write_json(work/'score.json', card)
                read_json(work/'score.json')
                write_json(work/'receipt.json', dict(sha256=digest(work/'score.json')))
                work.rename(signed)
            action = None
        else:
            if read_json(child(signed, 'receipt.json')) != dict(sha256=digest(decision)):
                raise ValueError('评分与提交回执不符，请核对原文件')
            card = read_json(decision)
            if required:
                if card.pop('critique', None) != required:
                    raise ValueError(f'{stage} 缺少本关独立审图回执或依据已变化')
            elif 'critique' in card:
                binding = card.pop('critique')
                if (not isinstance(binding, dict) or not isinstance(binding.get('name'), str)
                        or binding != _review_binding(runs, run, binding['name'], stage, selection)):
                    raise ValueError(f'{stage} 独立审图依据已变化，请核对原记录')
            totals, repairs = _grade(card, template)
        result['scores'][stage] = totals
        if repairs:
            if action and (action.render or action.submit):
                raise ValueError('已退回，须修改源工程并用新版本重新试渲，不能原地改分')
            return dict(result, state='revise', repairs=repairs,
                        next=(f'python3 -m bvl look {run.name} --repair' if study is None else
                              'Agent 按评语修改源工程，另存打包版并用新名称重新登记'))
        if required:
            result.setdefault('reviews', {})[stage] = required
            result.pop('independent')
        previous = digest(decision)
    if action and (action.render or action.submit):
        raise ValueError('美术检查已完成')
    return dict(result, state='passed', next='检查动态预览与原有审批要求')


def _repair(run, p, result):
    """Never mutate an existing source or adopt an earlier grade in a new run."""
    if result['state'] != 'revise':
        raise ValueError('只有退回的镜头可创建返修版本')
    stage = result['stage']
    dest = child(run, 'look', 'revision')
    if dest.exists():
        raise FileExistsError(f'修订项目已存在，请在 {dest} 继续')
    candidate = dict(p, version=p['version']+1, require_look=True, shots=[])
    applied = []
    for original in p['shots']:
        shot = dict(original)
        key = shot['id']
        if key in result['repairs'] and shot['scene'] == 'orrery':
            levels = [None, *RUBRIC]
            if levels.index(shot.get('atelier')) < levels.index(stage):
                shot['atelier'] = stage
                applied.append(key)
        candidate['shots'].append(shot)
    project.plan(candidate)
    with TemporaryDirectory(dir=dest.parent, prefix='.revise-') as tmp:
        work = Path(tmp)
        if 'audio' in p:
            audio = child(run, p['audio'])
            copy_checked(audio, work/p['audio'], digest(audio))
        write_json(work/'project.json', candidate)
        write_json(work/'repairs.json', dict(result, applied=applied))
        work.rename(dest)
    return dict(result, project=str(dest/'project.json'), applied=applied,
                manual=[key for key in result['repairs'] if key not in applied],
                next='Agent 核对已应用的改造，逐镜修改其余源文件，再 build 新版从白模复查')


def command(run, p, args):
    if not p.get('require_look'):
        raise ValueError('请在新版本 project.json 启用 require_look 后重新 build')
    result = _status(run, p, args)
    return _repair(run, p, result) if args.repair else result


def require(run, p):
    try:
        result = _status(run, p)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise approval.Pending(f'美术证据不完整或不匹配。{exc}') from exc
    if result['state'] != 'passed':
        raise approval.Pending(f"美术检查未通过 {result['stage']}，{result['next']}")

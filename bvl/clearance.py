"""Audit evaluated motion in a clean Blender subprocess; keep failed measurements."""
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import tools
from .storage import child, digest, identifier, lock, read_json, write_json

WORKER = Path(__file__).with_name('clearance_blender.py')


def register(commands):
    cmd = commands.add_parser('clearance', help='逐帧测接触和运动净空，超出范围时保留记录并阻断')
    cmd.add_argument('name')
    cmd.add_argument('--blend', type=Path, required=True, help='待测或待复核的打包工程')
    cmd.add_argument('--plan', type=Path, help='检查清单，测量时必填')
    cmd.add_argument('--check', action='store_true', help='只复核现有记录，不运行 Blender')


def _number(x):
    return type(x) in (int, float) and -math.inf < x < math.inf and abs(x) < 1e308


def _interval(value):
    if (not isinstance(value, list) or len(value) != 2 or
            any(type(n) is not int for n in value) or not 1 <= value[0] <= value[1] <= 9999):
        raise ValueError('帧区间须为从 1 开始计数的闭区间')
    return value


def _names(names):
    if (not isinstance(names, list) or not 1 <= len(names) <= 1024 or
            any(not isinstance(x, str) or not x.strip() for x in names) or len(set(names)) != len(names)):
        raise ValueError('需提供 1 至 1024 个不重复的对象名')
    return set(names)


def validate(plan):
    if set(plan) != {'frames', 'checks'} or not isinstance(plan['checks'], list) or not 1 <= len(plan['checks']) <= 64:
        raise ValueError('清单需要 frames 和 1 至 64 项 checks')
    first, last = _interval(plan['frames'])
    ids = set()
    for rule in plan['checks']:
        if not isinstance(rule, dict) or rule.get('kind') not in ('contact', 'clearance'):
            raise ValueError('检查须为 contact 或 clearance')
        key = identifier(rule.get('id'))
        if key in ids:
            raise ValueError('检查名重复')
        ids.add(key)
        contact = rule['kind'] == 'contact'
        field = 'tolerance_m' if contact else 'minimum_m'
        required = {'id', 'kind', 'moving', 'against', field}
        optional = {'frames'} if contact else {'frames', 'surface'}
        if not required <= set(rule) <= required | optional or type(rule.get('surface', False)) is not bool:
            raise ValueError(f'{key} 检查字段错误')
        if not _number(rule[field]) or rule[field] <= 0:
            raise ValueError(f'{key} 阈值须为正数，单位米')
        if _names(rule['moving']) & _names(rule['against']):
            raise ValueError(f'{key} 不允许自检碰撞')
        start, end = _interval(rule.get('frames', plan['frames']))
        if start < first or end > last:
            raise ValueError(f'{key} 超出工程帧区间')


def schedule(plan):
    for frame in range(plan['frames'][0], plan['frames'][1]+1):
        for rule in plan['checks']:
            start, end = rule.get('frames', plan['frames'])
            if start <= frame <= end:
                yield frame, rule


def _margin(rule, sample):
    if not isinstance(sample, list) or len(sample) != 3 or type(sample[2]) is not bool:
        raise ValueError('测量记录格式错误')
    gap, other, intersects = sample
    contact = rule['kind'] == 'contact'
    if contact and sample == [None, None, False]:
        return -math.inf  # no vertical support
    if (other not in rule['against'] or not _number(gap) or
            (intersects and (contact or gap != 0)) or (not contact and gap < 0)):
        raise ValueError('测量对象或结果错误')
    return rule['tolerance_m'] - abs(gap) if contact else gap - rule['minimum_m']


def summarize(plan, stream):
    summaries, margins = {}, {}
    for frame, rule in schedule(plan):
        key = rule['id']
        row = json.loads(stream.readline())
        if (not isinstance(row, list) or len(row) != 3 or type(row[0]) is not int or
                row[:2] != [frame, key] or not isinstance(row[2], list) or len(row[2]) != len(rule['moving'])):
            raise ValueError('帧序列、检查项或对象数量不匹配')
        info = summaries.setdefault(key, dict(samples=0, failed_frames=0, failed_samples=0, intersections=0))
        bad = False
        for actor, sample in zip(rule['moving'], row[2]):
            margin = _margin(rule, sample)
            info['samples'] += 1
            info['intersections'] += int(sample[2])
            if margin < 0:
                bad = True
                info['failed_samples'] += 1
            if margin < margins.get(key, math.inf):
                margins[key] = margin
                info['worst'] = dict(frame=frame, object=actor, target=sample[1], gap_m=sample[0],
                                     intersects=sample[2])
        if bad:
            info['failed_frames'] += 1
            info.setdefault('first_failure', frame)
    if stream.readline():
        raise ValueError('出现额外帧记录')
    return dict(passed=all(not r['failed_samples'] for r in summaries.values()),
                frames=plan['frames'], checks=summaries)


def _report(folder, source_sha, plan_path):
    plan = read_json(child(folder, 'plan.json'))
    validate(plan)
    if plan_path is not None:
        required = read_json(plan_path)
        validate(required)
        if plan != required:
            raise ValueError('净空检查清单与本次要求不符')
    samples = child(folder, 'samples.jsonl')
    with samples.open(encoding='utf-8') as stream:
        result = summarize(plan, stream)
    return dict(result, blend_sha256=source_sha, plan_sha256=digest(folder/'plan.json'),
                samples_sha256=digest(samples), worker_sha256=digest(WORKER))


def require(runs, name, blend_path, plan_path=None):
    folder = child(runs, 'clearance', identifier(name, 64))
    report = child(folder, 'report.json')
    result = read_json(report)
    if result != _report(folder, digest(blend_path), plan_path):
        raise ValueError('工程、检查程序或净空测量记录已变化')
    if not result['passed']:
        failed = ', '.join(f"{k} F{v['first_failure']}" for k, v in result['checks'].items()
                           if v['failed_frames'])
        raise ValueError(f'运动净空未通过 {failed}，查看 {report}')
    return dict(result, report=str(report), sha256=digest(report))


def command(runs, args):
    name = identifier(args.name, 64)
    source = args.blend.absolute()
    if args.check:
        return require(runs, name, source, args.plan)
    if not args.plan or source.suffix.lower() != '.blend':
        raise ValueError('测量需要 --plan 清单和 --blend 打包工程')
    plan = read_json(args.plan)
    validate(plan)
    root = child(runs, 'clearance').absolute()
    root.mkdir(parents=True, exist_ok=True)
    dest = child(root, name)
    if dest.exists():
        raise FileExistsError(dest)
    with TemporaryDirectory(dir=root, prefix='.audit-') as tmp:
        folder = Path(tmp)
        write_json(folder/'plan.json', plan)
        before = digest(source)
        runner = digest(WORKER)
        proc = subprocess.run([tools.blender(), '-b', '--factory-startup', '--disable-autoexec',
                               str(source), '--python-exit-code', '1', '-P', str(WORKER),
                               '--', str(folder)], cwd=folder, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode:
            raise RuntimeError('Blender 测量失败 ' + proc.stdout[-1200:])
        report = _report(folder, before, args.plan)
        if runner != report['worker_sha256'] or digest(source) != before:
            raise ValueError('测量中工程或脚本变化')
        write_json(folder/'report.json', report)
        with lock(root):
            if dest.exists():
                raise FileExistsError(dest)
            folder.rename(dest)
    return require(runs, name, source, args.plan)

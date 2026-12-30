"""Local-first Blender controller. Non-interactive commands emit JSON on stdout."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import tools, approval, assets, render
from . import exchange, pipeline, project, remote
from .storage import child, digest, identifier, lock, read_json, write_json
from .storyboard import storyboard

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/'examples/debut/project.json'
EXAMPLE = ROOT/'examples/clockwork/project.json'
STUDIO = ROOT/'examples/studio/project.json'


def parser():
    cli = argparse.ArgumentParser(prog='python3 -m bvl', description='Blender Video Lab')
    commands = cli.add_subparsers(dest='action', required=True)
    from . import setup, material
    setup.register(commands)
    commands.add_parser('skills', help='核验随包 Skill、参考资料和许可，列出本地入口')
    material.register(commands)
    demo = commands.add_parser('demo', help='生成两秒日心仪短片，仅使用本机')
    demo.add_argument('--device', choices=render.DEVICES, type=str.upper)
    assets.register_parser(commands)
    from . import post
    post.register(commands)
    from . import assist
    assist.register(commands)
    from . import acceptance
    acceptance.register(commands)
    from . import critique, parts, meshgen, live, assembly, clearance, flight
    for extension in (critique, parts, meshgen, live, assembly, clearance, flight):
        extension.register(commands)
    for name, help_text in [('look', '逐阶段试渲、评分或返修美术样张'),
                            ('look-study', '检查独立制作的本机打包工程')]:
        look = commands.add_parser(name, help=help_text)
        look.add_argument('run')
        look.add_argument('--critique', help='提交本关评分时绑定已通过的独立审图名称')
        action = look.add_mutually_exclusive_group()
        action.add_argument('--render', action='store_true', help='只试渲当前关，默认 CPU，可用 BVL_LOOK_DEVICE=METAL')
        action.add_argument('--submit', type=Path, help='提交 Agent 对当前试帧的评分 JSON')
        if name == 'look':
            action.add_argument('--repair', action='store_true', help='为退回镜头创建独立修订项目')
        else:
            action.add_argument('--blend', type=Path, help='登记可信工程，隔离重开并核验依赖')
            action.add_argument('--check', type=Path, help='仅当指定工程与三关通过的版本一致时成功')
            look.add_argument('--references', help='登记三关预分析前缀，要求逐关独立审图')
            look.add_argument('--clearance', help='登记已通过的动态检查名称，重新核对同一份工程')
            look.add_argument('--event', type=int, action='append', default=[], help='登记时追加风险帧')
    init = commands.add_parser('init', help='从示例创建可编辑项目，默认开启美术检查')
    init.add_argument('id')
    init.add_argument('--template', choices=('clockwork','studio'), default='clockwork',
                      help='默认双机械镜头，studio 为两张启用审批的静态资产配置')
    init.add_argument('--require-approval', action='store_true', help='正式出帧前需通过两步审批')
    commands.add_parser('doctor', help='核对本机依赖')
    commands.add_parser('list', help='查找运行记录').add_argument('--project')
    commands.add_parser('inspection', help='校验并读取各镜头的建场审查报告').add_argument('run')
    commands.add_parser('bundle', help='生成 Windows 独立执行器')
    show = commands.add_parser('review', help='只读取已有工程和画面，另存离线审片页')
    show.add_argument('runs', nargs='+')
    destination = show.add_mutually_exclusive_group(required=True)
    destination.add_argument('--name', help='runs/reviews 下的新名称')
    destination.add_argument('--inspect', action='store_true', help='只输出证据摘要')
    show.add_argument('--plan', type=Path, help='按运行编号指定关键事件')
    show.add_argument('--notes', type=Path, help='绑定证据摘要的独立意见')
    commands.add_parser('review-check', help='复查审片页和来源是否仍一致').add_argument('name')
    preview = commands.add_parser('preview', help='从现有序列生成离线动态预览；--draft 将启动试渲')
    preview.add_argument('runs', nargs='+')
    preview.add_argument('--name', required=True)
    inputs = preview.add_mutually_exclusive_group()
    inputs.add_argument('--review', help='沿用已有审片页的事件，限存档回看')
    inputs.add_argument('--plan', type=Path, help='同 review 的事件计划')
    preview.add_argument('--draft', action='store_true', help='显式试渲一个新运行，不使用正式帧')
    preview.add_argument('--scale', type=int, default=50, help='宽高百分比，默认 50')
    preview.add_argument('--samples', type=int, help='仅用于试渲，默认 2')
    commands.add_parser('preview-check', help='复查预览、原始证据及审批演练').add_argument('name')
    decide = commands.add_parser('approval', help='查询或显式修改当前运行的创作审批')
    decide.add_argument('run')
    decide.add_argument('--stage', choices=['visual','motion'])
    decide.add_argument('--decision', choices=['approve','reject'])
    decide.add_argument('--token', help='上次查看的审批版本')
    decide.add_argument('--note', default='')
    actions = {
        'rebuild': '只恢复未完成的建场，不渲染或合成',
        'plan': '检查资源并预览时间线',
        'build': '新建运行，生成各镜头工程',
        'run': '新建运行，本地渲染并合成',
        'resume': '续建或完成同一次本地运行',
        'render': '渲染指定镜头或试帧',
        'board': '刷新分镜表',
        'status': '查看运行状态',
        'submit': '校验并发布到 SMB',
        'dispatch': '提交并通过 SSH 运行已配置的 Windows 执行器，取回成片',
        'collect': '回收 Windows 结果并合成',
        'finish': '检查帧并合成',
        'verify': '复验成片',
    }
    for action, help_text in actions.items():
        cmd = commands.add_parser(action, help=help_text)
        if action in ('plan', 'build', 'run'):
            cmd.add_argument('project', type=Path)
        else:
            cmd.add_argument('run')
        if action in ('run', 'render', 'resume'):
            cmd.add_argument('--device', choices=render.DEVICES, type=str.upper)
        if action == 'render':
            cmd.add_argument('--shot')
            cmd.add_argument('--proof', action='store_true', help='试渲，默认仅各镜中帧')
        if action in ('render', 'board'):
            cmd.add_argument('--keyframes', action='store_true', help='扩展到首、中、尾和指定事件帧')
            cmd.add_argument('--event', action='append', default=[], metavar='SHOT:FRAME')
        if action in ('submit', 'dispatch', 'collect', 'status'):
            cmd.add_argument('--share', type=Path, required=action != 'status')
    return cli


def worker_status(run, share):
    try:
        return exchange.remote_status(run, share)
    except FileNotFoundError:
        return {'state': 'no_receipt'}


def operate(args, run, p):
    action = args.action
    events = getattr(args, 'selection', None)
    if action == 'resume' and not (run/'batch.json').exists():
        approval.require(run, p)
    if action in ('build', 'run', 'resume', 'rebuild'):
        pipeline.build(run, p)
    if action in ('run', 'resume', 'render'):
        record = child(run, 'mode.json')
        mode = read_json(record) if record.exists() and not getattr(args, 'proof', False) else {}
        device = render.resolve_device(args.device, mode)
        pipeline.local(run, p, device, getattr(args, 'shot', None),
                       getattr(args, 'proof', False), keyframes_by_shot=events)
    if action in ('submit', 'dispatch', 'collect'):
        if action != 'collect':
            approved = approval.require(run, p)
        packet = pipeline.batch(run, p)
        share = tools.mounted_share(args.share)
        if action == 'dispatch':
            config = read_json(child(ROOT, '.local', 'windows.json'))
            cmd = remote.command(config, run.name, digest(run/'batch.json'))
        pipeline.check_mode(run, 'remote')
        if action == 'collect':
            if not (run/'mode.json').exists():
                raise ValueError('此运行尚未提交')
            worker = worker_status(run, share)
            if worker['state'] == 'failed':
                raise RuntimeError('Windows 执行失败，请检查工作目录后重试')
            if worker['state'] != 'done':
                return dict(run=run.name, worker=worker)
        else:
            pin = exchange.submit(run, share, packet, publish_guard=approval.hold(run, approved))
            pipeline.bind(run, 'remote')
            if action == 'submit':
                return dict(run=run.name, sha256=pin, state='submitted')
            approval.require(run, p)
            subprocess.run(cmd, check=True, stdout=sys.stderr)
        exchange.collect(run, share, packet)
    if action in ('run', 'resume', 'collect', 'dispatch', 'finish'):
        try:
            pipeline.finish(run, p)
        except approval.Pending as exc:
            if action not in ('collect', 'dispatch'):
                raise
            pipeline.status(run, 'pending_approval', collected=True)
            return dict(run=run.name, state='pending_approval', collected=True, reason=str(exc))
    result = dict(run=run.name, board=str(storyboard(run, p, keyframes_by_shot=events)))
    if action in ('build', 'rebuild'):
        result['inspections'] = [str(run/'shots'/s['id']/'audit.json') for s in p['shots']
                                 if (run/'shots'/s['id']/'audit.json').is_file()]
    if (run/'film.mp4').is_file():
        result.update(film=str(run/'film.mp4'), quality=read_json(run/'quality.json'))
    return result


def history(runs, key=None):
    """Read small metadata only. A single interrupted run must not hide its siblings."""
    items = []
    if key:
        identifier(key)
    for folder in runs.glob('*-v*-*'):
        if folder.is_symlink() or not folder.is_dir() or not (folder/'snapshot.json').is_file():
            continue
        try:
            p = read_json(folder/'project.json')
            if key and p['id'] != key:
                continue
            info = read_json(folder/'status.json') if (folder/'status.json').exists() else {}
            items.append(dict(run=folder.name, id=p['id'], title=p['title'], version=p['version'],
                              state=info.get('state','created'), updated=info.get('updated','')))
        except (ValueError, OSError, KeyError):
            if not key:
                items.append(dict(run=folder.name, state='unreadable', updated=''))
    return sorted(items, key=lambda item: str(item['updated']), reverse=True)


def main(argv=None, *, configure=False):
    args = parser().parse_args(argv)
    action = args.action
    if action == 'skills':
        from . import skills
        return skills.catalog(ROOT)
    if action == 'material':
        from . import material
        return material.command(ROOT, args)
    if (configure and action not in ('hardware', 'studio', 'list', 'init', 'plan', 'bundle')
            and not (action == 'flight' and args.trace)):
        tools.configure_path()
    if action in ('setup', 'hardware', 'studio', 'start'):
        from . import setup
        return setup.command(ROOT, args)
    if action == 'demo':
        tools.diagnostics()
        args.action = action = 'run'
        args.project = DEMO
    runs = child(ROOT, 'runs')
    if action in ('critique', 'parts', 'meshgen', 'live', 'assembly', 'clearance', 'flight'):
        from . import critique, parts, meshgen, live, assembly, clearance, flight
        extensions = dict(critique=critique, parts=parts, meshgen=meshgen, live=live,
                          assembly=assembly, clearance=clearance, flight=flight)
        return extensions[action].command(runs, args)
    if action in ('look','look-study') and args.critique is not None and not args.submit:
        raise ValueError('--critique 必须与 --submit 同时使用')
    if action in ('acceptance', 'acceptance-check'):
        from . import acceptance
        if action == 'acceptance-check':
            return acceptance.check(runs, args.name, args.remeasure)
        return acceptance.publish(runs, read_json(args.plan), args.name)
    if action == 'assist':
        from . import assist
        return assist.command(runs, args)
    if action in ('motion','post','post-check','post-decision','post-export'):
        from . import post
        return post.command(runs, args)
    if action == 'assets':
        return assets.command(ROOT, args)
    if action == 'look-study':
        from . import look_study
        return look_study.command(runs, args)
    if action == 'inspection':
        from . import review
        run = child(runs, identifier(args.run, 80))
        _, packet, _ = review._archive(run)
        reports = {}
        for job in packet['jobs']:
            folder = child(run, 'shots', job['id'])
            built = read_json(child(folder, 'build.json'))
            reports[job['id']] = (read_json(child(folder, 'audit.json'))
                                  if 'audit_sha256' in built else {'passed': None, 'legacy': True})
        return dict(run=run.name, shots=reports)
    if action in ('preview', 'preview-check'):
        from . import preview
        if action == 'preview-check':
            return preview.check(runs, args.name)
        return preview.publish(runs, args)
    if action == 'approval':
        run = child(runs, identifier(args.run, 80))
        if not (args.stage or args.decision or args.token or args.note):
            from . import review
            if child(run, 'batch.json').exists():
                archived, _, _ = review._archive(run)
                if not archived.get('require_approval'):
                    return approval.command(run, archived, args)
        return approval.command(run, project.load(run), args)
    if action in ('review', 'review-check'):
        from . import review
        if action == 'review-check':
            return review.check(runs, args.name)
        return review.publish(runs, args.runs, args.name,
                              read_json(args.plan) if args.plan else {},
                              read_json(args.notes) if args.notes else {})
    if action in ('render', 'board') and (args.keyframes or args.event):
        if not args.keyframes or (action == 'render' and not args.proof):
            raise ValueError('指定事件需 --keyframes，渲染关键帧还需 --proof')
        args.selection = {}
        for item in args.event:
            key, sep, n = item.partition(':')
            if not sep or not n.isascii() or not n.isdigit():
                raise ValueError('事件格式应为 镜头ID:帧号')
            args.selection.setdefault(identifier(key), []).append(int(n))
    if action == 'doctor':
        return tools.diagnostics()
    if action == 'list':
        return history(runs, args.project)
    if action == 'init':
        key = identifier(args.id)
        folder = child(ROOT, 'projects', key)
        folder.mkdir(parents=True)
        path = folder/'project.json'
        template = STUDIO if args.template == 'studio' else EXAMPLE
        data = dict(project.source(template), id=key, title=key, require_look=True)
        if args.require_approval:
            data['require_approval'] = True
        write_json(path, data)
        return {'project': str(path)}
    if action == 'plan':
        p = project.source(args.project)
        return project.preflight(p, ROOT)
    if action == 'bundle':
        path = remote.bundle(child(runs, 'tools'))
        return dict(worker=str(path), sha256=digest(path))
    if action in ('build', 'run'):
        if action == 'run':
            config = project.source(args.project)
            if config.get('require_look') or config.get('require_approval'):
                raise approval.Pending('项目要求美术检查或审批，请先 build，再分步验收')
        run = project.create(args.project, runs)
        print('RUN', run.name, file=sys.stderr, flush=True)
    else:
        run = child(runs, identifier(args.run, 80))
    p = project.load(run)
    if action == 'look':
        from . import look
        if not (args.submit or args.render or args.repair):
            return look.command(run, p, args)
        with lock(run):
            return look.command(run, p, args)
    if getattr(args, 'selection', None) is not None:
        from .selection import proof_frames
        proof_frames(p['shots'], args.selection, getattr(args, 'shot', None))
    if action == 'status':
        result = dict(run=run.name, local=read_json(run/'status.json'))
        if args.share:
            share = tools.mounted_share(args.share)
            result['worker'] = worker_status(run, share)
        return result
    if action == 'verify':
        return pipeline.verify(run, p)
    with lock(run):
        try:
            return operate(args, run, p)
        except approval.Pending:
            raise
        except (Exception, KeyboardInterrupt) as error:
            if not (run/'film.mp4').exists():
                pipeline.status(run, 'failed', action=action, reason=type(error).__name__)
            raise


def entry():
    try:
        if sys.platform == 'win32':
            for stream in (sys.stdout, sys.stderr):
                if hasattr(stream, 'reconfigure'):
                    stream.reconfigure(encoding='utf-8', errors='replace')
        result = main(configure=True)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit('操作未完成 ' + str(error))

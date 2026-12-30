"""Single-machine onboarding. Only a fresh allow-listed plan can be executed."""
import os
import platform
import shutil
import subprocess
import sys

from . import hardware, portable, studio, tools

HELP = {'blender': 'https://www.blender.org/download/',
        'ffmpeg': 'https://ffmpeg.org/download.html'}


def register(commands):
    commands.add_parser('start', help='交互式首次启动 · setup wizard')
    wizard = commands.add_parser('setup', help='预览本机安装方案，默认不改系统')
    wizard.add_argument('--portable', action='store_true', help='缺项仅选本仓库的已固定版本，不请求管理员权限')
    wizard.add_argument('--apply', action='store_true', help='确认安装缺项和指定插件，保存硬件快照')
    wizard.add_argument('--addon', action='append', choices=studio.ADDONS, default=[],
                        help='可重复，指定独立 Studio 配置的完整插件列表')
    profile = commands.add_parser('hardware', help='查看当前电脑和 Cycles 设备')
    choice = profile.add_mutually_exclusive_group()
    choice.add_argument('--save', action='store_true', help='保存到 .local/hardware.json')
    choice.add_argument('--clear', action='store_true', help='删除本地硬件快照')
    viewer = commands.add_parser('studio', help='启动独立插件会话，不加载日常偏好')
    action = viewer.add_mutually_exclusive_group()
    action.add_argument('--check', action='store_true', help='只在后台验证插件')
    action.add_argument('--reset', action='store_true', help='停用本仓库的插件配置')
    action.add_argument('--run', help='在新副本打开本地运行的指定镜头')
    viewer.add_argument('--shot')


def install_plan(system, missing, available):
    commands, manual = [], []
    needs = []
    if 'blender' in missing:
        needs.append('blender')
    if {'ffmpeg','ffprobe'}.intersection(missing):
        needs.append('ffmpeg')
    for item in needs:
        if system == 'Darwin' and available('brew'):
            commands.append(['brew','install','--cask','blender@lts'] if item == 'blender'
                            else ['brew','install','ffmpeg'])
        elif system == 'Windows' and available('winget'):
            package = 'BlenderFoundation.Blender' if item == 'blender' else 'Gyan.FFmpeg'
            commands.append(['winget','install','--exact','--id',package,'--source','winget'])
        elif system == 'Linux' and item == 'blender' and available('snap'):
            commands.append(['sudo','snap','install','blender','--classic'])
        elif system == 'Linux' and item == 'ffmpeg' and available('apt-get'):
            commands.append(['sudo','apt-get','install','ffmpeg'])
        elif system == 'Linux' and item == 'ffmpeg' and available('pacman'):
            commands.append(['sudo','pacman','-S','ffmpeg'])
        else:
            manual.append(HELP[item])
    return commands, manual


def plan(addons, local_only=False):
    versions, missing, issues = tools.inventory()
    system = platform.system()
    # Portable Blender lives next to the project. Never replace a system program
    # or silently ignore a user-selected executable.
    if (local_only and tools.OLD_BLENDER in issues and not os.environ.get('BLENDER_BIN')
            and portable.package(system, platform.machine(), 'blender')):
        issues.remove(tools.OLD_BLENDER)
        missing.append('blender')
    remaining = set(missing)
    downloads = []
    for item in ('blender','ffmpeg'):
        needs = {item} if item == 'blender' else {'ffmpeg','ffprobe'}
        manager = 'winget' if system == 'Windows' else ('snap' if item == 'blender' else 'apt-get')
        if not needs.intersection(remaining) or (not local_only and shutil.which(manager)):
            continue
        spec = portable.package(system, platform.machine(), item)
        if spec:
            downloads.append(spec)
            remaining -= needs
    commands, manual = install_plan(system, remaining, (lambda _: False) if local_only else shutil.which)
    if system == 'Linux' and commands and not shutil.which('sudo'):
        issues.append('需要管理员协助安装系统软件，或自行配置 BLENDER_BIN 和 BVL_FFMPEG_DIR')
    if system == 'Darwin' and 'blender' in missing and platform.machine() == 'x86_64':
        issues.append('请先核对 Intel Mac 可用的 Blender 版本，当前示例要求 5.2+')
    return {'mode': 'local', 'system': system, 'tools': versions, 'missing': missing,
            'ready': not (missing or issues), 'commands': commands, 'downloads': downloads,
            'manual': manual, 'issues': issues, 'addons': list(dict.fromkeys(addons)),
            'profile_on_apply': '.local/hardware.json'}


def _reason(info):
    return ' / '.join(info['issues'] + info['manual'] + info['missing'])


def apply(root, addons, local_only=False, *, approved=None):
    info = plan(addons, local_only)
    if approved is not None and approved != info:
        raise RuntimeError('检查结果变化，请重新查看安装方案')
    if info['manual'] or info['issues']:
        raise RuntimeError(_reason(info))
    for package in info['downloads']:
        portable.install(root, package)
    for cmd in info['commands']:
        print('+', *cmd, file=sys.stderr, flush=True)
        subprocess.run(cmd, check=True, stdout=sys.stderr)
    if info['commands'] or info['downloads']:
        tools.configure_path()
        info = plan(addons, local_only)
    if not info['ready']:
        raise RuntimeError('未通过复查。重新打开终端后再执行 setup · ' + _reason(info))
    if info['addons']:
        info['studio'] = studio.install(root, info['addons'])
    info['hardware'] = hardware.command(root, save=True)
    return info


def _yes(prompt):
    try:
        return input(prompt + ' [y/N] ').strip().lower() in ('y', 'yes', '是')
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def start(root):
    from . import cli
    print('\n  BLENDER VIDEO LAB   /   LOCAL STUDIO\n')
    info = plan([])
    local_only = False
    if info['system'] in ('Linux', 'Windows') and not info['ready']:
        candidate = plan([], True)
        if candidate['downloads'] and not candidate['issues'] and not candidate['manual']:
            local_only = True
            info = candidate
            print('  便携安装 · Local tools in .local/tools only')
    print('  ', info['system'], ' · ', '  /  '.join(f'{k} {v}' for k, v in info['tools'].items()
                                                 if k not in ('ffmpeg','ffprobe','libx264')))
    for name in ('ffmpeg','ffprobe'):
        print('  ', info['tools'].get(name, name + ' missing'))
    if info['issues'] or info['manual']:
        raise RuntimeError(_reason(info) + '  ·  docs/setup.md')
    for package in info['downloads']:
        print('  +', package['url'], '  SHA-256', package['sha256'])
    for cmd in info['commands']:
        print('  +', *cmd)
    print('\n硬件信息只写入本项目 .local/hardware.json，不上传。')
    print('Hardware stays in this checkout. No remote worker or cloud account needed.')
    addons = []
    if _yes('启用独立镜头面板？ / Configure Shot Desk in a separate Blender session?'):
        addons.append('shot-desk')
    info['addons'] = addons
    if not _yes('按以上清单安装并保存硬件信息？ / Apply this plan and save locally?'):
        print('Cancelled · 未更改配置')
        return
    report = apply(root, addons, local_only, approved=info)
    profile = report['hardware']
    print('  CPU', profile['cpu'], ' | RAM', profile['memory_gib'], 'GiB | Cycles',
          ', '.join(d['backend'] for d in profile['cycles']) or 'CPU')
    if _yes('在本机用 CPU 渲染 2 秒示例？ / Render a 2-second local demo?'):
        result = cli.main(['demo'])
        print('  Film  ', result['film'])
        print('  Board ', result['board'])
        print('  Verify  python -m bvl verify', result['run'])
        if _yes('打开短片？ / Open film in the default player?'):
            import webbrowser
            from pathlib import Path
            webbrowser.open(Path(result['film']).as_uri())


def command(root, args):
    if args.action == 'start':
        return start(root)
    if args.action == 'hardware':
        return hardware.command(root, save=args.save, clear=args.clear)
    if args.action == 'studio':
        if args.shot and not args.run:
            raise ValueError('--shot 需要配合 --run')
        return studio.command(root, args)
    return apply(root, args.addon, args.portable) if args.apply else plan(args.addon, args.portable)

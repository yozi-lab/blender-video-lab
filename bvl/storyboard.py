"""Self-contained, script-free shot sheet for both planning and frame review."""
import base64
from html import escape
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .render import DEVICES, valid_png
from .selection import proof_frames
from .storage import child


_STYLE = """
:root{color-scheme:dark;--amber:#efc786;--edge:#383934;--muted:#a7aaa5}
*{box-sizing:border-box}
body{margin:0 auto;max-width:1600px;padding:4vw 5vw 8vw;background:#151715;color:#f7f4ec;
font:16px/1.65 system-ui,'PingFang SC',sans-serif;overflow-wrap:anywhere}
header,footer,.row,figcaption{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px 22px}
header,footer,figcaption{justify-content:space-between}
header,footer,time,small,figcaption,.num{font:13px/1.6 ui-monospace,monospace;color:var(--muted)}
header{border-top:3px solid var(--amber);padding:18px 0 6px;letter-spacing:.08em}
b,.num{color:var(--amber);font-weight:600}
h1,h2,p,figure{margin:0}
h1{font-size:clamp(34px,5vw,70px);line-height:1.18;letter-spacing:-.035em;margin:28px 0 20px}
h2{font-size:21px;font-weight:600;margin-right:auto}
p{max-width:74ch;white-space:pre-line;margin:12px 0 0;color:#dddcd4}
main{margin-top:36px}
article{border-top:1px solid var(--edge);padding:28px 0 36px;break-inside:avoid}
.num{font-size:19px;font-weight:500}
.frames{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:14px;margin-top:22px}
.missing{aspect-ratio:16/9;display:grid;place-items:center;background:#20221f;color:var(--amber)}
img{display:block;width:100%;height:auto;max-height:70vh;object-fit:contain;background:#0e0f0d}
figcaption{padding-top:8px}
blockquote{margin:18px 0 0;border-left:2px solid var(--amber);padding-left:14px;color:#f1e4d0}
footer{padding-top:16px;border-top:1px solid var(--edge)}
@media(max-width:740px){.frames{grid-template-columns:1fr}.row{gap:5px 14px}time{width:100%}}
@media print{body{print-color-adjust:exact;-webkit-print-color-adjust:exact;padding:2%}}
"""


def _timecode(frame, fps):
    seconds, rest = divmod(frame, fps)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02}:{minutes:02}:{seconds:02}:{rest:02}'


def _proof(run, shot, number, settings):
    for device in DEVICES:
        png = child(run, 'proofs', device, shot['id'], 'frames', f'frame_{number:04d}.png')
        if valid_png(png, settings['width'], settings['height']):
            return f'试帧 · {device}', png
    return None


def _pictures(out, run, shot, settings, numbers=None):
    n = shot['frames']
    folder = child(run, 'shots', shot['id'], 'frames')
    middle = (n + 1) // 2
    labels = {n: '尾帧', middle: '中帧', 1: '首帧'}
    selected = {}
    for number in (sorted(labels) if numbers is None else numbers):
        label = labels.get(number, '事件帧')
        png = child(folder, f'frame_{number:04d}.png')
        if valid_png(png, settings['width'], settings['height']):
            selected[number] = (label if numbers is None else f'{label} · 正式帧', png)
        elif numbers is not None:
            proof = _proof(run, shot, number, settings)
            selected[number] = (f'{label} · {proof[0]}', proof[1]) if proof else (label, None)
    if not selected:
        proof = _proof(run, shot, middle, settings)
        if proof:
            selected[middle] = proof
    if not selected:
        out.write('<p><small>尚无可用的关键帧</small></p>')
        return
    out.write(f'<div class="frames" style="--n:{min(3, len(selected))}">')
    for number, (label, png) in selected.items():
        if png is None:
            out.write(f'<figure><div class="missing">缺帧</div><figcaption>{label}'
                      f'<span>F{number:04d}</span></figcaption></figure>')
            continue
        out.write(f'<figure><img loading="lazy" alt="{label}" src="data:image/png;base64,')
        with png.open('rb') as src:
            # A multiple of three ensures that only the final chunk has padding.
            for block in iter(lambda: src.read(3 * 65536), b''):
                out.write(base64.b64encode(block).decode('ascii'))
        out.write(f'"><figcaption>{label}<span>F{number:04d}</span></figcaption></figure>')
    out.write('</div>')


def storyboard(run: Path, project: dict, keyframes_by_shot=None) -> Path:
    """Render to a sibling temporary file, then atomically refresh the derived page."""
    target = child(run, 'storyboard.html')
    shots, settings = project['shots'], project['render']
    selected = proof_frames(shots, keyframes_by_shot) if keyframes_by_shot is not None else {}
    fps = settings['fps']
    title = escape(project['title'])
    total = sum(s['frames'] for s in shots)
    with TemporaryDirectory(dir=run, prefix='sheet-') as tmp:
        page = Path(tmp) / target.name
        with page.open('x', encoding='utf-8') as out:
            out.write(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 分镜表</title><style>{_STYLE}</style><body>
<header><b>BLENDER VIDEO LAB　/　分镜表</b>
<span>{escape(project['id'])}　v{project['version']:03d}</span></header>
<h1>{title}</h1><div class="row"><b>{len(shots)} 个镜头　·　{total/fps:.2f} 秒</b>
<small>{settings['width']} × {settings['height']}　/　{fps} fps　/　{total} 帧</small></div>""")
            if project.get('script'):
                out.write(f"<p>{escape(project['script'])}</p>")
            out.write('<main>')
            start = 0
            for index, shot in enumerate(shots, 1):
                end = start + shot['frames']
                out.write(f"""<article><div class="row"><span class="num">/{index:02}</span>
<h2>{escape(shot['id'])}</h2><small>{escape(shot['scene'])}　·　{shot['frames']} 帧</small>
<time>{_timecode(start, fps)} → {_timecode(end, fps)}</time></div>""")
                if shot.get('description'):
                    out.write(f"<p>{escape(shot['description'])}</p>")
                _pictures(out, run, shot, settings, selected.get(shot['id']))
                if shot.get('subtitle'):
                    out.write(f"<blockquote>{escape(shot['subtitle'])}</blockquote>")
                out.write('</article>')
                start = end
            out.write('</main><footer>时间码为时、分、秒、帧，出点不含在本镜。'
                      '<span>画面标号从每镜第 1 帧开始</span></footer></body></html>')
        os.replace(page, target)
    return target

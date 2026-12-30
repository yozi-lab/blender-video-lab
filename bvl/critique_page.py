"""Offline comparison of reference frames and two real renders."""
import base64
import hashlib
import os
from html import escape
from pathlib import Path
from urllib.parse import quote, urlsplit


_IMAGES = (('reference', '选定参考图'), ('before', '修改前实渲'), ('after', '候选实渲'))
_STATES = {'ok': '容差内', 'drift': '超出容差', 'uncertain': '无法确认'}


def _url(folder, value):
    path = Path(value)
    raw = str(value)
    if raw.startswith(('//', '\\')) or (not path.is_absolute() and urlsplit(raw).scheme):
        raise ValueError('请使用本地图片路径')
    if path.is_absolute():
        path = Path(os.path.relpath(path, folder))
    return quote(path.as_posix())


def _percent(value):
    return '—' if value is None else f'{value:.1%}'


def _reading(metric):
    delta = metric['delta']
    sign = '' if delta is None else f' ({delta*100:+.1f})'
    state = metric['status']
    return (f'<td>{_percent(metric["actual"])}{sign} '
            f'<span class="{state}">{_STATES[state]}</span></td>')


def _metrics(row):
    after = {m['id']: m for m in row['after_metrics']}
    cells = []
    for m in row['before_metrics']:
        label = '距左' if m['axis'] == 'x' else '距上'
        cells.append(f'<tr><th>{escape(m["id"])} · {label}</th>'
                     f'<td>{_percent(m["reference"])}</td><td>±{_percent(m["tolerance"])}</td>'
                     f'{_reading(m)}{_reading(after[m["id"]])}</tr>')
    return ('''<div class="scroll"><table><thead><tr><th>特征位置</th><th>参考</th><th>容差</th>
<th>修改前</th><th>候选</th></tr></thead><tbody>''' + ''.join(cells) + '</tbody></table></div>')


def _article(folder, row, index):
    title = f'{escape(str(row["id"]))}　{escape(row["name"])} · F{int(row["frame"]):03d}'
    images = ''.join(
        f'<a href="{_url(folder, row[key])}" target="_blank" rel="noopener">'
        f'<img src="{_url(folder, row[key])}" alt="{title} {label}">{label} ↗</a>'
        for key, label in _IMAGES)
    notes = []
    for key, label in [('issues', '初审发现'), ('fixes', '返修记录'), ('review', '复核意见')]:
        lines = ''.join('<li>' + escape(text) + '</li>' for text in row[key])
        notes.append(f'<div><h3>{label}</h3><ul>{lines or "<li>暂无记录</li>"}</ul></div>')
    return f'''<article id="shot-{index}">
<div class="bar"><h2>{title}</h2><button class="compare">滑动对照</button></div>
<div class="strip">{images}</div>{_metrics(row)}<div class="notes">{''.join(notes)}</div></article>'''


def build_page(folder: Path, title: str, rows: list) -> str:
    """Return a standalone page for folder/index.html. Files remain local to the review."""
    digest = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    links = ' '.join(f'<a href="#shot-{i}">{escape(row["name"])}</a>' for i, row in enumerate(rows))
    cards = ''.join(_article(folder, row, i) for i, row in enumerate(rows))
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>{escape(title)}</title><style>{_STYLE}</style></head>
<body><main><header class="bar"><strong>BLENDER VIDEO LAB　/　同帧复核</strong><nav>{links}</nav></header>
<h1>{escape(title)}</h1><p>点图放大。横向位置从左量，纵向从上量。括号内为相对参考图的偏差，单位为百分点。正值表示向右或向下。</p>
{cards}<footer>位置测量仅供构图复核。材质、灯光和连续运动仍需分别检查。</footer></main>
<dialog aria-labelledby="label"><div class="bar"><b id="label"></b><form method="dialog"><button>关闭 ×</button></form></div>
<div class="stage"><img alt=""><img alt="修改前实渲" hidden><i hidden></i>
<input type="range" aria-label="修改前画面的可见比例" hidden></div>
<div class="bar"><div id="modes"><button>参考图</button><button>修改前</button><button>候选</button><button>滑动对照</button></div>
<a id="full" target="_blank" rel="noopener">打开原图 ↗</a></div></dialog>
<script>{_SCRIPT}</script></body></html>'''


_SCRIPT = """
const popup = document.querySelector('dialog'), stage = popup.querySelector('.stage');
const [base, left] = stage.querySelectorAll('img'), line = stage.querySelector('i');
const range = stage.querySelector('input'), modes = popup.querySelectorAll('#modes button');
const full = popup.querySelector('#full'), label = popup.querySelector('#label');
function slide() {
  left.style.clipPath = 'inset(0 ' + (100 - range.value) + '% 0 0)';
  line.style.left = range.value + '%';
}
range.oninput = slide;
document.querySelectorAll('article').forEach(card => {
  const links = card.querySelectorAll('.strip a');
  function show(index) {
    const split = index === 3, image = links[split ? 2 : index];
    label.textContent = card.querySelector('h2').textContent + (split ? '　左为修改前，右为候选' : '');
    base.src = full.href = image.href;
    base.alt = image.querySelector('img').alt;
    full.hidden = split;
    left.hidden = line.hidden = range.hidden = !split;
    if (split) { left.src = links[1].href; range.value = 50; slide(); }
    modes.forEach((button, i) => {
      button.setAttribute('aria-pressed', i === index);
      button.onclick = () => show(i);
    });
    if (!popup.open) popup.showModal();
  }
  links.forEach((link, i) => link.onclick = event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault(); show(i);
  });
  card.querySelector('.compare').onclick = () => show(3);
});
"""

_STYLE = """
:root{color-scheme:dark;--ink:#eff3f5;--sub:#afbdc4;--rule:#30434d;--accent:#97e1d4}
*{box-sizing:border-box}body{margin:0;background:#10171d;color:var(--ink);font:15px/1.6 system-ui,sans-serif}
main{width:min(1540px,94%);margin:auto}header,article,footer{padding:22px 0;border-bottom:1px solid var(--rule)}
strong,.ok,a{color:var(--accent)}strong{letter-spacing:.12em;font-size:13px}
a{text-decoration:none}a:hover{text-decoration:underline}nav a{margin-right:1em}
.bar{display:flex;gap:10px;justify-content:space-between;align-items:center;flex-wrap:wrap}
button{border:1px solid var(--rule);background:transparent;border-radius:6px;padding:6px 12px;cursor:pointer;font:inherit}
button:hover,button[aria-pressed=true]{background:#203c3d;border-color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
h1{font-size:clamp(25px,3vw,44px);margin:24px 0 4px}h2,h3,p,ul{margin:0}p,footer{color:var(--sub)}
.strip,.notes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:16px 0}
.strip a{cursor:zoom-in;color:var(--sub)}.strip img{display:block;width:100%;border-radius:6px;margin-bottom:6px}
.scroll{overflow:auto}table{width:100%;text-align:left;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}
th,td{padding:9px 14px;border-block:1px solid var(--rule);font-weight:500}
thead{background:#1a2831;color:var(--sub)}td span{margin-left:.35em;font-size:13px}
.drift{color:#ffb886}.uncertain{color:var(--sub)}h3{font-size:15px;margin-bottom:6px}
.notes{margin-top:22px;overflow-wrap:anywhere}ul{padding-left:1.25em;color:#c6d1d6}
dialog{width:96vw;max-width:1800px;background:#10171d;color:inherit;border:1px solid var(--rule);border-radius:10px}
dialog::backdrop{background:#04090ee8}.stage{position:relative;margin:12px auto;width:fit-content;max-width:100%}
.stage img{max-width:100%;max-height:70vh;vertical-align:middle}.stage img+img,.stage input{position:absolute;inset:0;width:100%;height:100%}
.stage i{position:absolute;top:0;bottom:0;border-left:2px solid white;box-shadow:0 0 5px black}
.stage i:after{content:"↔";position:absolute;left:-16px;top:48%;background:white;color:black;padding:4px 8px;border-radius:20px}
.stage input{opacity:0;cursor:ew-resize;margin:0}.stage:focus-within{outline:2px solid var(--accent)}
@media(max-width:780px){.strip,.notes{grid-template-columns:1fr}#modes button{padding:6px;font-size:13px}dialog{padding:10px}}
"""

"""Offline catalog built only from verified local asset records."""
import base64
import hashlib
from html import escape
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .storage import child

_KIND = {'model': '模型', 'pbr': 'PBR 材质', 'hdri': '环境光'}
_DETAIL = {'close': '近景', 'medium': '中景', 'wide': '远景'}
_ROLE = {'model': '模型', 'hdri': '环境光', 'base_color': '底色',
         'normal': '法线', 'metallic': '金属度', 'roughness': '粗糙度'}


def _size(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB'):
        if n < 1024 or unit == 'GiB':
            return f'{n:.0f} B' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024


def _source(text):
    if not re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', text) and not text.startswith('//'):
        return escape(text)
    try:
        url = urlsplit(text)
        if (url.scheme == 'https' and url.hostname and url.username is None
                and url.port in (None, 443) and re.fullmatch(r'[a-zA-Z0-9.-]+', url.hostname)
                and not re.search(r'[\s\\]', text)):
            return (f'<a href="{escape(text)}" target="_blank" rel="noopener noreferrer">'
                    f'{escape(url.hostname)} ↗</a>')
    except ValueError:
        pass
    return '见本地登记记录'


def _card(folder, ref, record):
    name, kind, files = escape(record['name']), record['kind'], record['files']
    image = child(folder, ref+'.png')
    src = None
    if image.is_file():
        with image.open('rb') as stream:
            if stream.read(8) == b'\x89PNG\r\n\x1a\n':
                src = image.name
    if not src and 'base_color' in files:
        src = '../'+ref+'/'+files['base_color']['file']
    picture = (f'<a class="zoom" href="{escape(src)}" target="_blank" rel="noopener" '
               f'aria-label="查看大图 {name}"><img loading="lazy" alt="{name}" src="{escape(src)}"></a>'
               if src else '')
    size = _size(sum(f['bytes'] for f in files.values()))
    formats = ' · '.join(sorted({f['file'].rsplit('.', 1)[1].upper() for f in files.values()}))
    layers = ' / '.join(_ROLE[k] for k in files)
    unit = ' · '+record['unit'] if kind == 'model' else ''
    detail = _DETAIL[record['detail']]
    collection = escape(record['collection'] or '')
    source = _source(record['source'])
    return f'''<article data-kind="{kind}">
<div class="preview"><strong>{formats}</strong>{picture}<span>{_KIND[kind]}</span></div>
<div class="meta"><div class="row"><h2>{name}</h2><small>{size}</small></div>
<div class="row"><code>{ref}</code><button class="copy" aria-label="复制 {ref}">复制 ID</button></div>
<dl><dt>规格</dt><dd>{detail}{unit} · {collection or layers}</dd>
<dt>来源</dt><dd>{source}</dd>
<dt>许可</dt><dd>{escape(record['license'])}</dd>
<dt>用途</dt><dd>{escape(record['usage'])}</dd></dl></div></article>'''


_STYLE = """
:root{color-scheme:dark;--mint:#a6e1cd;--line:#333a3e;--muted:#adb6b9}
*{box-sizing:border-box}body{max-width:1520px;margin:auto;padding:0 4vw 40px;
font:15px/1.55 system-ui,'PingFang SC',sans-serif;background:#111416;color:#f4f4ee;overflow-wrap:anywhere}
header,.row,nav,.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header,.row,.bar{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding:18px 0;font-size:13px;color:var(--mint)}
header b{letter-spacing:.12em}h1{font-size:clamp(28px,3vw,40px);margin:24px 0 14px}
h2{font-size:18px;margin:0}input,button{border:1px solid var(--line);font:inherit;border-radius:7px;
background:#23282c;color:inherit;padding:7px 13px}
button{cursor:pointer;font-size:14px}button[aria-pressed=true]{background:var(--mint);color:#111416}
button:hover{border-color:var(--mint)}:focus-visible{outline:2px solid #ffca85;outline-offset:3px}
input{width:min(365px,100%);background:#1b1f22}
a,code,.copy{color:var(--mint)}.copy{padding:4px 9px;font-size:12px}
code,small{font:13px/1.6 ui-monospace,monospace}
dt,small,footer,output{color:var(--muted)}output{display:block;margin:15px 0 11px;font-size:13px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(290px,100%),1fr));gap:18px}
article{overflow:hidden;border:1px solid var(--line);background:#1b1f22;border-radius:12px}
.preview{aspect-ratio:16/9;position:relative;display:grid;place-items:center;background:radial-gradient(#293336,#090b0d)}
.zoom{position:absolute;inset:0;cursor:zoom-in}.zoom img{inset:0}
.preview strong{font:600 29px ui-monospace,monospace;letter-spacing:.12em;color:#9bb9b7}
.preview img{position:absolute;width:100%;height:100%;object-fit:contain;background:#0e1012}
.preview span{position:absolute;pointer-events:none;top:12px;left:12px;padding:3px 9px;border:1px solid #ffffff30;
background:#0c1013db;color:#ecefea;border-radius:5px;font-size:12px}
.meta{padding:16px 18px}.row+.row{margin-top:7px}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 18px;border-top:1px solid var(--line);
padding-top:12px;margin:14px 0 0;font-size:13px}dd{margin:0}
footer{margin-top:26px;padding-top:15px;border-top:1px solid var(--line);font-size:13px}
[hidden]{display:none!important}#empty{padding:40px 0;text-align:center}
@media(max-width:650px){input{width:100%}nav{gap:6px}nav button{padding:7px 10px}}
"""

_JS = """
'use strict';
const q=document.querySelector('#query'), cards=[...document.querySelectorAll('article')];
let filter='all';
function update(){
  const query=q.value.trim().toLowerCase();let shown=0;
  for(const card of cards){
    card.hidden=(filter!=='all' && filter!==card.dataset.kind) ||
      !card.textContent.toLowerCase().includes(query);
    if(!card.hidden)shown++;
  }
  for(const b of document.querySelectorAll('[data-filter]'))
    b.setAttribute('aria-pressed',b.dataset.filter===filter);
  document.querySelector('#count').textContent='显示 '+shown+' / '+cards.length+' 个资产版本';
  document.querySelector('#empty').hidden=shown>0;
}
q.oninput=update;
for(const b of document.querySelectorAll('[data-filter]'))
  b.onclick=()=>{filter=b.dataset.filter;update()};
document.querySelector('#reset').onclick=()=>{filter='all';q.value='';update();q.focus()};
for(const img of document.images)img.onerror=()=>img.hidden=true;
for(const b of document.querySelectorAll('.copy'))b.onclick=async()=>{
  const code=b.parentElement.querySelector('code');
  try{await navigator.clipboard.writeText(code.textContent);b.textContent='已复制'}
  catch{
    const range=document.createRange();range.selectNodeContents(code);
    const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
    b.textContent='已选中，请手动复制';
  }
  setTimeout(()=>b.textContent='复制 ID',1800);
};
update();
"""


def publish(library, records):
    folder = child(library, 'catalog')
    folder.mkdir(parents=True, exist_ok=True)
    target = child(folder, 'index.html')
    cards = ''.join(_card(folder, ref, record) for ref, record in records.items())
    filters = ''.join(f'<button data-filter="{key}">{title}</button>'
                      for key, title in {'all': '全部', **_KIND}.items())
    sha = base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode()
    empty = '无匹配资产' if records else '尚未登记资产，请先使用 assets add'
    size = _size(sum(i['bytes'] for r in records.values() for i in r['files'].values()))
    html = f'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'sha256-{sha}'; base-uri 'none'">
<title>资产库 · Blender Video Lab</title><style>{_STYLE}</style><body>
<header><b>BLENDER VIDEO LAB</b><span>本地资产 · {size}</span></header>
<h1>资产库</h1><div class="bar"><nav aria-label="资产类型">{filters}</nav>
<input id="query" type="search" placeholder="搜索名称、编号、许可或用途" aria-label="搜索资产"></div>
<output id="count" aria-live="polite"></output><main>{cards}</main>
<div id="empty" hidden>{empty} <button id="reset">清空筛选</button></div>
<footer>生成时已核验本地文件。登记变动后运行 <code>python3 -m bvl assets catalog</code> 重新生成。
缩略图仅供浏览，使用前请核对素材授权。</footer>
<script>{_JS}</script></body></html>'''
    with TemporaryDirectory(dir=folder, prefix='.page-') as tmp:
        staged = Path(tmp)/'index.html'
        staged.write_bytes(html.encode())
        os.replace(staged, child(folder, 'index.html'))
    return {'page': str(target), 'count': len(records)}

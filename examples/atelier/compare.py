"""Build a portable, local contact sheet from four immutable atelier versions."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

FRAMES = (1, 14, 28)


def build(first, second, third, last):
    root = last / 'look'

    def relative(path):
        if not path.is_file():
            raise FileNotFoundError(path)
        return quote(Path(os.path.relpath(path, root)).as_posix())

    def images(folder):
        return {str(n): relative(folder / f'frame_{n:04}.png') for n in FRAMES}

    def take(run, key):
        folder = run / 'look' / key
        path = folder / 'decision' / 'score.json'
        card = json.loads(path.read_text('utf-8'))
        shot = card['shots']['orbit']
        values = shot['scores'].values()
        if (card.get('stage', key) != key or len(values) != 4 or
                any(type(s) is not int or not 0 <= s <= 5 for s in values) or
                any(not shot['frames'].get(str(n)) for n in FRAMES)):
            raise ValueError(f'评分或帧评语不完整 {path}')
        return dict(shot, index=relative(path), total=5*sum(values),
                    pictures=images(folder / 'orbit'), run=run.name)

    stages = {}
    for key, label, baseline in (('model', '白模', first), ('surface', '材质', second),
                                 ('light', '光照', third)):
        after = take(last, key)
        before = take(baseline, key) if baseline != last else None
        stages[key] = dict(label=label, before=before, after=after)
    stages['all'] = dict(label='整体', before=dict(run=first.name,
        pictures=images(first / 'proofs' / 'CPU' / 'orbit' / 'frames')), after=stages['light']['after'])
    payload = json.dumps(stages, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    page = root / 'index.html'
    with page.open('x', encoding='utf-8') as out:
        out.write(HTML.replace('__DATA__', payload))
    print(page)


HTML = r'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>日心仪 · 同机位试帧对照</title>
<style>
:root{color-scheme:dark;--ink:#edece7;--sand:#e6c58e;--mute:#a8b0b9;--rule:#303740;--bg:#11161c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
main{width:min(94%,1510px);margin:0 auto;padding:clamp(20px,3vw,42px) 0 42px}
header,nav,.links,.cap,.row,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{justify-content:flex-start;margin-bottom:24px}
.title{display:flex;flex-direction:column;gap:6px}
h1{font:500 clamp(25px,3.1vw,38px)/1.2 "Songti SC",serif;letter-spacing:.05em;margin:0}
small,.mono,.score{font:500 12px/1.2 ui-monospace,Menlo,monospace;color:var(--mute);font-variant-numeric:tabular-nums}
small{color:var(--sand);letter-spacing:.18em}
svg{width:61px;height:61px;color:var(--sand)}
.choice{display:inline-flex;gap:3px}
button,a{font:inherit;color:var(--mute);cursor:pointer;background:none;text-decoration:none}
button{border:1px solid transparent;border-radius:5px;padding:6px 15px;font-size:14px;white-space:nowrap}
button:hover,a:hover{color:var(--ink)}
button:focus-visible,a:focus-visible,input:focus-visible{outline:2px solid var(--sand);outline-offset:3px}
button[aria-pressed=true]{color:var(--sand);background:#312d27;border-color:#65523e}
#tabs button[aria-pressed=true]{color:#221c13;background:var(--sand);border-color:var(--sand)}
#frames button{font:13px ui-monospace,Menlo,monospace;min-height:36px}
nav{border-top:1px solid var(--rule);padding:16px 0}
#compare{position:relative;display:grid;grid-template-columns:1fr 1fr;gap:5px;overflow:hidden;border-radius:8px;background:#0b0e12;--pos:50%}
figure{min-width:0;position:relative;margin:0}
img{width:100%;height:auto;display:block;aspect-ratio:16/9;object-fit:contain}
figcaption{position:absolute;left:12px;top:12px;background:#0d1119c9;padding:4px 12px;color:var(--ink);font-size:13px;border-radius:4px}
#right figcaption{left:auto;right:12px;color:var(--sand)}
#seam,#range{display:none}
#compare.split{display:block;width:min(100%,1190px);margin:auto}
.split #left{position:absolute;inset:0;z-index:1;clip-path:inset(0 calc(100% - var(--pos)) 0 0)}
.split #range{display:block;position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;z-index:3;cursor:ew-resize;touch-action:pan-y}
.split #seam{display:grid;position:absolute;top:0;bottom:0;left:var(--pos);place-items:center;z-index:2;width:2px;transform:translateX(-1px);background:var(--sand);pointer-events:none}
#seam:after{content:"‹  ›";background:var(--sand);color:#231f18;font:bold 20px/38px sans-serif;width:38px;text-align:center;border-radius:50%;transform:translateX(-18px);box-shadow:0 1px 9px #0006}
#compare:focus-within{outline:2px solid var(--sand);outline-offset:3px}
.links{padding:9px 0 18px;font-size:13px}
.links a{color:var(--sand)}
.links a:hover{text-decoration:underline}
#report{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:24px}
article{border-top:1px solid #4b5058;padding:18px 0 10px}
h2{font:500 20px/1.4 "Songti SC",serif;margin:0}
.score{color:var(--sand);font-size:21px}
p{margin:10px 0;line-height:1.8}
p span{color:var(--mute);margin-right:12px;font-size:13px}
.fix{color:#c5d4df}
.ratings{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:15px 0}
.ratings div{color:var(--mute);padding:9px 12px;background:#1a2129;border-radius:5px;font-size:13px}
.ratings strong{display:block;font:500 18px/1.65 Menlo,monospace;color:var(--ink)}
.sources{display:flex;gap:20px;font-size:12px}
footer{color:var(--mute);border-top:1px solid var(--rule);font-size:12px;padding-top:14px;margin-top:13px}
@media(max-width:790px){
main{width:92%}header{margin-bottom:18px}svg{width:45px;height:45px}
nav{gap:8px;padding:12px 0}#tabs{width:100%}#tabs button{flex:1}button{padding:5px 10px}
#compare:not(.split){grid-template-columns:1fr}
.ratings{grid-template-columns:1fr 1fr}.links .mono{display:none}
figcaption{top:7px;left:7px;font-size:12px;padding:2px 8px}#right figcaption{right:7px}
}
</style>
<main>
<header>
<svg aria-hidden="true" viewBox="-32 -32 64 64" fill="none" stroke="currentColor">
<circle r="24" stroke-opacity=".5"/><circle r="15"/><ellipse rx="31" ry="9" transform="rotate(-30)"/>
<circle r="5" fill="currentColor"/><circle cx="21" cy="-12" r="3" fill="currentColor"/>
<path d="M0 -29V-19 M0 19V29 M-29 0H-19 M19 0H29"/></svg>
<div class="title"><small>ORRERY &nbsp;/&nbsp; LOOK DEVELOPMENT</small>
<h1>日心仪 · 同机位试帧对照</h1></div></header>
<nav aria-label="画面对照">
<div id="tabs" class="choice" aria-label="查看阶段"></div>
<div id="frames" class="choice" aria-label="帧号"></div>
<div id="modes" class="choice" aria-label="比较方式"></div>
</nav>
<section id="compare" aria-label="试帧图">
<figure id="left"><img id="before" alt="调整前"><figcaption>调整前</figcaption></figure>
<figure id="right"><img id="after" alt="调整后"><figcaption>调整后</figcaption></figure>
<div id="seam" aria-hidden="true"></div>
<input id="range" type="range" min="0" max="100" value="50" aria-label="左右拖动分隔线">
</section>
<div class="links"><a id="original" target="_blank" rel="noopener">查看调整前原图 ↗</a>
<span class="mono" id="counter"></span><a id="revised" target="_blank" rel="noopener">查看调整后原图 ↗</a></div>
<section id="report" aria-live="polite"></section>
<footer><span>Agent 视觉自评 · 每关四项，各 0–5 分，合计乘 5。总分至少 85、每项至少 4 且无硬伤才放行。</span>
<span>分数对应整组试帧，评语随帧号切换。</span></footer>
</main>
<script>
const data=__DATA__, $=id=>document.getElementById(id);
let stage='all', frame='14', mode='side';
const available=['all','model','surface','light'].filter(k=>data[k].before);
function add(parent,tag,text,cls=''){
  const e=document.createElement(tag);e.className=cls;e.textContent=text;parent.append(e);return e;
}
function choices(id,entries,assign){
  for(const [key,text] of entries){
    const b=add($(id),'button',text);b.value=key;b.onclick=()=>{assign(key);refresh()};
  }
}
choices('tabs',available.map(k=>[k,data[k].label]),k=>stage=k);
choices('frames',['1','14','28'].map(k=>[k,'F'+k]),k=>frame=k);
choices('modes',[['side','并排'],['split','拖动分割']],k=>mode=k);
$('range').oninput=e=>$('compare').style.setProperty('--pos',e.target.value+'%');
function note(card,label,text,cls=''){
  if(!text)return;
  const p=add(card,'p','',cls);add(p,'span',label);p.append(document.createTextNode(text));
}
function assessment(k){
  const {label,before:a,after:b}=data[k];
  const card=add($('report'),'article',''),cap=add(card,'div','','cap');
  add(cap,'h2',label);add(cap,'div',(a?a.total+' → ':'')+b.total+' / 100','score');
  if(stage!=='all'){
    const values=add(card,'div','','ratings');
    for(const [name,score] of Object.entries(b.scores)){
      const item=add(values,'div',name);add(item,'strong',(a?a.scores[name]+' → ':'')+score+' / 5');
    }
  }
  if(a){
    note(card,'调整前',a.frames[frame]);note(card,'返修',a.fix,'fix');
  }
  note(card,a?'调整后':'试帧',b.frames[frame]);
  note(card,'待修',b.fix,'fix');
  const sources=add(card,'div','','sources');
  for(const [item,name] of [[a,'原评分 ↗'],[b,'本次评分 ↗']]){
    if(!item)continue;
    const link=add(sources,'a',name);link.href=item.index;link.target='_blank';link.rel='noopener';link.title=item.run;
  }
}
function refresh(){
  for(const [id,value] of [['tabs',stage],['frames',frame],['modes',mode]]){
    for(const b of $(id).children)b.setAttribute('aria-pressed',String(b.value===value));
  }
  const {before:a,after:b,label}=data[stage];
  $('before').src=$('original').href=a.pictures[frame];$('after').src=$('revised').href=b.pictures[frame];
  $('before').alt=label+'调整前 F'+frame;$('after').alt=label+'调整后 F'+frame;
  $('original').title=a.run;$('revised').title=b.run;
  $('compare').classList.toggle('split',mode==='split');
  $('counter').textContent='ORBIT  /  F'+frame.padStart(2,'0')+'  /  28';
  $('report').replaceChildren();
  if(stage==='all')['model','surface','light'].forEach(assessment);else assessment(stage);
}
refresh();
</script></html>'''


if __name__ == '__main__':
    if len(sys.argv) != 5:
        raise SystemExit('python3 examples/atelier/compare.py V1 V2 V3 V4')
    build(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:]))

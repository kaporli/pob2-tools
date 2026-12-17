"""Chayula result report renderer (protocol chayula-compare-v1). Stdlib only.

render(data) -> str returns one self-contained HTML document. It has no external
fetches (a CSP meta tag blocks them) and does not need PoB. Data is embedded as
escaped JSON and drawn with textContent only, never innerHTML. Strings that look
like private file paths are replaced with "[path removed]". Only https links
become anchors. The frontier computes exact tolerance breakpoints. It is never
shown unless status is "complete".

Input JSON shape (all decimals are strings or numbers, parsed exactly):

{
 "title": str, "protocol": "chayula-compare-v1",
 "status": "complete" | "partial" | "failed",   # anything else shows no winner
 "fixture": true | str,                         # marks synthetic data
 "settings": {"tolerance": "0.1", "digits": 2, "cap": "5"},
 "units": {"clear_med": " s", "spend": " ex"},  # optional overrides
 "original": build id,                          # else role "original", else first
 "scenarios": [{"id": str, "label": str}],
 "builds": [{
   "id": str, "label": str, "role": "original" | "candidate",
   "legal": bool, "supported": bool,
   "eligible": bool,                  # from the frontier module, drives the pick
   "frontier": bool, "reasons": [str],
   "metrics": {route_success, survival, stat_dps, mob_dps, clear_med,
               clear_p90, setup, spend},
   "scenarios": {sid: {"metrics": {...}, "timeline": [
        {"t": str|num, "label": str, "kind": str, "detail": str}], "note": str}},
   "timeline": [...],                 # fallback when no scenario timeline
   "tree": {"nodes": [{"id", "x", "y", "name", "stats": [str],
              "state": "allocated" | "add" | "refund" | "suggest" | "none",
              "socket": true | {"jewel": str|null}}],
            "edges": [[id, id]]},
   "refunds": [{"order": int, "node": id, "name": str, "note": str}],
   "additions": [...same...], "suggestions": [...same...],
   "skills": [{"name", "tier", "disabled": bool, "link": url,
               "supports": [{"name", "tier", "disabled": bool}]}],
   "gear": [{"slot", "name", "mods": [str], "status", "link": url}],
   "shopping": [{"order", "item", "cost", "currency", "status", "link": url}],
   "spirit": {"used": n, "total": n},
   "attributes": {name: n | {"have": n, "need": n}},
   "rotation": [str | {"text": str}],
   "survival_losses": [str | {"label", "value", "note"}],
   "disabled_skills": [...], "estimates": [...], "unsupported_effects": [...],
   "warnings": [str | {"level", "text"}]
 }],
 "rank_reversals": [{"rule": str, "pick": build id | null}],
 "expected": {"winner": id | null, "tolerance": "0.1",
              "builds": {id: {metric: value}}},   # fixture values, kept apart
 "warnings": [...], "limitations": [...], "skips": [...]
}
"""
from __future__ import annotations

from fractions import Fraction
from .frontier import Agg, balanced, dec

import html
import json
import re
from typing import Any

__all__ = ["render"]

_PATH = re.compile(
    r"(?<![A-Za-z])[A-Za-z]:[\\/][^\s\"'<>]*|/(?:Users|home)/[^\s\"'<>]+"
    r"|\\\\[^\s\\\"']+\\[^\s\"'<>]+")


def _clean(x: Any) -> Any:
    if isinstance(x, str):
        if re.fullmatch(r"https?://[^\s\\]+", x, re.I):
            return x
        local = re.search(r"(?:^|[\s(\"'=])(?:~?/|\.\.?[\\/])|/(?:root|mnt|var|private|tmp)/", x)
        return "[path removed]" if local or _PATH.search(x) else x
    if isinstance(x, dict):
        return {_clean(str(k)): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def _check(d: dict) -> None:
    if d.get("protocol") != "chayula-compare-v1":
        raise ValueError("unsupported comparison protocol")
    builds = d.get("builds", [])
    if not isinstance(builds, list):
        raise ValueError("builds must be a list")
    seen = set()
    for b in builds:
        if not isinstance(b, dict) or not isinstance(b.get("id"), str) or not b["id"].strip():
            raise ValueError("every build needs a string id")
        if b["id"] in seen:
            raise ValueError(f"duplicate build id {b['id']}")
        seen.add(b["id"])
    seen.clear()
    for s in d.get("scenarios", []):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            raise ValueError("every scenario needs a string id")
        if not s["id"].strip() or s["id"] in seen:
            raise ValueError("duplicate or empty scenario id")
        seen.add(s["id"])


def _breakpoints(d):
    """The eligible set inside the DPS band changes only at these thresholds."""
    if d.get("status") != "complete":
        return []
    cap = dec(d.get("settings", {}).get("cap", 5))
    pool = []
    for b in d["builds"]:
        if not all(b.get(k) is True for k in ("eligible", "legal", "supported")):
            continue
        if any(str(x.get("status")).lower() != "available" for x in b.get("shopping", [])):
            continue
        m = b.get("metrics", {})
        values = {k: dec(m.get(k)) for k in ("route_success", "survival", "stat_dps",
                  "mob_dps", "clear_med", "clear_p90", "setup", "spend")}
        if any(v is None or v < 0 for v in values.values()) or values["spend"] > cap:
            continue
        pool.append(Agg(id=b["id"], legal=True, supported=True, within_budget=True,
                        scored=True, complete=True, **values))
    if not pool:
        return []
    best = max(a.stat_dps for a in pool)
    thresholds = {1 - a.stat_dps / best for a in pool} if best else {Fraction(0)}
    return [[str(t.numerator), str(t.denominator), balanced(pool, t)]
            for t in sorted(thresholds, reverse=True)]


def render(data: dict) -> str:
    """Return the offline HTML report for `data` (shape in the module docstring)."""
    if not isinstance(data, dict):
        raise ValueError("report data must be an object")
    d = _clean(data)
    d.setdefault("builds", [])
    _check(d)
    d["bands"] = _breakpoints(d)
    if d.get("status") != "complete":
        d.pop("expected", None)
        d.pop("rank_reversals", None)
    payload = json.dumps(d, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    title = html.escape(str(d.get("title") or "Chayula comparison report"))
    vals = {"TITLE": title, "DATA": payload}
    return re.sub(r"__(TITLE|DATA)__", lambda m: vals[m.group(1)], _PAGE)


_PAGE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>__TITLE__</title>
<style>
:root{--paper:#f6f1e7;--card:#fffdf8;--ink:#14213a;--mute:#5c6678;--rule:#dcd3c2;--navy:#0a1628;--navy2:#14263f;--teal:#17787d;--teal2:#5fd3c8;--cu:#b05a2a;--cu2:#e39560;--bad:#9b2c2c;--serif:"Iowan Old Style","Palatino Linotype",Palatino,Charter,Georgia,serif;--sans:-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Arial,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 var(--sans);overflow-wrap:anywhere}
header,main{max-width:1180px;margin:0 auto;padding:0 28px}
header{padding-top:56px;padding-bottom:6px;border-bottom:1px solid var(--rule)}
main{padding-bottom:80px}
.eyebrow{margin:0 0 10px;font:600 12px/1 var(--sans);letter-spacing:.18em;text-transform:uppercase;color:var(--cu)}
h1{font:500 clamp(2rem,4.5vw,3.2rem)/1.1 var(--serif);margin:0 0 14px;letter-spacing:-.01em}
.sub{margin:0 0 22px;color:var(--mute);font-size:.92rem}
section{margin:56px 0}
h2{font:500 1.65rem/1.2 var(--serif);margin:0 0 16px;padding-top:18px;border-top:1px solid var(--rule)}
h2::before{content:"";display:block;width:44px;height:3px;background:var(--cu);margin:-19px 0 16px}
h3{font:600 1.1rem/1.3 var(--serif);margin:0 0 6px}
h4{margin:0 0 6px;font:600 1rem var(--serif)}
.muted{color:var(--mute)}.empty{padding:28px;border:1px dashed var(--rule);border-radius:12px;color:var(--mute);background:var(--card)}
a{color:var(--teal)}a:hover{color:var(--cu)}
:focus-visible{outline:3px solid var(--cu);outline-offset:2px}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:8px;background:#fff;padding:6px 10px;z-index:9}
.vd{margin:24px 0 0;padding:14px 18px;border-left:5px solid var(--teal);background:var(--card);border-radius:0 10px 10px 0;font:500 1.15rem/1.4 var(--serif)}
.vd.warn{border-color:var(--cu)}.vd.bad{border-color:var(--bad);color:var(--bad)}
.ctl{display:flex;flex-wrap:wrap;gap:18px 28px;align-items:end;margin:24px 0;padding:16px 18px;background:var(--card);border:1px solid var(--rule);border-radius:12px}
.ctl label{display:grid;grid-template-columns:minmax(0,1fr);width:18rem;gap:4px;font-size:.74rem;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mute);min-width:0;max-width:100%}
select{min-width:0;width:100%;text-overflow:ellipsis}
select,input{font:inherit;font-size:.95rem;color:var(--ink);padding:7px 10px;border:1px solid #b9b09c;border-radius:8px;background:#fff;max-width:100%}
input[aria-invalid]{border-color:var(--bad)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin:0 0 8px}
.card{background:var(--card);border:1px solid var(--rule);border-radius:12px;padding:14px 16px;min-width:0}
.card .k{display:block;font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--mute)}
.card strong{font:500 1.5rem/1.3 var(--serif);color:var(--teal)}
.badges{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.badge{font-size:.78rem;font-weight:600;padding:2px 10px;border-radius:99px;border:1px solid var(--teal);color:var(--teal)}
.badge.w{border-color:var(--cu);color:var(--cu)}.badge.b{border-color:var(--bad);color:var(--bad)}
.sc{overflow-x:auto;border:1px solid var(--rule);border-radius:10px;background:var(--card);margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:.93rem;font-variant-numeric:tabular-nums}
caption{text-align:left;font:600 .78rem var(--sans);letter-spacing:.09em;text-transform:uppercase;color:var(--teal);padding:12px 14px 4px}
th,td{padding:9px 14px;text-align:left;vertical-align:top;border-top:1px solid var(--rule)}
thead th{font-size:.72rem;color:var(--mute);text-transform:uppercase;letter-spacing:.06em;border-top:0}
tbody th{font-weight:600}
tr.bad td,tr.bad th{color:var(--bad);background:#f7e9e4}
button{font:inherit;font-size:.88rem;cursor:pointer;padding:5px 12px;border-radius:8px;border:1px solid var(--teal);background:#fff;color:var(--teal)}
button:hover,button[aria-pressed=true]{background:var(--teal);color:#fff}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:24px;margin-top:20px}
.pair>div{min-width:0}
.tp{background:var(--navy);border-radius:14px;padding:12px;color:#dbe7f5;margin-top:8px}
.tp .dk,.dk{color:#9fb3cc}
svg.tree{display:block;width:100%;height:420px;background:radial-gradient(circle at 50% 40%,var(--navy2),var(--navy));border-radius:10px;touch-action:none;cursor:grab}
.tree .e{stroke:#2a3c58;stroke-width:1.5;vector-effect:non-scaling-stroke}.tree .e.on{stroke:#2fb3a8;stroke-width:2.2}
.tree .n{cursor:pointer}.tree .n circle,.tree .n polygon{fill:#22344f;stroke:#3b5273;stroke-width:1.2;vector-effect:non-scaling-stroke}
.tree .s-allocated circle,.tree .s-allocated polygon{fill:#2fb3a8;stroke:#8ff0e4}
.tree .s-add circle,.tree .s-add polygon{fill:var(--cu2);stroke:#ffd2b0}
.tree .s-refund circle,.tree .s-refund polygon{fill:var(--navy);stroke:var(--cu2);stroke-width:2.6;stroke-dasharray:3 2}
.tree .s-suggest circle,.tree .s-suggest polygon{fill:none;stroke:var(--teal2);stroke-width:2;stroke-dasharray:5 3}
.tree .sel circle,.tree .sel polygon{stroke:#fff;stroke-width:3.4}
.tree .n:focus-visible circle,.tree .n:focus-visible polygon{stroke:#fff;stroke-width:4}
.tb{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0 4px}
.tp button{background:var(--navy2);color:#dbe7f5;border-color:#3b5273}.tp button:hover{background:var(--teal)}
.lg{display:flex;flex-wrap:wrap;gap:6px 16px;list-style:none;padding:0;margin:8px 0;font-size:.8rem;color:#9fb3cc}
.sw{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:6px;vertical-align:-1px;border:2px solid #3b5273;background:#22344f}
.sw.s-allocated{background:#2fb3a8;border-color:#8ff0e4}.sw.s-add{background:var(--cu2);border-color:#ffd2b0}
.sw.s-refund{background:var(--navy);border:2px dashed var(--cu2)}.sw.s-suggest{background:none;border:2px dashed var(--teal2)}
.sw.s-socket{border-radius:2px;transform:rotate(45deg) scale(.85)}
.insp{margin-top:8px;padding:10px 12px;border-radius:8px;background:var(--navy2);min-height:3.2rem;font-size:.92rem}
.insp ul{margin:4px 0 0;padding-left:18px}
.tl{list-style:none;padding:0;margin:0;display:grid;gap:6px}.tl li{display:flex;gap:10px;align-items:baseline}
.tl .t{min-width:4.5rem;color:var(--mute);font-variant-numeric:tabular-nums}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:20px}
ul.w{padding-left:20px}code,.url{font:.85rem ui-monospace,Menlo,monospace}
</style></head><body>
<a class="skip" href="#view">Skip to report</a>
<header><p class="eyebrow">Chayula comparison</p><h1>__TITLE__</h1><p class="sub" id="sub"></p></header>
<main><div id="vd" role="status"></div><div id="ctl" class="ctl" role="group" aria-label="Report controls"></div><div id="view"></div>
<noscript><p class="empty">This report needs JavaScript. It runs offline and makes no network requests.</p></noscript></main>
<script type="application/json" id="d">__DATA__</script>
<script>
(()=>{'use strict';
const D=JSON.parse(document.getElementById('d').textContent);
const SV=new Set(['svg','g','circle','line','polygon','title']);
function h(t,a,...k){
 const e=SV.has(t)?document.createElementNS('http://www.w3.org/2000/svg',t):document.createElement(t);
 for(const [n,v] of Object.entries(a||{})){
  if(v==null||v===false)continue;
  if(n==='on'){for(const [ev,f] of Object.entries(v))e.addEventListener(ev,f);}
  else e.setAttribute(n,v===true?'':String(v));
 }
 for(const c of k.flat(2))if(c!=null&&c!==false)e.append(c.nodeType?c:String(c));
 return e;}
const arr=x=>Array.isArray(x)?x:[];
const txt=x=>x==null?'':typeof x==='object'?[x.level,x.label??x.name,x.value,x.note??x.text].filter(v=>v!=null&&v!=='').join(': '):String(x);
/* exact decimals as BigInt rationals */
function P(x){if(x==null||x==='')return null;
 const m=/^(-?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(String(x).trim());if(!m)return null;
 const f=m[3]||'',e=m[4]?parseInt(m[4],10):0;if(Math.abs(e)>1000||f.length>1000)return null;let n=BigInt(m[2]+f),d=10n**BigInt(f.length);
 if(e>0)n*=10n**BigInt(e);else if(e<0)d*=10n**BigInt(-e);
 return{n:m[1]?-n:n,d};}
const mul=(r,k)=>({n:r.n*k,d:r.d});
const sub=(a,b)=>({n:a.n*b.d-b.n*a.d,d:a.d*b.d});
const cmp=(a,b)=>{const x=a.n*b.d-b.n*a.d;return x>0n?1:x<0n?-1:0};
const digits=Number.isInteger(D.settings&&D.settings.digits)&&D.settings.digits>=0&&D.settings.digits<=8?D.settings.digits:2;
function F(r,dg=digits){const s=10n**BigInt(dg);let a=r.n*s;const neg=a<0n;if(neg)a=-a;
 let q=a/r.d;const m=(a%r.d)*2n;if(m>r.d||(m===r.d&&q%2n===1n))q++;
 let t=q.toString().padStart(dg+1,'0');if(dg)t=t.slice(0,-dg)+'.'+t.slice(-dg);
 return(neg&&q>0n?'-':'')+t;}
const U=k=>(D.units&&D.units[k])||({clear_med:' s',clear_p90:' s',setup:' s',spend:' ex'})[k]||'';
const V=(k,x,pc)=>{const r=P(x);return!r?'n/a':pc?F(mul(r,100n),1)+'%':F(r)+U(k);};
const AX=[['route_success','Route success',1,1],['survival','Survival',1,1],['stat_dps','Stationary DPS',1,0],['mob_dps','Mobile DPS (reported separately)',0,0],['clear_med','Clear, median',-1,0],['clear_p90','Clear, p90',-1,0],['setup','Setup',-1,0],['spend','Spend',-1,0]];
const builds=arr(D.builds),B=new Map(builds.map(b=>[b.id,b]));
const scs=arr(D.scenarios).length?arr(D.scenarios):[{id:'default',label:'Default scenario'}];
const lab=b=>b?String(b.label||b.id):'none';
const orig=B.get(D.original)||builds.find(b=>b.role==='original')||builds[0];
const tolOk=t=>{const r=P(t);return!!r&&r.n>=0n&&r.n<=r.d;};
const M=(b,s)=>{if(!b)return{};const c=b.scenarios&&b.scenarios[s];return Object.assign({},b.metrics,c&&c.metrics);};
function pick(t){const tol=P(t);if(D.status!=='complete'||!tol||!tolOk(t))return null;
 for(const [n,d,id] of D.bands)if(tol.n*BigInt(d)>=tol.d*BigInt(n))return id;
 return null;}
const st={t:tolOk(D.settings&&D.settings.tolerance)?String(D.settings.tolerance):'0.1',s:scs[0].id};
st.b=(B.get(pick(st.t))||builds.find(b=>b!==orig)||orig||{}).id;
/* helpers */
const sec=(t,...k)=>h('section',{},h('h2',{},t),...k);
const tbl=(cap,cols,rows,empty)=>rows.length?h('div',{class:'sc',tabindex:0,role:'region','aria-label':cap},
 h('table',{},h('caption',{},cap),h('thead',{},h('tr',{},cols.map(c=>h('th',{scope:'col'},c)))),
 h('tbody',{},rows.map(r=>h('tr',{class:r.bad?'bad':null},r.cells.map((c,i)=>i?h('td',{},c):h('th',{scope:'row'},c)))))))
 :h('p',{class:'muted'},cap+': '+(empty||'none recorded.'));
const R=(cells,bad)=>({cells,bad});
const ul=(a,e)=>arr(a).length?h('ul',{class:'w'},arr(a).map(i=>h('li',{},txt(i)))):h('p',{class:'muted'},e||'None recorded.');
const lk=u=>typeof u==='string'&&/^https:\/\//i.test(u)?h('a',{href:u,rel:'noopener noreferrer',target:'_blank',class:'url'},u):(u?'Link withheld (not https)':'No link');
const ST={allocated:'Allocated',add:'To add',refund:'To refund',suggest:'Suggested next point, not part of this build',none:'Not allocated'};
const SS=n=>['allocated','add','refund','suggest'].includes(n.state)?n.state:'none';
const tsum=T=>{const ns=arr(T&&T.nodes),c=s=>ns.filter(n=>SS(n)===s).length;
 return `${c('allocated')} allocated, ${c('add')} to add, ${c('refund')} to refund, ${c('suggest')} suggested, ${ns.filter(n=>n.socket).length} sockets.`;};
/* interactive passive tree */
function tree(T,name){
 const ns=arr(T&&T.nodes),root=h('div',{class:'tp'});
 if(!ns.length){root.append(h('p',{class:'dk'},'No tree data supplied.'));return{el:root,select(){}};}
 const xy=n=>[Number(n.x)||0,Number(n.y)||0];
 const idx=new Map(ns.map(n=>[String(n.id),n])),gs=new Map(),X=ns.map(n=>xy(n)[0]),Y=ns.map(n=>xy(n)[1]);
 const x0=Math.min(...X),x1=Math.max(...X),y0=Math.min(...Y),y1=Math.max(...Y);
 const r=Math.max(x1-x0,y1-y0,1)/70,pd=r*5,home={x:x0-pd,y:y0-pd,w:x1-x0+2*pd,h:y1-y0+2*pd};
 let v={...home},cur=null,drag=null;
 const svg=h('svg',{class:'tree',role:'group',tabindex:0,'aria-label':name+' passive tree. Arrow keys pan, plus and minus zoom, zero resets.'});
 const vb=()=>svg.setAttribute('viewBox',`${v.x} ${v.y} ${v.w} ${v.h}`);
 const zoom=f=>{v={x:v.x+v.w*(1-f)/2,y:v.y+v.h*(1-f)/2,w:v.w*f,h:v.h*f};vb();};
 const pan=(a,b)=>{v.x+=a*v.w;v.y+=b*v.h;vb();};
 const on=n=>n.state==='allocated'||n.state==='add';
 for(const e of arr(T.edges)){const p=idx.get(String(e[0])),q=idx.get(String(e[1]));
  if(p&&q){const a=xy(p),b=xy(q);svg.append(h('line',{class:'e'+(on(p)&&on(q)?' on':''),x1:a[0],y1:a[1],x2:b[0],y2:b[1]}));}}
 const insp=h('div',{class:'insp','aria-live':'polite'},h('span',{class:'dk'},'Select a node or socket to inspect it.'));
 function select(id){const n=idx.get(String(id)),g=gs.get(String(id));if(!n)return;
  if(cur){cur.classList.remove('sel');cur.setAttribute('aria-pressed','false');}
  cur=g;g.classList.add('sel');g.setAttribute('aria-pressed','true');
  insp.replaceChildren(h('h4',{},n.name||String(n.id)),h('p',{},'ID '+n.id+'. '+ST[SS(n)]+'.'),
   n.socket?h('p',{},n.socket.jewel?'Jewel socket holding: '+n.socket.jewel:'Jewel socket, empty or unspecified.'):null,
   arr(n.stats).length?h('ul',{},arr(n.stats).map(t=>h('li',{},txt(t)))):h('span',{class:'dk'},'No stat text supplied.'));}
 for(const n of ns){const [x,y]=xy(n),s=SS(n),k=1.35*r;
  const shape=n.socket?h('polygon',{points:`${x},${y-k} ${x+k},${y} ${x},${y+k} ${x-k},${y}`}):h('circle',{cx:x,cy:y,r});
  const g=h('g',{class:'n s-'+s,role:'button',tabindex:0,'aria-pressed':'false',
   'aria-label':`${n.name||n.id}, ${ST[s].toLowerCase()}${n.socket?', jewel socket':''}`,
   on:{click:()=>select(n.id),keydown:e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(n.id);}}}},
   h('title',{},n.name||String(n.id)),shape);
  gs.set(String(n.id),g);svg.append(g);}
 svg.addEventListener('keydown',e=>{const m={ArrowLeft:[-.1,0],ArrowRight:[.1,0],ArrowUp:[0,-.1],ArrowDown:[0,.1]}[e.key];
  if(m){e.preventDefault();pan(...m);}else if(e.key==='+'||e.key==='='){zoom(.8);}else if(e.key==='-'){zoom(1.25);}else if(e.key==='0'){v={...home};vb();}});
 svg.addEventListener('pointerdown',e=>{if(e.target.closest('.n'))return;drag={x:e.clientX,y:e.clientY};svg.setPointerCapture(e.pointerId);});
 svg.addEventListener('pointermove',e=>{if(!drag)return;const rc=svg.getBoundingClientRect(),k=Math.max(v.w/rc.width,v.h/rc.height);
  v.x-=(e.clientX-drag.x)*k;v.y-=(e.clientY-drag.y)*k;drag={x:e.clientX,y:e.clientY};vb();});
 svg.addEventListener('pointerup',()=>{drag=null;});
 vb();
 const bt=(t,f)=>h('button',{type:'button',on:{click:f}},t);
 root.append(svg,h('div',{class:'tb'},bt('Zoom in',()=>zoom(.8)),bt('Zoom out',()=>zoom(1.25)),bt('Reset view',()=>{v={...home};vb();})),
  h('ul',{class:'lg'},[['allocated','Allocated'],['add','To add'],['refund','To refund'],['suggest','Suggested next point, not in this build'],['socket','Jewel socket']]
   .map(([c,t])=>h('li',{},h('i',{class:'sw s-'+c,'aria-hidden':'true'}),t))),insp);
 return{el:root,select};}
/* page */
const vd=document.getElementById('vd'),ctl=document.getElementById('ctl'),view=document.getElementById('view');
document.getElementById('sub').textContent=[D.protocol,'Run status: '+(D.status||'unspecified'),D.fixture?(typeof D.fixture==='string'?D.fixture:'Synthetic fixture data'):null].filter(Boolean).join('  |  ');
function verdict(){let c='',m;
 if(!builds.length){c='warn';m='No finalists in the archive.';}
 else if(D.status!=='complete'){c='bad';m=(D.status==='partial'?'Partial run':D.status==='failed'?'Failed run':'Run not marked complete')+'. No winner is shown and figures are diagnostic only.';}
 else{const p=pick(st.t);m=p?'Balanced pick at tolerance '+st.t+': '+lab(B.get(p)):'No eligible build under the current rules. No winner is shown.';if(!p)c='warn';}
 return h('p',{class:'vd '+c},m);}
function expected(){const E=D.expected;if(!E)return null;const rows=[];let ok=0,n=0;
 for(const [id,ms] of Object.entries(E.builds||{})){const b=B.get(id);
  for(const [k,x] of Object.entries(ms)){const o=b&&b.metrics?b.metrics[k]:undefined,a=P(o),e=P(x),m=!!a&&!!e&&cmp(a,e)===0;n++;if(m)ok++;
   rows.push(R([b?lab(b):id,k,o==null?'n/a':String(o),String(x),m?'Match':b?'Mismatch':'Build missing'],!m));}}
 if('winner' in E){const et=E.tolerance??(D.settings&&D.settings.tolerance)??'0.1',same=P(et)&&cmp(P(et),P(st.t))===0,o=pick(st.t),w=E.winner==null?null:E.winner;
  rows.push(R(['(winner)','balanced pick',o?lab(B.get(o)):'none',w==null?'none':lab(B.get(w))||String(w),!same?'Not compared (tolerance changed)':o===w?'Match':'Mismatch'],same&&o!==w));}
 return sec('Observed against expected fixture values',h('p',{},`${ok} of ${n} metric values match exactly.`),
  tbl('Observed and expected',['Build','Measure','Observed','Expected','Result'],rows));}
function draw(){
 vd.replaceChildren(verdict());
 const b=B.get(st.b),glob=sec('Warnings and limitations',h('h3',{},'Warnings'),ul([...arr(D.warnings),...arr(b&&b.warnings)]),
  h('h3',{},'Limitations and skipped checks'),ul([...arr(D.limitations),...arr(D.skips)]));
 if(!b){view.replaceChildren(sec('Archive',h('p',{class:'empty'},'No finalists in the archive. Nothing to compare.')),glob);return;}
 const o=orig,m0=M(o,st.s),m1=M(b,st.s),ta=tree(o.tree,lab(o)),tb=tree(b.tree,lab(b));
 const sp=b.spirit,spt=sp&&sp.used!=null&&sp.total!=null?`${sp.used} of ${sp.total}`+(Number(sp.used)>Number(sp.total)?' (over)':''):'n/a';
 const card=(k,x)=>h('div',{class:'card'},h('span',{class:'k'},k),h('strong',{},x));
 const done=D.status==='complete';
 const badges=h('div',{class:'badges'},
  b.supported===false?h('span',{class:'badge b'},'Unsupported'):null,b.legal===false?h('span',{class:'badge b'},'Illegal'):null,
  b.eligible!==true?h('span',{class:'badge w'},'Not eligible for ranking'):null,done&&b.frontier?h('span',{class:'badge'},'On frontier'):null,
  b===o?h('span',{class:'badge'},'Original'):null);
 const rows=AX.map(([k,l,dir,pc])=>{const a=P(m0[k]),c=P(m1[k]);let d='n/a',w='not comparable';
  if(a&&c){const x=sub(c,a),s=cmp(c,a);d=(x.n>0n?'+':'')+(pc?F(mul(x,100n),1)+' pts':F(x)+U(k));w=!s?'same':!dir?'reported separately':s*dir>0?'better':'worse';}
  return R([l,V(k,m0[k],pc),V(k,m1[k],pc),d,w],w==='worse');});
 const scn=b.scenarios&&b.scenarios[st.s],ev=arr((scn&&scn.timeline)||b.timeline);
 const tdet=h('div',{class:'card','aria-live':'polite'},'Select an event to inspect it.');
 const evb=[];
 const tl=ev.length?h('ol',{class:'tl'},ev.map(e=>{const bt=h('button',{type:'button','aria-pressed':'false',on:{click:()=>{evb.forEach(x=>x.setAttribute('aria-pressed','false'));bt.setAttribute('aria-pressed','true');
   tdet.replaceChildren(h('strong',{},e.label||'Event'),h('p',{},`Time: ${e.t??'n/a'}. Kind: ${e.kind||'event'}.`),e.detail?h('p',{},e.detail):null);}}},e.label||'Event');
  evb.push(bt);return h('li',{},h('span',{class:'t'},String(e.t??'')),bt,e.kind?h('span',{class:'muted'},e.kind):null);})):h('p',{class:'muted'},'No timeline events recorded.');
 const ord=l=>[...arr(l)].sort((a,c)=>(a.order??0)-(c.order??0));
 const nm=(T,id)=>{const n=arr(T&&T.nodes).find(n=>String(n.id)===String(id));return n&&n.name||String(id);};
 const chg=(cap,l)=>tbl(cap,['Order','Node','Note','Inspect'],ord(l).map((x,i)=>{const nme=x.name||nm(b.tree,x.node);
  return R([String(x.order??i+1),nme,x.note||'',h('button',{type:'button','aria-label':'Inspect '+nme,on:{click:()=>tb.select(String(x.node))}},'Inspect')]);}));
 const skills=[];
 for(const a of arr(b.skills)){skills.push(R([a.name,'Active',a.tier==null?'n/a':String(a.tier),a.disabled?'Disabled':'Enabled',a.link?lk(a.link):''],a.disabled));
  for(const s of arr(a.supports))skills.push(R([s.name,'Support of '+a.name,s.tier==null?'n/a':String(s.tier),s.disabled?'Disabled':'Enabled',''],s.disabled));}
 const shop=ord(b.shopping).map((x,i)=>{const na=String(x.status||'').toLowerCase()!=='available',c=P(x.cost);
  return R([String(x.order??i+1),x.item||'',c?F(c)+' '+(x.currency||'ex'):'n/a',na?'Unavailable':x.status||'unknown',na?'No purchasable listing':lk(x.link)],na);});
 const at=Object.entries(b.attributes||{}).map(([k,x])=>R([k,x&&typeof x==='object'?String(x.have??'n/a'):String(x),x&&typeof x==='object'?String(x.need??'n/a'):'']));
 const rev=[...arr(D.rank_reversals).map(x=>[x.rule,x.pick])];
 if(done){rev.push(['Default tolerance',pick(D.settings?.tolerance??'0.1')],['Tolerance 0 (live)',pick('0')],['Tolerance '+st.t+' (live)',pick(st.t)]);}
 const nr=new Set(rev.map(x=>x[1]??'none')).size>1;
 view.replaceChildren(
  h('section',{},badges,h('div',{class:'cards'},card('Spend',V('spend',m1.spend)),card('Survival',V('survival',m1.survival,1)),card('Route success',V('route_success',m1.route_success,1)),card('Spirit',spt),card('Run status',D.status||'unspecified')),
   arr(b.reasons).length?h('div',{},h('h3',{},'Why this build is diagnostic'),ul(b.reasons)):null),
  sec('Original and selected build, side by side',tbl('Measures, original against selected',['Measure','Original: '+lab(o),'Selected: '+lab(b),'Change','Reading'],rows),
   h('div',{class:'pair'},h('div',{},h('h3',{},'Original: '+lab(o)),h('p',{class:'muted'},tsum(o.tree)),ta.el),h('div',{},h('h3',{},'Selected: '+lab(b)),h('p',{class:'muted'},tsum(b.tree)),tb.el))),
  sec('Tree changes',chg('Refunds, in order',b.refunds),chg('Additions, in order',b.additions),
   h('h3',{},'Next-point suggestions (not part of this build)'),chg('Suggested next points, marked separately',b.suggestions)),
  sec('Skills and supports',tbl('Every active skill and support, with tier',['Skill','Role','Tier','Status','Link'],skills)),
  sec('Gear and shopping',tbl('Gear',['Slot','Item','Mods','Status','Link'],arr(b.gear).map(g=>R([g.slot||'',g.name||'',arr(g.mods).join('; '),g.status||'unknown',lk(g.link)],String(g.status||'').toLowerCase()==='unavailable'))),
   tbl('Shopping sequence',['Step','Item','Cost','Status','Link'],shop)),
  sec('Spirit, attributes and rotation',h('div',{class:'two'},h('div',{},h('h3',{},'Spirit'),h('p',{},spt),tbl('Attributes',['Attribute','Have','Need'],at)),
   h('div',{},h('h3',{},'Rotation'),arr(b.rotation).length?h('ol',{},arr(b.rotation).map(x=>h('li',{},txt(x&&x.text!=null?x.text:x)))):h('p',{class:'muted'},'No rotation recorded.')))),
  sec('Costs and risks',h('div',{class:'two'},h('div',{},h('h3',{},'Spend'),h('p',{},V('spend',m1.spend)+(D.settings&&P(D.settings.cap)?' of cap '+F(P(D.settings.cap))+U('spend'):'')),h('h3',{},'Survival losses'),ul(b.survival_losses)),
   h('div',{},h('h3',{},'Disabled skills'),ul(b.disabled_skills),h('h3',{},'Estimates'),ul(b.estimates),h('h3',{},'Unsupported effects'),ul(b.unsupported_effects)))),
  sec('Timeline',scs.length>1&&scn&&scn.note?h('p',{class:'muted'},scn.note):null,tl,tdet),
  done?sec('Rank reversals',h('p',{},nr?'Rank reversal: the pick depends on the rule or tolerance.':'No reversal across the listed rules.'),
   tbl('Pick by rule',['Rule','Pick'],rev.map(x=>R([String(x[0]),x[1]?lab(B.get(x[1]))||String(x[1]):'none'])))):null,
  expected(),glob);}
/* controls */
const mk=(lbl,el)=>h('label',{},lbl,el);
const opt=(v,t,s)=>h('option',{value:v,selected:s},t);
const sb=h('select',{'aria-label':'Build',disabled:!builds.length,on:{change:e=>{st.b=e.target.value;draw();}}},builds.map(b=>opt(b.id,lab(b)+(b.supported===false?' (unsupported)':''),b.id===st.b)));
const ss=h('select',{'aria-label':'Scenario',on:{change:e=>{st.s=e.target.value;draw();}}},scs.map(s=>opt(s.id,String(s.label||s.id),s.id===st.s)));
const tr=h('input',{type:'range',min:0,max:1,step:0.001,value:st.t,'aria-label':'Tolerance slider',disabled:!builds.length});
const tn=h('input',{type:'number',min:0,max:1,step:0.001,value:st.t,'aria-label':'Tolerance value',disabled:!builds.length});
const setT=(a,c)=>{const x=a.value;if(x===''||!tolOk(x)){a.setAttribute('aria-invalid','true');return;}a.removeAttribute('aria-invalid');st.t=x;c.value=x;draw();};
tr.addEventListener('input',()=>setT(tr,tn));tn.addEventListener('input',()=>setT(tn,tr));
ctl.append(mk('Build',sb),mk('Scenario',ss),mk('Tolerance, share of best stationary DPS given up (0 to 1)',tr),mk('Tolerance value',tn));
draw();
})();
</script></body></html>
'''

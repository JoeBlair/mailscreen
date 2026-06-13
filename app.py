"""Interactive review app — override categories and act on selected rows.

  python app.py                 # loads the newest report, opens a browser

Unlike the static dashboard (visualize.py), this runs a tiny local web server so
the buttons can actually talk to Microsoft Graph:
  - tick rows and click "Move selected" / "Unsubscribe selected"
  - change a row's category with the dropdown; the move target updates live
Nothing happens to your mailbox until you click a button.
"""
import argparse
import csv
import glob
import os
import threading
import webbrowser

from dotenv import load_dotenv
from flask import Flask, jsonify, request

import providers
import rules
import screen  # reuse _log_unsubscribe / REPORT_DIR
from classifier import CATEGORIES

load_dotenv()

REPORT_DIR = os.path.join(os.path.dirname(__file__), "reports")
SUGGEST = {  # where each category SHOULD live
    "legit_important": "inbox",
    "legit_promotional": "inbox",
    "spam": "junk",
    "phishing": "junk",
}

app = Flask(__name__)
STATE: dict = {"provider": None, "rows": {}, "source": ""}


def _load_latest() -> None:
    files = sorted(glob.glob(os.path.join(REPORT_DIR, "report_*.csv")), reverse=True)
    if not files:
        raise SystemExit("No report_*.csv found in reports/. Run screen.py first.")
    rows = {}
    with open(files[0], newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows[r["message_id"]] = r
    STATE["rows"] = rows
    STATE["source"] = os.path.basename(files[0])


@app.get("/api/data")
def api_data():
    return jsonify({
        "source": STATE["source"],
        "categories": CATEGORIES,
        "rows": list(STATE["rows"].values()),
    })


@app.post("/api/move")
def api_move():
    """Body: {moves: [{id, dest}]}. dest is 'inbox' or 'junk'."""
    results = []
    for mv in request.json.get("moves", []):
        mid, dest = mv["id"], mv["dest"]
        r = STATE["rows"].get(mid)
        if not r or dest not in ("inbox", "junk"):
            results.append({"id": mid, "ok": False, "msg": "bad request"})
            continue
        if dest == r["current_folder"]:
            results.append({"id": mid, "ok": False, "msg": "already there"})
            continue
        try:
            STATE["provider"].move(mid, dest)
            r["current_folder"] = dest
            results.append({"id": mid, "ok": True})
        except Exception as exc:  # noqa: BLE001
            results.append({"id": mid, "ok": False, "msg": str(exc)})
    return jsonify(results)


@app.post("/api/unsubscribe")
def api_unsubscribe():
    """Body: {ids: [...]}. One-click unsubscribe; phishing is refused."""
    results = []
    for mid in request.json.get("ids", []):
        r = STATE["rows"].get(mid)
        url = (r or {}).get("unsub_url", "")
        if not r or not url or r["category"] == "phishing":
            results.append({"id": mid, "ok": False, "msg": "no link / phishing"})
            continue
        ok = STATE["provider"].unsubscribe(url)
        screen._log_unsubscribe(r, "ok" if ok else "failed")
        results.append({"id": mid, "ok": ok})
    return jsonify(results)


@app.post("/api/recategorize")
def api_recategorize():
    """Body: {id, category}. Persists the override in memory for this session."""
    d = request.json
    r = STATE["rows"].get(d.get("id"))
    if r and d.get("category") in CATEGORIES:
        r["category"] = d["category"]
        return jsonify(ok=True)
    return jsonify(ok=False), 400


@app.post("/api/rule")
def api_rule():
    """Body: {match, category}. Saves a permanent rule for a sender/domain."""
    d = request.json
    m, c = d.get("match"), d.get("category")
    if not m or c not in CATEGORIES:
        return jsonify(ok=False), 400
    rules.add(m, c)
    # reflect immediately in the in-memory rows for this sender
    for r in STATE["rows"].values():
        if (r.get("sender_addr") or "").lower() == m.lower():
            r["category"] = c
    return jsonify(ok=True)


@app.get("/")
def index():
    return PAGE


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>mailscreen — review & act</title>
<style>
  body { font-family: -apple-system, system-ui, sans-serif; margin: 0; background: #f5f6f8; color: #1a1a1a; }
  header { background: #fff; padding: 16px 24px; border-bottom: 1px solid #e3e6ea; position: sticky; top: 0; z-index: 5; }
  header h1 { margin: 0; font-size: 18px; }
  .src { color: #888; font-size: 12px; }
  .bar { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 12px; }
  input, select { padding: 7px 9px; border: 1px solid #ccd0d5; border-radius: 8px; font-size: 13px; }
  #search { flex: 1; min-width: 180px; }
  button { padding: 8px 14px; border: 0; border-radius: 8px; font-size: 13px; font-weight: 600; cursor: pointer; }
  .move-btn { background: #1565c0; color: #fff; }
  .unsub-btn { background: #ef6c00; color: #fff; }
  button:disabled { opacity: .45; cursor: default; }
  .wrap { padding: 16px 24px; }
  table { width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; border: 1px solid #e3e6ea; border-radius: 10px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid #eef0f2; vertical-align: top; }
  th { background: #fafbfc; cursor: pointer; user-select: none; position: sticky; top: 0; }
  td.subj { max-width: 300px; }
  .reason { color: #888; }
  tr.done { opacity: .4; }
  .pill { padding: 2px 7px; border-radius: 20px; color: #fff; font-size: 11px; font-weight: 600; }
  .move { color: #c62828; font-weight: 600; } .keep { color: #aaa; }
  a.unsub { padding: 2px 8px; border: 1px solid #1565c0; border-radius: 6px; color: #1565c0; text-decoration: none; font-size: 11px; }
  #toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); background: #222; color: #fff;
           padding: 10px 18px; border-radius: 8px; font-size: 13px; opacity: 0; transition: .3s; }
  #toast.show { opacity: 1; }
  .catsel { font-size: 12px; padding: 3px 5px; }
</style></head>
<body>
<header>
  <h1>📬 mailscreen — review &amp; act</h1><span class="src" id="src"></span>
  <div class="bar">
    <input id="search" placeholder="Search…">
    <select id="catf"><option value="">All categories</option></select>
    <select id="actf"><option value="">All actions</option><option value="MOVE">Misfiled only</option><option value="keep">Correctly filed</option></select>
    <select id="unsubf"><option value="">Unsub: any</option><option value="any">Can unsubscribe</option><option value="one-click">One-click</option></select>
    <button class="move-btn" id="moveBtn" onclick="doMove()">Move selected (0)</button>
    <button class="unsub-btn" id="unsubBtn" onclick="doUnsub()">Unsubscribe selected (0)</button>
    <button id="grpBtn" style="background:#37474f;color:#fff" onclick="toggleGroup()">Group by sender</button>
    <button style="background:#eceff1" onclick="selectAllVisible()">Select all shown</button>
    <button style="background:#eceff1" onclick="clearSel()">Clear</button>
    <span style="font-size:11px;color:#888">tip: shift-click a checkbox to select a range</span>
  </div>
</header>
<div class="wrap">
  <div id="senders" style="display:none"></div>
  <table id="tbl"><thead><tr>
    <th><input type="checkbox" id="selall" onclick="toggleAll(this)"></th>
    <th data-k="action">Action</th><th data-k="category">Category</th><th data-k="confidence">Conf</th>
    <th data-k="unsubscribe">Unsub</th><th data-k="sender_name">From</th><th data-k="subject">Subject</th>
    <th data-k="received">Received</th><th data-k="reason">Why</th>
  </tr></thead><tbody></tbody></table>
</div>
<div id="toast"></div>
<script>
const SUGGEST = {legit_important:'inbox', legit_promotional:'inbox', spam:'junk', phishing:'junk'};
const CATCOLOR = {legit_important:'#2e7d32', legit_promotional:'#1565c0', spam:'#ef6c00', phishing:'#c62828'};
function colorByCat(c){ return CATCOLOR[c] || '#999'; }
let DATA = [], CATS = [], sortK = 'action', sortDir = 1, grouped = false;
let lastIdx = null, lastVisible = [];   // for shift-click range selection
const sel = new Set();

function esc(s){ return (s||'').replace(/[&<>"]/g, m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m])); }
function actionOf(r){ const d = SUGGEST[r.category]; return d !== r.current_folder ? `MOVE ${r.current_folder} -> ${d}` : 'keep'; }
function toast(m){ const t=document.getElementById('toast'); t.textContent=m; t.classList.add('show'); setTimeout(()=>t.classList.remove('show'),2600); }

async function load(){
  const d = await (await fetch('/api/data')).json();
  DATA = d.rows; CATS = d.categories;
  document.getElementById('src').textContent = 'source: ' + d.source + ' · ' + DATA.length + ' emails';
  const cf = document.getElementById('catf'); CATS.forEach(c=>cf.add(new Option(c,c)));
  render();
}

function visible(){
  const q=search.value.toLowerCase(), cf=catf.value, af=actf.value, uf=unsubf.value;
  return DATA.filter(r =>
    (!cf||r.category===cf) && (!af||actionOf(r).startsWith(af)) &&
    (!uf||(uf==='any'?!!r.unsubscribe:r.unsubscribe===uf)) &&
    (!q||(r.sender_name+r.sender_addr+r.subject+r.reason).toLowerCase().includes(q)))
    .sort((a,b)=>{const x=(sortK==='action')?actionOf(a):a[sortK], y=(sortK==='action')?actionOf(b):b[sortK]; return (x>y?1:-1)*sortDir;});
}

function unsubCell(r){
  if(r.category==='phishing'||!r.unsubscribe) return '<span class="keep">—</span>';
  if(r.unsub_url) return `<a class="unsub" href="${esc(r.unsub_url)}" target="_blank" rel="noopener">unsubscribe</a>`+(r.unsubscribe==='one-click'?' ⚡':'');
  return '<span class="keep">via email</span>';
}

function render(){ grouped ? renderSenders() : renderTable(); }

function toggleGroup(){
  grouped = !grouped;
  grpBtn.textContent = grouped ? 'Show messages' : 'Group by sender';
  document.getElementById('senders').style.display = grouped ? 'block' : 'none';
  document.getElementById('tbl').style.display = grouped ? 'none' : 'table';
  render();
}

function renderSenders(){
  const groups = {};
  visible().forEach(r=>{ (groups[r.sender_addr] ||= {addr:r.sender_addr, name:r.sender_name, rows:[]}).rows.push(r); });
  const arr = Object.values(groups).sort((a,b)=>b.rows.length-a.rows.length);
  document.getElementById('senders').innerHTML =
    `<table><thead><tr><th>#</th><th>Sender</th><th>Mix</th><th>Unsub</th><th>Bulk action (saves a rule)</th></tr></thead><tbody>` +
    arr.map(g=>{
      const cc={}; g.rows.forEach(r=>cc[r.category]=(cc[r.category]||0)+1);
      const mix = Object.entries(cc).map(([c,n])=>`<span class="pill" style="background:${colorByCat(c)}">${c.replace('legit_','')} ${n}</span>`).join(' ');
      const oc = g.rows.some(r=>r.unsubscribe==='one-click' && r.category!=='phishing');
      const a = esc(g.addr);
      return `<tr><td>${g.rows.length}</td>
        <td>${esc(g.name)||a}<br><span class="reason">${a}</span></td>
        <td>${mix}</td><td>${oc?'⚡':'—'}</td>
        <td><button class="move-btn" onclick="groupRule('${a}','legit_important')">Always Inbox</button>
            <button style="background:#777;color:#fff" onclick="groupRule('${a}','spam')">Always Junk</button>
            ${oc?`<button class="unsub-btn" onclick="groupUnsub('${a}')">Unsub all</button>`:''}</td></tr>`;
    }).join('') + `</tbody></table>`;
}

async function groupRule(addr, category){
  const dest = SUGGEST[category];
  const grp = DATA.filter(r=>r.sender_addr===addr && !r._done);
  const toMove = grp.filter(r=>r.current_folder!==dest).length;
  if(!confirm(`Always treat ${addr} as "${category.replace('legit_','')}"?\\nSaves a permanent rule and moves ${toMove} message(s) now.`)) return;
  await fetch('/api/rule',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({match:addr,category})});
  grp.forEach(r=>r.category=category);
  const moves = grp.filter(r=>r.current_folder!==dest).map(r=>({id:r.message_id,dest}));
  if(moves.length){
    const res = await (await fetch('/api/move',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves})})).json();
    res.forEach(x=>{ if(x.ok){ const r=DATA.find(y=>y.message_id===x.id); r.current_folder=dest; } });
  }
  toast(`Rule saved for ${addr} · moved ${moves.length}`); render();
}

async function groupUnsub(addr){
  const ids = DATA.filter(r=>r.sender_addr===addr && !r._done && r.unsubscribe==='one-click' && r.category!=='phishing').map(r=>r.message_id);
  if(!ids.length){ toast('No one-click unsubscribe for this sender'); return; }
  if(!confirm(`Unsubscribe from ${addr} (${ids.length} message(s))?`)) return;
  const res = await (await fetch('/api/unsubscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})})).json();
  let ok=0; res.forEach(x=>{ if(x.ok){ ok++; const r=DATA.find(y=>y.message_id===x.id); r._done=true; } });
  toast(`Unsubscribed ${ok}/${res.length} (logged)`); render();
}

function renderTable(){
  const tb = document.querySelector('#tbl tbody');
  lastVisible = visible();
  tb.innerHTML = lastVisible.map((r,i)=>{
    const act = actionOf(r), mv = act.startsWith('MOVE');
    const opts = CATS.map(c=>`<option ${c===r.category?'selected':''}>${c}</option>`).join('');
    return `<tr class="${r._done?'done':''}">
      <td><input type="checkbox" ${sel.has(r.message_id)?'checked':''} ${r._done?'disabled':''} onclick="pick(event,${i})"></td>
      <td class="${mv?'move':'keep'}">${mv?esc(act):'keep'}</td>
      <td><select class="catsel" onchange="recat('${r.message_id}',this.value)">${opts}</select></td>
      <td>${esc(r.confidence)}</td>
      <td>${unsubCell(r)}</td>
      <td>${esc(r.sender_name)||esc(r.sender_addr)}</td>
      <td class="subj">${esc(r.subject)}</td>
      <td>${esc((r.received||'').slice(0,10))}</td>
      <td class="reason">${esc(r.reason)}</td></tr>`;
  }).join('');
  counts();
}

function counts(){
  let m=0,u=0;
  sel.forEach(id=>{ const r=DATA.find(x=>x.message_id===id); if(!r||r._done) return;
    if(actionOf(r).startsWith('MOVE')) m++;
    if(r.unsubscribe==='one-click' && r.category!=='phishing') u++; });
  moveBtn.textContent=`Move selected (${m})`; moveBtn.disabled=!m;
  unsubBtn.textContent=`Unsubscribe selected (${u})`; unsubBtn.disabled=!u;
}

function pick(ev, idx){
  const r = lastVisible[idx]; if(!r || r._done) return;
  const on = ev.target.checked;
  if(ev.shiftKey && lastIdx!==null){           // select/deselect the whole range
    const a=Math.min(lastIdx,idx), b=Math.max(lastIdx,idx);
    for(let i=a;i<=b;i++){ const rr=lastVisible[i]; if(rr && !rr._done){ on?sel.add(rr.message_id):sel.delete(rr.message_id); } }
  } else {
    on?sel.add(r.message_id):sel.delete(r.message_id);
  }
  lastIdx = idx;
  renderTable();
}
function selectAllVisible(){ visible().forEach(r=>{ if(!r._done) sel.add(r.message_id); }); render(); }
function clearSel(){ sel.clear(); lastIdx=null; render(); }
function toggleAll(cb){ visible().forEach(r=>{ if(r._done) return; cb.checked?sel.add(r.message_id):sel.delete(r.message_id); }); render(); }

async function recat(id,cat){
  const r = DATA.find(x=>x.message_id===id); r.category=cat;
  await fetch('/api/recategorize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,category:cat})});
  render();
}

async function doMove(){
  const moves = [...sel].map(id=>DATA.find(x=>x.message_id===id)).filter(r=>r&&!r._done&&actionOf(r).startsWith('MOVE'))
    .map(r=>({id:r.message_id, dest:SUGGEST[r.category]}));
  if(!moves.length) return;
  if(!confirm(`Move ${moves.length} message(s) between Inbox and Junk?`)) return;
  const res = await (await fetch('/api/move',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves})})).json();
  let ok=0; res.forEach(x=>{ if(x.ok){ ok++; const r=DATA.find(y=>y.message_id===x.id); r._done=true; sel.delete(x.id);} });
  toast(`Moved ${ok}/${res.length}`); render();
}

async function doUnsub(){
  const ids = [...sel].map(id=>DATA.find(x=>x.message_id===id)).filter(r=>r&&!r._done&&r.unsubscribe==='one-click'&&r.category!=='phishing').map(r=>r.message_id);
  if(!ids.length) return;
  if(!confirm(`Unsubscribe from ${ids.length} sender(s)?`)) return;
  const res = await (await fetch('/api/unsubscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})})).json();
  let ok=0; res.forEach(x=>{ if(x.ok){ ok++; const r=DATA.find(y=>y.message_id===x.id); r._done=true; sel.delete(x.id);} });
  toast(`Unsubscribed ${ok}/${res.length} (logged)`); render();
}

document.querySelectorAll('#tbl th[data-k]').forEach(th=>th.onclick=()=>{ const k=th.dataset.k; sortDir=(k===sortK)?-sortDir:1; sortK=k; render(); });
['search','catf','actf','unsubf'].forEach(id=>document.getElementById(id).oninput=render);
load();
</script>
</body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="outlook",
                    help="mailbox to act on: outlook (default) | gmail")
    args = ap.parse_args()
    STATE["provider"] = providers.get_provider(args.provider)
    STATE["provider"].authenticate()
    _load_latest()
    print(f"Loaded {len(STATE['rows'])} emails from {STATE['source']}")
    print("Opening http://127.0.0.1:5000  (Ctrl-C to stop)")
    threading.Timer(1.0, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(port=5000, debug=False)


if __name__ == "__main__":
    main()

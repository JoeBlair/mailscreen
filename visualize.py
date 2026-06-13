"""Turn a report CSV into a self-contained HTML dashboard.

  python visualize.py                 # newest report in reports/
  python visualize.py reports/x.csv   # a specific report

Writes reports/dashboard_<timestamp>.html and opens it in your browser.
"""
import csv
import glob
import json
import os
import sys
import webbrowser
from collections import Counter

REPORT_DIR = os.path.join(os.path.dirname(__file__), "reports")
CATEGORIES = ["legit_important", "legit_promotional", "spam", "phishing"]
CAT_COLORS = {
    "legit_important": "#2e7d32",
    "legit_promotional": "#1565c0",
    "spam": "#ef6c00",
    "phishing": "#c62828",
}
TABLE_KEYS = (
    "action", "category", "confidence", "current_folder", "suggested_folder",
    "unsubscribe", "unsub_url", "sender_name", "sender_addr", "subject",
    "received", "reason",
)


def _latest_csv() -> str:
    files = sorted(glob.glob(os.path.join(REPORT_DIR, "report_*.csv")), reverse=True)
    if not files:
        sys.exit("No report_*.csv found in reports/. Run screen.py first.")
    return files[0]


def build_dashboard(csv_path: str) -> str:
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    total = len(rows)
    by_cat = Counter(r["category"] for r in rows)
    misfiled = [r for r in rows if r["action"].startswith("MOVE")]
    good_in_junk = sum(1 for r in misfiled if r["current_folder"] == "junk")
    junk_in_inbox = sum(1 for r in misfiled if r["current_folder"] == "inbox")
    unsub_count = sum(1 for r in rows if r.get("unsubscribe"))

    inbox_counts = [sum(1 for r in rows if r["category"] == c and r["current_folder"] == "inbox") for c in CATEGORIES]
    junk_counts = [sum(1 for r in rows if r["category"] == c and r["current_folder"] == "junk") for c in CATEGORIES]

    table_rows = [{k: r.get(k, "") for k in TABLE_KEYS} for r in rows]

    data = {
        "categories": CATEGORIES,
        "colors": [CAT_COLORS[c] for c in CATEGORIES],
        "donut": [by_cat.get(c, 0) for c in CATEGORIES],
        "inbox": inbox_counts,
        "junk": junk_counts,
        "rows": table_rows,
    }

    html = _TEMPLATE.format(
        source=os.path.basename(csv_path),
        total=total,
        good_in_junk=good_in_junk,
        junk_in_inbox=junk_in_inbox,
        unsub_count=unsub_count,
        data_json=json.dumps(data),
    )

    out = csv_path.replace("report_", "dashboard_").replace(".csv", ".html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out


_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>mailscreen dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
  body {{ font-family: -apple-system, system-ui, sans-serif; margin: 0; background: #f5f6f8; color: #1a1a1a; }}
  header {{ background: #fff; padding: 20px 28px; border-bottom: 1px solid #e3e6ea; }}
  header h1 {{ margin: 0; font-size: 20px; }}
  header .src {{ color: #888; font-size: 13px; margin-top: 4px; }}
  .wrap {{ max-width: 1140px; margin: 0 auto; padding: 24px 28px; }}
  .cards {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
  .card {{ background: #fff; border: 1px solid #e3e6ea; border-radius: 10px; padding: 16px 18px; }}
  .card .n {{ font-size: 30px; font-weight: 700; }}
  .card .l {{ font-size: 12px; color: #666; margin-top: 4px; }}
  .charts {{ display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; margin-bottom: 24px; }}
  .panel {{ background: #fff; border: 1px solid #e3e6ea; border-radius: 10px; padding: 18px; }}
  .panel h2 {{ margin: 0 0 12px; font-size: 14px; color: #444; }}
  .controls {{ margin-bottom: 12px; display: flex; gap: 10px; flex-wrap: wrap; }}
  input, select {{ padding: 8px 10px; border: 1px solid #ccd0d5; border-radius: 8px; font-size: 14px; }}
  input {{ flex: 1; min-width: 200px; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; }}
  th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid #eef0f2; vertical-align: top; }}
  th {{ position: sticky; top: 0; background: #fafbfc; cursor: pointer; user-select: none; }}
  .pill {{ display: inline-block; padding: 2px 8px; border-radius: 20px; color: #fff; font-size: 11px; font-weight: 600; }}
  .move {{ color: #c62828; font-weight: 600; }}
  .keep {{ color: #999; }}
  td.subj {{ max-width: 300px; }}
  .reason {{ color: #777; }}
  a.unsub {{ display: inline-block; padding: 3px 9px; border: 1px solid #1565c0; border-radius: 6px;
            color: #1565c0; text-decoration: none; font-size: 11px; font-weight: 600; white-space: nowrap; }}
  a.unsub:hover {{ background: #1565c0; color: #fff; }}
  .oc {{ font-size: 10px; color: #2e7d32; margin-left: 4px; }}
  .note {{ font-size: 12px; color: #999; margin-top: 8px; }}
</style></head>
<body>
<header><h1>📬 mailscreen dashboard</h1><div class="src">source: {source} &middot; {total} emails screened</div></header>
<div class="wrap">
  <div style="background:#fff8e1; border:1px solid #ffe082; border-radius:10px; padding:12px 16px; margin-bottom:20px; font-size:14px;">
    📋 <b>This is a read-only snapshot</b> — charts and review only. To actually move
    mail or unsubscribe, run <code style="background:#fff3cd; padding:1px 5px; border-radius:4px;">python app.py</code>
    for the interactive app (checkboxes, bulk actions, group-by-sender).
  </div>
  <div class="cards">
    <div class="card"><div class="n">{total}</div><div class="l">emails screened</div></div>
    <div class="card"><div class="n" style="color:#2e7d32">{good_in_junk}</div><div class="l">good mail stuck in Junk</div></div>
    <div class="card"><div class="n" style="color:#ef6c00">{junk_in_inbox}</div><div class="l">spam/phishing in Inbox</div></div>
    <div class="card"><div class="n" style="color:#1565c0">{unsub_count}</div><div class="l">can unsubscribe</div></div>
  </div>
  <div class="charts">
    <div class="panel"><h2>Category by current folder</h2><canvas id="bar"></canvas></div>
    <div class="panel"><h2>Overall mix</h2><canvas id="donut"></canvas></div>
  </div>
  <div class="panel">
    <h2>Messages</h2>
    <div class="controls">
      <input id="search" placeholder="Search sender, subject, reason…">
      <select id="catf"><option value="">All categories</option></select>
      <select id="actf"><option value="">All actions</option><option value="MOVE">Misfiled only</option><option value="keep">Correctly filed</option></select>
      <select id="unsubf"><option value="">Unsubscribe: any</option><option value="any">Can unsubscribe</option><option value="one-click">One-click only</option></select>
    </div>
    <table id="tbl"><thead><tr>
      <th data-k="action">Action</th><th data-k="category">Category</th><th data-k="confidence">Conf</th>
      <th data-k="unsubscribe">Unsub</th><th data-k="sender_name">From</th><th data-k="subject">Subject</th>
      <th data-k="received">Received</th><th data-k="reason">Why</th>
    </tr></thead><tbody></tbody></table>
    <div class="note">⚠ Unsubscribe links are shown for promotional & spam only — never for phishing.
       Unsubscribing from outright spam can confirm your address is active; prefer moving those to Junk.</div>
  </div>
</div>
<script>
const D = {data_json};
const colorByCat = Object.fromEntries(D.categories.map((c,i)=>[c, D.colors[i]]));

new Chart(document.getElementById('bar'), {{
  type: 'bar',
  data: {{ labels: D.categories, datasets: [
    {{ label: 'Inbox', data: D.inbox, backgroundColor: '#90a4ae' }},
    {{ label: 'Junk', data: D.junk, backgroundColor: '#cfd8dc' }} ]}},
  options: {{ scales: {{ x: {{ stacked: true }}, y: {{ stacked: true }} }} }}
}});
new Chart(document.getElementById('donut'), {{
  type: 'doughnut',
  data: {{ labels: D.categories, datasets: [{{ data: D.donut, backgroundColor: D.colors }}] }}
}});

const catf = document.getElementById('catf');
D.categories.forEach(c => catf.add(new Option(c, c)));

let sortK = 'action', sortDir = 1;
const tb = document.querySelector('#tbl tbody');
function esc(s){{ return (s||'').replace(/[&<>"]/g, m=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[m])); }}
function unsubCell(r) {{
  if (r.category === 'phishing' || !r.unsubscribe) return '<span class="keep">—</span>';
  if (r.unsub_url) {{
    const oc = r.unsubscribe === 'one-click' ? '<span class="oc">1-click</span>' : '';
    return `<a class="unsub" href="${{esc(r.unsub_url)}}" target="_blank" rel="noopener">unsubscribe</a>${{oc}}`;
  }}
  return '<span class="keep">via email</span>';
}}
function render() {{
  const q = document.getElementById('search').value.toLowerCase();
  const cf = catf.value, af = document.getElementById('actf').value, uf = document.getElementById('unsubf').value;
  let rows = D.rows.filter(r =>
    (!cf || r.category===cf) &&
    (!af || r.action.startsWith(af)) &&
    (!uf || (uf==='any' ? !!r.unsubscribe : r.unsubscribe===uf)) &&
    (!q || (r.sender_name+r.sender_addr+r.subject+r.reason).toLowerCase().includes(q)));
  rows.sort((a,b)=> (a[sortK]>b[sortK]?1:-1)*sortDir);
  tb.innerHTML = rows.map(r => {{
    const mv = r.action.startsWith('MOVE');
    return `<tr>
      <td class="${{mv?'move':'keep'}}">${{mv?esc(r.action):'keep'}}</td>
      <td><span class="pill" style="background:${{colorByCat[r.category]}}">${{r.category.replace('legit_','')}}</span></td>
      <td>${{esc(r.confidence)}}</td>
      <td>${{unsubCell(r)}}</td>
      <td>${{esc(r.sender_name)||esc(r.sender_addr)}}</td>
      <td class="subj">${{esc(r.subject)}}</td>
      <td>${{esc((r.received||'').slice(0,10))}}</td>
      <td class="reason">${{esc(r.reason)}}</td></tr>`;
  }}).join('');
}}
document.querySelectorAll('#tbl th').forEach(th => th.onclick = () => {{
  const k = th.dataset.k; sortDir = (k===sortK)? -sortDir : 1; sortK = k; render();
}});
['search','catf','actf','unsubf'].forEach(id => document.getElementById(id).oninput = render);
render();
</script>
</body></html>"""


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else _latest_csv()
    out = build_dashboard(src)
    print(f"Dashboard: {out}")
    webbrowser.open("file://" + os.path.abspath(out))

#!/usr/bin/env python3
"""Build docs/index.html from data/alerts_all.json and push new alerts to ntfy.

Env: NTFY_TOPIC (optional; no push when unset), PAGE_URL (link in the push).
"""
import datetime as dt, html, json, os, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")


def load(name, default):
    p = os.path.join(DATA, name)
    return json.load(open(p)) if os.path.exists(p) else default


def money(v):
    if not v:
        return "–"
    return f"${v/1e9:.2f}B" if v >= 1e9 else f"${v/1e6:.1f}M"


def fdate(s):
    if not s or s == "Immediately":
        return s or "–"
    try:
        return dt.date.fromisoformat(s[:10]).strftime("%b %-d, %Y")
    except ValueError:
        return s


def build_page(alerts, run):
    rows = sorted(alerts, key=lambda x: (x.get("found_at") or "", x.get("signed_date") or "", x.get("amount") or 0), reverse=True)
    low = sum(1 for a in rows if a.get("under_15"))
    e = html.escape
    trs = []
    for a in rows:
        flag = '<span class="flag" title="Stock under $15">🚩</span>' if a.get("under_15") else ""
        chk = '<span class="chk" title="Matched only through the parent-company field; check it">check match</span>' if a.get("match_check") else ""
        link = a.get("link") or ""
        name = f'<a href="{e(link)}" target="_blank" rel="noopener">{e(a.get("company") or "–")}</a>' if link.startswith("https://") else e(a.get("company") or "–")
        sub = e(a.get("public_name") or "")
        price = f"${a['share_price']:.2f}" if a.get("share_price") else "–"
        desc = e((a.get("description") or "").capitalize())
        trs.append(
            f'<tr class="{"low" if a.get("under_15") else ""}">'
            f'<td class="fl">{flag}</td><td class="co">{name}<div class="sub">{sub} {chk}</div><details><summary>Details</summary><p>{desc}</p>'
            f'<p>Award ID {e(a.get("award_id") or "")} · {e(a.get("sub_agency") or "")} · Performance {fdate(a.get("start_date"))} to {fdate(a.get("end_date"))}</p></details></td>'
            f'<td class="n" data-v="{a.get("share_price") or 0}">{price}</td><td data-v="{e(a.get("signed_date") or "")}">{fdate(a.get("signed_date"))}</td><td class="n" data-v="{a.get("amount") or 0}">{money(a.get("amount"))}</td>'
            f'<td class="tk">{e(a.get("ticker") or "–")}</td><td>{e(a.get("agency") or "–")}</td>'
            f'<td class="n">{money(a.get("market_cap"))}</td><td>{fdate(a.get("effective"))}</td></tr>')
    ran = run.get("ran_at", "")
    try:
        ran = dt.datetime.fromisoformat(ran).astimezone(dt.timezone(dt.timedelta(hours=8))).strftime("%b %-d, %H:%M")
    except ValueError:
        pass
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Awards">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="theme-color" content="#111">
<link rel="apple-touch-icon" href="icon.png">
<title>Contract award alerts</title>
<style>
:root{{--bg:#fff;--fg:#111;--mut:#666;--line:#e5e5e5;--card:#f6f6f6;--red:#c62828;--amb:#a15c00}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111;--fg:#eee;--mut:#9a9a9a;--line:#2a2a2a;--card:#1b1b1b;--red:#ef5350;--amb:#ffb74d}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom)}}
header{{padding:16px}}h1{{font-size:22px;margin:0 0 4px}}.meta{{color:var(--mut);font-size:13px;margin:0}}
.bar{{display:flex;gap:16px;padding:0 16px 12px;font-size:14px;flex-wrap:wrap}}.bar label{{display:flex;gap:6px;align-items:center}}
.wrap{{overflow-x:auto;-webkit-overflow-scrolling:touch;border-top:1px solid var(--line)}}
table{{border-collapse:collapse;min-width:900px;width:100%;font-variant-numeric:tabular-nums}}
th{{text-align:left;font-size:12px;color:var(--mut);font-weight:600;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;background:var(--bg);position:sticky;top:0}}
td{{padding:10px;border-bottom:1px solid var(--line);vertical-align:top;white-space:nowrap}}
td.n,th.n{{text-align:right;white-space:nowrap}}
td.fl,th.fl{{position:sticky;left:0;z-index:1;background:var(--bg);width:30px;min-width:30px;padding:10px 2px 10px 8px;text-align:center}}
td.co,th.co{{position:sticky;left:30px;background:var(--bg);min-width:150px;max-width:170px;white-space:normal;box-shadow:1px 0 0 var(--line)}}
td.co a{{color:var(--fg);font-weight:600;text-decoration:none}}.sub{{color:var(--mut);font-size:12px}}
.tk{{font-weight:700}}.flag{{font-size:14px}}
.chk{{color:var(--amb)}}details{{font-size:12px;color:var(--mut);margin-top:4px}}details p{{margin:4px 0}}
th.s{{cursor:pointer;color:var(--fg);text-decoration:underline dotted;-webkit-tap-highlight-color:transparent}}th.s i{{font-style:normal;margin-left:3px}}
.empty{{padding:16px;color:var(--mut)}}footer{{padding:16px;color:var(--mut);font-size:12px}}
</style></head><body>
<header><h1>Contract award alerts</h1>
<p class="meta">{len(rows)} alerts · {low} under $15 a share · last check {e(ran)} (China time)</p></header>
<div class="bar"><label><input type="checkbox" id="low"> Only under $15</label><label><input type="checkbox" id="fut"> Only future start</label></div>
<div class="wrap"><table><thead><tr><th class="fl" title="Under $15">🚩</th><th class="co">Company</th><th class="n s" data-c="2" data-t="n">Price<i></i></th><th class="s" data-c="3" data-t="s">Signed<i></i></th><th class="n s" data-c="4" data-t="n">Award<i></i></th><th>Ticker</th><th>Agency</th><th class="n">Market cap</th><th>Takes effect</th></tr></thead>
<tbody id="rows">{''.join(trs) or '<tr><td class="empty" colspan="9">No alerts yet.</td></tr>'}</tbody></table></div>
<footer>Public companies worth under $10B winning new federal contracts of $30M or more, from USAspending.gov. Price and market cap are as of when each alert was found. Defense contracts appear on USAspending about 90 days after signing. "Check match" means the stock was linked only through USAspending's parent-company field and the names differ.</footer>
<script>
var low=document.getElementById('low'),fut=document.getElementById('fut');
function f(){{var rs=document.querySelectorAll('#rows tr');for(var i=0;i<rs.length;i++){{var r=rs[i],c=r.cells;if(c.length<9)continue;
var h=(low.checked&&!r.classList.contains('low'))||(fut.checked&&c[8].textContent==='Immediately');r.style.display=h?'none':'';}}}}
low.onchange=f;fut.onchange=f;
var ths=document.querySelectorAll('th.s'),cur=null,dir=-1;
for(var j=0;j<ths.length;j++){{ths[j].onclick=function(){{var th=this,c=+th.getAttribute('data-c'),num=th.getAttribute('data-t')==='n';
dir=(cur===th)?-dir:-1;cur=th;for(var k=0;k<ths.length;k++)ths[k].querySelector('i').textContent='';th.querySelector('i').textContent=dir<0?'▼':'▲';
var tb=document.getElementById('rows'),rs=Array.prototype.slice.call(tb.rows).filter(function(r){{return r.cells.length>=9;}});
rs.sort(function(a,b){{var x=a.cells[c].getAttribute('data-v'),y=b.cells[c].getAttribute('data-v');if(num){{x=+x;y=+y;}}return x<y?-dir:x>y?dir:0;}});
for(var m=0;m<rs.length;m++)tb.appendChild(rs[m]);}};}}
</script></body></html>"""


def push(new, page_url):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic or not new:
        return
    new = sorted(new, key=lambda a: (not a.get("under_15"), -(a.get("amount") or 0)))
    lines = []
    for a in new:
        s = f"{a.get('ticker')} {a.get('company')} - {money(a.get('amount'))}, takes effect {fdate(a.get('effective'))}"
        if a.get("under_15"):
            s = f"🚩 UNDER $15 (${a['share_price']:.2f}) " + s
        lines.append(s)
    nlow = sum(1 for a in new if a.get("under_15"))
    title = f"{len(new)} new contract alert{'s' if len(new) != 1 else ''}" + (f", {nlow} under $15" if nlow else "")
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", "\n".join(lines).encode("utf-8"), {
        "Title": title.encode("utf-8").decode("latin-1", "ignore"),
        "Priority": "high" if nlow else "default",
        "Tags": "moneybag",
        "Click": page_url or "",
    })
    urllib.request.urlopen(req, timeout=30).read()


if __name__ == "__main__":
    alerts = load("alerts_all.json", [])
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    open(os.path.join(ROOT, "docs", "index.html"), "w").write(build_page(alerts, load("last_run.json", {})))
    page = os.environ.get("PAGE_URL", "")
    test_flag = os.path.join(DATA, "send_test_push")
    if os.path.exists(test_flag) and os.environ.get("NTFY_TOPIC"):
        urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{os.environ['NTFY_TOPIC']}",
            "GitHub can reach your phone. Daily alerts arrive here around 7:45 AM. Tap to open the alerts page.".encode(),
            {"Title": "Test from GitHub: contract alerts are connected", "Tags": "moneybag", "Click": page}), timeout=30).read()
        os.remove(test_flag)
        print("test push sent")
    new = load("new_alerts.json", [])
    push(new, page)
    # Once per China-time day, say "no new alerts" so silence never means "broken".
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date().isoformat()
    hb_path = os.path.join(DATA, "last_daily_ping.txt")
    last = open(hb_path).read().strip() if os.path.exists(hb_path) else ""
    if new:
        open(hb_path, "w").write(today)
    elif last != today and os.environ.get("NTFY_TOPIC"):
        urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{os.environ['NTFY_TOPIC']}",
            f"Checked USAspending: no new $30M+ contracts for public companies under $10B. {len(alerts)} alerts stored.".encode(),
            {"Title": "No new contract alerts today", "Priority": "low", "Tags": "white_check_mark", "Click": page}), timeout=30).read()
        open(hb_path, "w").write(today)
        print("daily no-alert ping sent")
    print("page built,", len(alerts), "alerts")

#!/usr/bin/env python3
"""Daily check: new federal contracts >= $30M won by public companies with market cap < $10B.

Sources (all free, no keys):
  - USAspending API (new awards only)
  - SEC company_tickers.json (name -> ticker/CIK) and XBRL shares outstanding
  - Yahoo Finance chart endpoint (unofficial) for the share price

Writes, next to this script:
  seen.json        award ids already processed (so each award alerts once)
  new_alerts.json  alerts found in this run that were not seen before
  last_run.json    summary of the run
Usage: python3 -I check_awards.py [--days 30] [--reset]
"""
import json, re, sys, time, datetime as dt, urllib.request, urllib.error, os

HERE = os.environ.get("ALERT_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))
MIN_AMOUNT = 30_000_000
MAX_CAP = 10_000_000_000
LOW_PRICE = 15.0
UA = "contract-alerts/1.0 research-script admin@example.com"
SUFFIXES = {"INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LLC", "L", "P",
            "LP", "LTD", "LIMITED", "PLC", "HOLDINGS", "HOLDING", "GROUP", "THE", "NV", "SA", "AG"}


def http(url, data=None, headers=None, tries=3):
    h = {"User-Agent": UA}
    h.update(headers or {})
    body = json.dumps(data).encode() if data is not None else None
    if body:
        h["Content-Type"] = "application/json"
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, body, h), timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # network hiccup
            err = e
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def norm(name):
    s = (name or "").upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    toks = [t for t in s.split() if t not in SUFFIXES]
    return " ".join(toks)


def fetch_awards(days):
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    out, page = [], 1
    while True:
        d = http("https://api.usaspending.gov/api/v2/search/spending_by_award/", {
            "filters": {
                "award_type_codes": ["A", "B", "C", "D"],
                "time_period": [{"start_date": str(start), "end_date": str(end), "date_type": "new_awards_only"}],
                "award_amounts": [{"lower_bound": MIN_AMOUNT}],
            },
            "fields": ["Award ID", "Recipient Name", "Award Amount", "Start Date", "End Date",
                       "Awarding Agency", "Awarding Sub Agency", "Base Obligation Date", "Description",
                       "recipient_id"],
            "sort": "Award Amount", "order": "desc", "limit": 100, "page": page})
        out += d.get("results", [])
        if not d.get("page_metadata", {}).get("hasNext"):
            return out
        page += 1


def award_detail(gid):
    d = http(f"https://api.usaspending.gov/api/v2/awards/{gid}/") or {}
    r = d.get("recipient") or {}
    return {
        "parent": r.get("parent_recipient_name"),
        "small_business": "Small Business" in (r.get("business_categories") or []),
        "ceiling": d.get("base_and_all_options_value"),
    }


def sec_index():
    d = http("https://www.sec.gov/files/company_tickers.json")
    idx = {}
    for v in d.values():
        k = norm(v["title"])
        # keep the first (SEC lists the primary ticker first)
        idx.setdefault(k, {"ticker": v["ticker"], "cik": v["cik_str"], "sec_name": v["title"]})
    return idx


def shares_outstanding(cik):
    """Latest shares outstanding from SEC XBRL facts (sums share classes in one filing)."""
    d = http(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    if not d:
        return None
    facts = d.get("facts", {})
    for ns, concept in (("dei", "EntityCommonStockSharesOutstanding"),
                        ("us-gaap", "CommonStockSharesOutstanding"),
                        ("us-gaap", "WeightedAverageNumberOfSharesOutstandingBasic")):
        vals = facts.get(ns, {}).get(concept, {}).get("units", {}).get("shares", [])
        if not vals:
            continue
        latest = max(vals, key=lambda x: (x.get("filed", ""), x.get("end", "")))
        same = [v for v in vals if v.get("accn") == latest.get("accn") and v.get("end") == latest.get("end")]
        if ns == "dei":
            return sum(v["val"] for v in same)
        return latest["val"]
    return None


def price(ticker):
    t = ticker.replace(".", "-")
    try:
        d = http(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1d&interval=1d",
                 headers={"User-Agent": "Mozilla/5.0"})
        m = d["chart"]["result"][0]["meta"]
        return m.get("regularMarketPrice"), m.get("fullExchangeName")
    except Exception:
        return None, None


def render_md(alerts, path):
    """Phone-friendly list of every stored alert, newest first."""
    def money(v):
        if not v: return "-"
        return f"${v/1e9:.2f}B" if v >= 1e9 else f"${v/1e6:.1f}M"
    rows = sorted(alerts, key=lambda x: (x.get("found_at") or "", x.get("signed_date") or ""), reverse=True)
    low = [a for a in rows if a.get("under_15")]
    out = ["# Contract award alerts", "",
           f"Updated {dt.datetime.now(dt.timezone.utc).strftime('%b %d, %Y %H:%M UTC')}. "
           f"{len(rows)} alerts stored, {len(low)} flagged under $15 a share.", "",
           "Public companies worth under $10B winning new federal contracts of $30M or more (USAspending.gov). "
           "Price and market cap are as of when each alert was found.", ""]
    out += ["| Company | Price | Signed | Award | Ticker | Agency | Market cap | Takes effect |",
            "|---|---|---|---|---|---|---|---|"]
    cell = lambda v: str(v if v not in (None, "") else "-").replace("|", "/")
    for a in rows:
        name = f"[{cell(a.get('company'))}]({a.get('link')})"
        if a.get("under_15"):
            name = "🚩 " + name
        if a.get("match_check"):
            name += " ⚠️"
        price = f"${a['share_price']:.2f}" if a.get("share_price") else "-"
        out.append("| " + " | ".join([name, price, cell(a.get("signed_date")), money(a.get("amount")),
                                       cell(a.get("ticker")), cell(a.get("agency")), money(a.get("market_cap")),
                                       cell(a.get("effective"))]) + " |")
    out += ["", "🚩 = stock under $15 a share. ⚠️ = matched only through USAspending's parent-company field and the names differ, so check it. Tap a company for the full USAspending record."]
    open(path, "w").write("\n".join(out))


def main():
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 30
    seen_path = os.path.join(HERE, "seen.json")
    seen = {} if "--reset" in sys.argv or not os.path.exists(seen_path) else json.load(open(seen_path))
    today = dt.date.today()

    awards = fetch_awards(days)
    idx = sec_index()
    new_alerts, checked = [], 0
    for a in awards:
        gid = a["generated_internal_id"]
        if gid in seen:
            continue
        checked += 1
        det = award_detail(gid)
        match, matched_on = None, None
        for label, nm in (("recipient", a["Recipient Name"]), ("parent company", det["parent"])):
            if nm and norm(nm) in idx:
                match, matched_on = idx[norm(nm)], label
                break
        seen[gid] = {"public": bool(match), "at": str(today)}
        if not match:
            continue
        px, exch = price(match["ticker"])
        sh = shares_outstanding(match["cik"])
        cap = px * sh if px and sh else None
        if cap is None:
            seen[gid]["skipped"] = "market cap unknown"
            continue
        if cap >= MAX_CAP:
            seen[gid]["skipped"] = "market cap over $10B"
            continue
        check_match = matched_on == "parent company" and not (set(norm(a["Recipient Name"]).split()) & set(norm(match["sec_name"]).split()))
        start = a.get("Start Date")
        effective = "Immediately" if not start or start <= max(str(today), a.get("Base Obligation Date") or "") else start
        new_alerts.append({
            "award_id": a["Award ID"],
            "doc_id": re.sub(r"[^A-Za-z0-9_\-.~:@+]", "_", gid)[:120],
            "company": a["Recipient Name"],
            "parent_company": det["parent"],
            "public_name": match["sec_name"],
            "ticker": match["ticker"],
            "exchange": exch,
            "matched_on": matched_on,
            "match_check": check_match,
            "amount": a["Award Amount"],
            "ceiling": det["ceiling"],
            "agency": a.get("Awarding Agency"),
            "sub_agency": a.get("Awarding Sub Agency"),
            "signed_date": a.get("Base Obligation Date"),
            "start_date": start,
            "end_date": a.get("End Date"),
            "effective": effective,
            "description": (a.get("Description") or "")[:400],
            "share_price": round(px, 2) if px else None,
            "market_cap": round(cap) if cap else None,
            "under_15": bool(px and px < LOW_PRICE),
            "sba_small_business": det["small_business"],
            "link": f"https://www.usaspending.gov/award/{gid}",
            "found_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        time.sleep(0.2)

    json.dump(seen, open(seen_path, "w"))
    all_path = os.path.join(HERE, "alerts_all.json")
    all_alerts = json.load(open(all_path)) if os.path.exists(all_path) else []
    known = {x["doc_id"] for x in all_alerts}
    all_alerts += [x for x in new_alerts if x["doc_id"] not in known]
    json.dump(all_alerts, open(all_path, "w"))
    render_md(all_alerts, os.path.join(HERE, "alerts.md"))
    json.dump(new_alerts, open(os.path.join(HERE, "new_alerts.json"), "w"), indent=1)
    summary = {"ran_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "awards_30m_plus": len(awards), "newly_checked": checked, "new_alerts": len(new_alerts),
               "under_15_alerts": sum(x["under_15"] for x in new_alerts)}
    json.dump(summary, open(os.path.join(HERE, "last_run.json"), "w"))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

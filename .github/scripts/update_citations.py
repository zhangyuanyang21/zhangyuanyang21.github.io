#!/usr/bin/env python3
"""Fetch per-paper citation counts from the Google Scholar profile and write
_data/citations.json, keyed by the exact titles used in _data/publications.yml.

- Papers are matched by `scholar_id` (if set in publications.yml), otherwise by title
  (exact after normalising, then fuzzy), so small title differences still match.
- If Google Scholar blocks the request or returns nothing, the old file is kept as-is.
- A count is never lowered to "missing": if a paper disappears from the page, its last value stays.
"""
import datetime, difflib, html, json, os, re, sys, time, urllib.request

import yaml

SCHOLAR_USER = os.environ.get("SCHOLAR_USER", "UjeMnyMAAAAJ")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PUBS = os.path.join(ROOT, "_data", "publications.yml")
OUT = os.path.join(ROOT, "_data", "citations.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def fetch_profile():
    rows, start = [], 0
    while True:
        url = (f"https://scholar.google.com/citations?user={SCHOLAR_USER}"
               f"&hl=en&cstart={start}&pagesize=100&sortby=pubdate")
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=30) as r:
            page = r.read().decode("utf-8", "replace")
        found = re.findall(r'<tr class="gsc_a_tr">(.*?)</tr>', page, re.S)
        for row in found:
            title = re.search(r'class="gsc_a_at">(.*?)</a>', row, re.S)
            pid = re.search(r"citation_for_view=([^\"&]+)", row)
            cites = re.search(r'class="gsc_a_ac gs_ibl"[^>]*>([^<]*)<', row)
            curl = re.search(r'href="([^"]*cites=[^"]*)" class="gsc_a_ac', row)
            if not title:
                continue
            n = (cites.group(1).strip() if cites else "") or "0"
            rows.append({
                "title": html.unescape(re.sub("<.*?>", "", title.group(1))).strip(),
                "id": pid.group(1) if pid else "",
                "cites": int(n) if n.isdigit() else 0,
                "url": html.unescape(curl.group(1)) if curl else "",
            })
        if len(found) < 100:
            break
        start += 100
        time.sleep(3)
    return rows


def main():
    with open(PUBS, encoding="utf-8") as f:
        pubs = (yaml.safe_load(f) or {}).get("main", []) or []

    try:
        rows = fetch_profile()
    except Exception as e:  # blocked, captcha, network error ...
        print(f"::warning::Could not fetch Google Scholar ({e}); keeping old citations.json")
        return 0
    if not rows:
        print("::warning::Google Scholar returned no papers (probably a captcha); keeping old citations.json")
        return 0

    old = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f).get("papers", {})

    by_id = {r["id"]: r for r in rows}
    by_norm = {norm(r["title"]): r for r in rows}
    papers = {}
    for p in pubs:
        title = str(p.get("title", "")).strip()
        if not title:
            continue
        hit = by_id.get(str(p.get("scholar_id") or "").strip())
        if not hit:
            hit = by_norm.get(norm(title))
        if not hit:
            best = difflib.get_close_matches(norm(title), list(by_norm), n=1, cutoff=0.85)
            hit = by_norm[best[0]] if best else None
        if hit:
            papers[title] = {"cites": hit["cites"], "url": hit["url"], "scholar_title": hit["title"], "scholar_id": hit["id"]}
            print(f"{hit['cites']:>5}  {title[:80]}")
        elif title in old:
            papers[title] = old[title]
            print(f"  (kept old) {title[:80]}")
        else:
            print(f"  (not on Scholar yet) {title[:80]}")

    data = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
        "total": sum(r["cites"] for r in rows),
        "papers": papers,
    }
    if old == papers:
        print("No citation changes.")
        return 0
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

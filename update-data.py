#!/usr/bin/env python3
"""Regenerate data.js from the Ministry of Justice Laws & Regulations Database.

The website searches this bundled snapshot locally in the browser; it never
sends the user's query to Google or any other online search service.
Run this script when the laws change, then commit the regenerated data.js.
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import urllib.request

LAWS = [
    ("公司法", "J0080001"),
    ("票據法", "G0380028"),
    ("海商法", "K0070002"),
    ("保險法", "G0390002"),
    ("證券交易法", "G0400001"),
    ("商業登記法", "J0080004"),
    ("有限合夥法", "J0080051"),
    ("商業團體法", "D0050100"),
    ("動產擔保交易法", "G0380024"),
    ("民法", "B0000001"),
]

HEADING_RE = re.compile(r'<div class="h3 char-(\d)">(.*?)</div>', re.S)
ROW_RE = re.compile(
    r'<div class="col-no">\s*<a href="LawSingle\.aspx\?pcode=[A-Z]\d+&(?:amp;)?flno=([0-9]+(?:-[0-9]+)?)"[^>]*>.*?</a></div>'
    r'<div class="col-data"><div class="law-article">(.*?)</div>\s*</div></div>',
    re.S,
)
LINE_RE = re.compile(r'<div class="line-[^"]*">(.*?)</div>', re.S)
TAG_RE = re.compile(r"<[^>]+>")


def clean(fragment):
    text = TAG_RE.sub("", fragment)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def fetch(pcode, cache_dir):
    if cache_dir:
        path = os.path.join(cache_dir, pcode + ".html")
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="ignore") as fh:
                return fh.read()
    url = f"https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={pcode}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse(name, pcode, page):
    title = re.search(r"<title>\s*(.*?)-全國法規資料庫\s*</title>", page, re.S)
    if not title or clean(title.group(1)) != name:
        raise ValueError(f"{pcode}: expected {name}, got {title.group(1) if title else None!r}")
    date_m = re.search(r"(?:修正日期|公布日期)：</th>\s*<td>\s*民國\s*([0-9]+)\s*年\s*([0-9]+)\s*月\s*([0-9]+)\s*日", page)
    amended = None
    if date_m:
        y, m, d = (int(x) for x in date_m.groups())
        amended = f"民國{y}年{m}月{d}日"

    start = page.find('class="law-reg-content"')
    if start < 0:
        raise ValueError(f"{pcode}: law content not found")
    body = page[start:]

    # Walk headings and article rows in document order.
    events = []
    for m in HEADING_RE.finditer(body):
        events.append((m.start(), "heading", int(m.group(1)), clean(m.group(2))))
    for m in ROW_RE.finditer(body):
        events.append((m.start(), "article", m.group(1), m.group(2)))
    events.sort(key=lambda e: e[0])

    stack = {}
    articles = []
    seen = set()
    for _, kind, key, value in events:
        if kind == "heading":
            stack = {lvl: txt for lvl, txt in stack.items() if lvl < key}
            stack[key] = value
        else:
            if key in seen:
                raise ValueError(f"{pcode}: duplicate article {key}")
            seen.add(key)
            paras = [clean(p) for p in LINE_RE.findall(value)]
            paras = [p for p in paras if p]
            if not paras:
                paras = [clean(value)] if clean(value) else ["（無條文內容）"]
            chapter = " › ".join(stack[lvl] for lvl in sorted(stack))
            articles.append([key, chapter, paras])
    if len(articles) < 10:
        raise ValueError(f"{pcode}: only {len(articles)} articles parsed")
    return {"name": name, "pcode": pcode, "amended": amended, "articles": articles}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", help="reuse previously downloaded LawAll HTML files")
    ap.add_argument("--date", default=datetime.date.today().isoformat(),
                    help="snapshot date written into data.js (YYYY-MM-DD)")
    args = ap.parse_args()

    laws = []
    for name, pcode in LAWS:
        law = parse(name, pcode, fetch(pcode, args.cache_dir))
        print(f"{name} ({pcode}): {len(law['articles'])} articles, {law['amended']}")
        laws.append(law)

    data = {
        "updated": args.date,
        "source": "法務部全國法規資料庫（law.moj.gov.tw）",
        "sourceUrl": "https://law.moj.gov.tw/",
        "laws": laws,
    }
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data.js")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("// Bundled law snapshot for local, in-browser search. Regenerate with tools/update-data.py.\n")
        fh.write("window.LAW_DATA = ")
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write(";\n")
    total = sum(len(l["articles"]) for l in laws)
    print(f"Wrote {out}: {len(laws)} laws, {total} articles, snapshot {args.date}")


if __name__ == "__main__":
    sys.exit(main())

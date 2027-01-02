#!/usr/bin/env python3
"""Past prices from the World Bank's Remittance Prices Worldwide survey. Standard library only.

Licence: Creative Commons Attribution 4.0 (https://datacatalog.worldbank.org/search/dataset/0037898).
The survey is quarterly and published months later, so these are dated benchmarks: they are never a current price,
never ranked and never used to work out a quote.

Writes benchmarks.json (an index by provider) and benchmark-XX.json (one file per sending country) to web/data and docs/data.
Run monthly: python scripts/build_benchmarks.py            (--file PATH uses a workbook you already have)
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRS = (ROOT / "web" / "data", ROOT / "docs" / "data")
CATALOG = "https://datacatalog.worldbank.org/search/dataset/0037898/remittance-prices-worldwide"
FILE_RE = re.compile(r"https://datacatalogfiles\.worldbank\.org/[\w./-]+/rpw_dataset_\w+\.xlsx")
AGENT = "SendRateBot/1.0 (+https://anysskc-commits.github.io/sendrate-global/)"
ATTRIBUTION = "The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org"
MAX_BYTES = 120_000_000
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
COLUMNS = {"period": "period", "source_code": "from", "destination_code": "to", "firm": "provider", "payment instrument": "payIn",
           "speed actual": "speed", "cc1 lcu amount": "amount", "cc1 lcu code": "currency", "cc1 lcu fee": "fee", "cc1 fx margin": "margin",
           "cc1 total cost %": "cost", "cc2 lcu amount": "amount2", "cc2 lcu fee": "fee2", "cc2 fx margin": "margin2",
           "cc2 total cost %": "cost2", "transparent": "transparent", "pickup method": "payOut", "date": "date"}

PAYOUT = {"cash": "cash_pickup", "bank account": "bank_deposit", "own/partner bank account": "bank_deposit", "mobile wallet": "mobile_wallet", "debit card": "card"}


def iso2_map():
    """ISO 3166 country codes, three letters to two."""
    return json.loads((ROOT / "config" / "iso3166.json").read_text(encoding="utf-8"))


def column(ref):
    n = 0
    for c in ref:
        if not c.isalpha():
            break
        n = n * 26 + ord(c) - 64
    return n - 1


def read_rows(path, sheet_prefix="Dataset (from"):
    """Stream one worksheet as lists of text values."""
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 1_500_000_000:
            raise ValueError("workbook is unexpectedly large")
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        sheets = {s.get("name"): rels[s.get(REL)] for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet")}
        target = next(t for n, t in sheets.items() if n.startswith(sheet_prefix))
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            with z.open("xl/sharedStrings.xml") as f:
                for _, el in ET.iterparse(f):
                    if el.tag == NS + "si":
                        strings.append("".join(t.text or "" for t in el.iter(NS + "t")))
                        el.clear()
        with z.open("xl/" + target.removeprefix("/xl/")) as f:
            parents = ET.iterparse(f, events=("start", "end"))
            data = None
            for event, el in parents:
                if event == "start":
                    data = el if el.tag == NS + "sheetData" else data
                    continue
                if el.tag != NS + "row":
                    continue
                row = []
                for c in el:
                    i, v = column(c.get("r")), c.find(NS + "v")
                    text = v.text if v is not None else "".join(t.text or "" for t in c.iter(NS + "t")) or None
                    if c.get("t") == "s" and text is not None:
                        text = strings[int(text)]
                    row += [None] * (i - len(row) + 1)
                    row[i] = text
                yield row
                data.clear()


def num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 4) if f == f and abs(f) < 1e12 else None


def survey_day(v):
    """Excel serial number or text such as 21/Aug/2025."""
    n = num(v)
    if n and 30000 < n < 80000:
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(n))).isoformat()
    try:
        return dt.datetime.strptime(str(v), "%d/%b/%Y").date().isoformat()
    except ValueError:
        return None


def parse(rows, iso2):
    """Services of the latest quarter: {sending country: [record]} and the quarter."""
    rows = iter(rows)
    head = [str(h or "").strip().lower() for h in next(rows)]
    at = {name: head.index(col) for col, name in COLUMNS.items()}       # a renamed column stops the build
    latest, found = "", []
    for r in rows:
        g = {k: (r[i] if i < len(r) else None) for k, i in at.items()}
        if not re.fullmatch(r"20\d\d_[1-4]Q", str(g["period"] or "")) or g["period"] < latest:
            continue
        if g["period"] > latest:
            latest, found = g["period"], []
        found.append(g)
    out, seen = {}, set()
    for g in found:
        frm, to, cost, day = iso2.get(g["from"]), iso2.get(g["to"]), num(g["cost"]), survey_day(g["date"])
        # Services that hide their exchange rate have no real total cost.
        if not frm or not to or cost is None or not day or str(g["transparent"]).lower() != "yes" or not g["provider"]:
            continue
        rec = {"provider": " ".join(str(g["provider"]).split())[:80], "to": to, "currency": g["currency"], "payIn": g["payIn"], "payOut": PAYOUT.get(str(g["payOut"]).lower()),
               "speed": g["speed"], "date": day, "small": [num(g["amount"]), num(g["fee"]), num(g["margin"]), cost],
               "large": [num(g["amount2"]), num(g["fee2"]), num(g["margin2"]), num(g["cost2"])] if num(g["cost2"]) is not None else None}
        key = json.dumps(rec, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.setdefault(frm, []).append(rec)
    for v in out.values():
        v.sort(key=lambda r: (r["to"], r["small"][3], r["provider"]))
    return out, latest


def slug(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def files(by_country, quarter, source, now):
    label = f"Q{quarter[5]} {quarter[:4]}"
    base = {"schema": 1, "survey": label, "sourceUrl": CATALOG, "licence": "CC BY 4.0", "attribution": ATTRIBUTION,
            "note": "Past prices from a quarterly survey, not current quotes. small and large are [amount sent, fee, exchange-rate margin %, total cost %] in the sending currency."}
    index = {}
    for cc, rows in by_country.items():
        for r in rows:
            index.setdefault(slug(r["provider"]), {"name": r["provider"], "from": set()})["from"].add(cc)
    out = {f"benchmark-{cc}.json": {**base, "country": cc, "services": rows} for cc, rows in sorted(by_country.items())}
    out["benchmarks.json"] = {**base, "file": source, "builtAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "countries": sorted(by_country),
                              "services": sum(map(len, by_country.values())), "routes": len({(c, r["to"]) for c, v in by_country.items() for r in v}),
                              "providers": {k: {"name": v["name"], "from": sorted(v["from"])} for k, v in sorted(index.items())}}
    return out


def get(url, limit):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as res:
        body = res.read(limit + 1)
    if len(body) > limit:
        raise ValueError("download is larger than expected")
    return body


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file")
    args = ap.parse_args(argv)
    page = html.unescape(get(CATALOG, 5_000_000).decode("utf-8", "replace"))
    if "Creative Commons Attribution 4.0" not in page:
        print("The catalogue page no longer shows the CC BY 4.0 licence. Nothing was changed.", file=sys.stderr)
        return 1
    found = sorted(set(FILE_RE.findall(page)))
    if not found:
        print("No workbook link on the catalogue page. Nothing was changed.", file=sys.stderr)
        return 1
    current = DIRS[0] / "benchmarks.json"
    if not args.file and current.exists() and json.loads(current.read_text(encoding="utf-8")).get("file") == found[-1]:
        print("Already up to date.")
        return 0
    with tempfile.NamedTemporaryFile(suffix=".xlsx") as tmp:
        if not args.file:
            tmp.write(get(found[-1], MAX_BYTES))
            tmp.flush()
        by_country, quarter = parse(read_rows(args.file or tmp.name), iso2_map())
    total = sum(map(len, by_country.values()))
    if total < 2000:
        print(f"Only {total} services found. Nothing was changed.", file=sys.stderr)
        return 1
    made = files(by_country, quarter, found[-1], dt.datetime.now(dt.timezone.utc))
    for d in DIRS:
        for old in d.glob("benchmark-??.json"):
            if old.name not in made:
                old.unlink()
        for name, data in made.items():
            (d / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{quarter}: {total} services, {len(by_country)} sending countries")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Daily Market Feed Generator for GoldHalalTracker (Zero external dependencies).
Fetches:
  - Live gold spot (XAU/USD) from api.gold-api.com (keyless)
  - 6-month gold historical series from Yahoo Finance (GC=F)
  - Live daily quotes for SPUS Top 10, SPWO Top 10, and Saudi Tadawul Top 10
  - Preserves curated global bank recommendations (updatable via JSON or overrides)

Outputs: daily-feed/data/market_feed.json
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; GoldHalalTrackerFeed/1.1)"
GOLD_SPOT_URL = "https://api.gold-api.com/price/XAU"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range}&interval=1d"
FX_USD_TO_SAR = 3.75
TIMEOUT = 12

SPUS_META = [
    ("AAPL", "آبل", "Apple Inc.", "التقنية", 13.80, "AAPL"),
    ("MSFT", "مايكروسوفت", "Microsoft Corp.", "التقنية", 9.47, "MSFT"),
    ("NVDA", "إنفيديا", "NVIDIA Corp.", "أشباه الموصلات", 9.41, "NVDA"),
    ("AVGO", "برودكوم", "Broadcom Inc.", "أشباه الموصلات", 5.30, "AVGO"),
    ("GOOGL", "ألفابت (جوجل)", "Alphabet Inc. Class A", "الاتصالات", 4.72, "GOOGL"),
    ("TSLA", "تسلا", "Tesla Inc.", "السيارات الكهربائية", 3.08, "TSLA"),
    ("LLY", "إيلي ليلي", "Eli Lilly and Co.", "الرعاية الصحية", 2.95, "LLY"),
    ("MU", "ميكرون تكنولوجي", "Micron Technology Inc.", "أشباه الموصلات", 2.41, "MU"),
    ("AMD", "إيه إم دي", "Advanced Micro Devices", "أشباه الموصلات", 2.20, "AMD"),
    ("XOM", "إكسون موبيل", "ExxonMobil Corp.", "الطاقة", 1.82, "XOM"),
]

SPWO_META = [
    ("TSM", "تايوان لأشباه الموصلات", "TSMC ADR", "أشباه الموصلات", 12.33, "TSM"),
    ("BABA", "علي بابا", "Alibaba Group ADR", "التجارة الإلكترونية", 3.72, "BABA"),
    ("005930.KS", "سامسونج للإلكترونيات", "Samsung Electronics", "التقنية", 3.21, "005930.KS"),
    ("2454.TW", "ميديا تك", "MediaTek Inc.", "أشباه الموصلات", 3.09, "2454.TW"),
    ("ASML", "إيه إس إم إل", "ASML Holding N.V.", "معدات الرقائق", 2.75, "ASML"),
    ("000660.KS", "إس كيه هاينكس", "SK hynix Inc.", "الذاكرة والرقائق", 2.72, "000660.KS"),
    ("RHHBY", "روش القابضة", "Roche Holding AG", "الرعاية الصحية", 1.76, "RHHBY"),
    ("AZN", "أسترازينيكا", "AstraZeneca PLC", "الأدوية", 1.47, "AZN"),
    ("NVS", "نوفارتس", "Novartis AG", "الأدوية", 1.45, "NVS"),
    ("NSRGY", "نستله", "Nestlé S.A.", "السلع الاستهلاكية", 1.37, "NSRGY"),
]

SAUDI_META = [
    ("2222.SR", "أرامكو السعودية", "Saudi Aramco", "الطاقة", 15.80, "2222.SR"),
    ("1120.SR", "مصرف الراجحي", "Al Rajhi Bank", "المصارف الإسلامية", 14.90, "1120.SR"),
    ("1211.SR", "معادن", "Ma'aden", "التعدين والمعادن", 7.60, "1211.SR"),
    ("7010.SR", "STC الاتصالات السعودية", "stc Group", "الاتصالات", 6.80, "7010.SR"),
    ("2082.SR", "أكوا باور", "ACWA Power", "المرافق والطاقة", 6.20, "2082.SR"),
    ("1150.SR", "مصرف الإنماء", "Alinma Bank", "المصارف الإسلامية", 5.40, "1150.SR"),
    ("2010.SR", "سابك", "SABIC", "البتروكيماويات", 5.10, "2010.SR"),
    ("4013.SR", "مجموعة د. سليمان الحبيب", "Dr. Sulaiman Al Habib", "الرعاية الصحية", 4.70, "4013.SR"),
    ("1140.SR", "بنك البلاد", "Bank Albilad", "المصارف الإسلامية", 3.80, "1140.SR"),
    ("7203.SR", "شركة عِلم", "Elm Company", "التقنية والحلول", 3.40, "7203.SR"),
]

DEFAULT_RECOMMENDATIONS = [
    {
        "id": "ubs_2026_11",
        "source_name_ar": "يو بي إس (UBS)",
        "source_name_en": "UBS Global Wealth Management",
        "signal": "BUY",
        "target_price_usd": 5000.0,
        "summary_ar": "يبقي المصرف على تصنيف «جذاب» للذهب مع مستهدف 5,000$ للأونصة بنهاية 2027، مدعوماً باستمرار مشتريات البنوك المركزية وتنويع الاحتياطيات.",
        "updated_date_iso": "2026-11-24",
    },
    {
        "id": "gs_2026_11",
        "source_name_ar": "غولدمان ساكس (Goldman Sachs)",
        "source_name_en": "Goldman Sachs Research",
        "signal": "BUY",
        "target_price_usd": 4650.0,
        "summary_ar": "خفّض المستهدف المرحلي لنهاية 2026 إلى 4,150$ وسط ضغوط الفائدة، لكنه يحافظ على نظرة صعودية متدرجة إلى 4,650$ بنهاية 2027.",
        "updated_date_iso": "2026-11-23",
    },
    {
        "id": "jpm_2026_12",
        "source_name_ar": "جي بي مورغان (J.P. Morgan)",
        "source_name_en": "J.P. Morgan Commodities",
        "signal": "HOLD",
        "target_price_usd": 4500.0,
        "summary_ar": "نظرة متوازنة وحذرة على المدى القصير مع مستهدف 4,500$، بانتظار وضوح مسار الفائدة الأمريكية رغم متانة الطلب المؤسسي.",
        "updated_date_iso": "2026-12-17",
    },
]


def fetch_json(url: str) -> dict[str, Any] | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[warn] Failed to fetch {url}: {exc}", file=sys.stderr)
        return None


def get_fx_to_usd(currency: str, cache: dict[str, float]) -> float:
    cur = currency.upper()
    if cur == "USD":
        return 1.0
    if cur == "SAR":
        return 1.0 / FX_USD_TO_SAR
    if cur in cache:
        return cache[cur]
    data = fetch_json(YAHOO_CHART_URL.format(symbol=f"{cur}USD=X", range="5d"))
    try:
        rate = float(data["chart"]["result"][0]["meta"]["regularMarketPrice"])
        if rate > 0:
            cache[cur] = rate
            return rate
    except Exception:
        pass
    # Fallback approximate rates if FX lookup fails temporarily
    fallback = {"KRW": 1 / 1430.0, "TWD": 1 / 32.5, "EUR": 1.07, "GBP": 1.28, "CHF": 1.12}
    return fallback.get(cur, 1.0)


def fetch_gold_spot_and_history() -> tuple[float, float, list[dict[str, Any]]]:
    spot_price = None
    daily_change = 0.0
    history: list[dict[str, Any]] = []

    spot_json = fetch_json(GOLD_SPOT_URL)
    if spot_json and isinstance(spot_json.get("price"), (int, float)):
        spot_price = float(spot_json["price"])

    hist_json = fetch_json(YAHOO_CHART_URL.format(symbol="GC=F", range="6mo"))
    try:
        res = hist_json["chart"]["result"][0]
        meta = res["meta"]
        if spot_price is None:
            spot_price = float(meta["regularMarketPrice"])
        if isinstance(meta.get("regularMarketChangePercent"), (int, float)):
            daily_change = round(float(meta["regularMarketChangePercent"]), 2)

        timestamps = res.get("timestamp", [])
        closes = res["indicators"]["quote"][0].get("close", [])
        seen_dates: set[str] = set()
        raw_points: list[dict[str, Any]] = []
        for ts, close in zip(timestamps, closes):
            if close is None or not (500.0 <= float(close) <= 50_000.0):
                continue
            iso = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
            if iso in seen_dates:
                continue
            seen_dates.add(iso)
            raw_points.append({"date": iso, "price_usd": round(float(close), 2)})

        # Keep ~36 evenly spaced points across 6 months + latest spot for fast mobile rendering
        if len(raw_points) > 36:
            step = len(raw_points) / 35.0
            sampled = [raw_points[int(i * step)] for i in range(35)]
            if sampled[-1]["date"] != raw_points[-1]["date"]:
                sampled.append(raw_points[-1])
            history = sampled
        else:
            history = raw_points
    except Exception as exc:
        print(f"[warn] Gold history parse failed: {exc}", file=sys.stderr)

    if spot_price is None:
        raise RuntimeError("Could not obtain live gold spot price from any source.")

    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not history or history[-1]["date"] != today_iso:
        history.append({"date": today_iso, "price_usd": round(spot_price, 2)})
    else:
        history[-1]["price_usd"] = round(spot_price, 2)

    return round(spot_price, 2), daily_change, history


def fetch_stock_group(
    meta_list: list[tuple[str, str, str, str, float, str]],
    category: str,
    weight_label_ar: str,
    fx_cache: dict[str, float],
    existing_map: dict[tuple[str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for ticker, name_ar, name_en, sector_ar, weight, yahoo_sym in meta_list:
        data = fetch_json(YAHOO_CHART_URL.format(symbol=yahoo_sym, range="5d"))
        price_usd = None
        price_sar = None
        change_pct = 0.0
        try:
            meta = data["chart"]["result"][0]["meta"]
            raw_price = float(meta["regularMarketPrice"])
            currency = str(meta.get("currency", "USD")).upper()
            change_pct = round(float(meta.get("regularMarketChangePercent", 0.0)), 2)

            if category == "SAUDI_TADAWUL":
                price_sar = round(raw_price, 2)
                price_usd = round(raw_price / FX_USD_TO_SAR, 2)
            else:
                rate = get_fx_to_usd(currency, fx_cache)
                price_usd = round(raw_price * rate, 2)
                price_sar = round(price_usd * FX_USD_TO_SAR, 2)
        except Exception as exc:
            print(f"[warn] Fallback for {ticker}: {exc}", file=sys.stderr)
            prev = existing_map.get((category, ticker))
            if prev:
                price_usd = prev["price_usd"]
                price_sar = prev["price_sar"]
                change_pct = prev["daily_change_percent"]

        if price_usd is None or price_sar is None:
            continue

        results.append(
            {
                "ticker": ticker,
                "category": category,
                "company_name_ar": name_ar,
                "company_name_en": name_en,
                "price_usd": price_usd,
                "price_sar": price_sar,
                "daily_change_percent": change_pct,
                "weight_or_rating_percent": weight,
                "weight_label_ar": weight_label_ar,
                "sector_ar": sector_ar,
            }
        )
    return results


def main() -> int:
    out_path = Path(__file__).resolve().parent / "data" / "market_feed.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    existing_map: dict[tuple[str, str], dict[str, Any]] = {}
    existing_recs = DEFAULT_RECOMMENDATIONS
    if out_path.exists():
        try:
            old = json.loads(out_path.read_text(encoding="utf-8"))
            for s in old.get("stocks", []):
                existing_map[(s["category"], s["ticker"])] = s
            if old.get("recommendations"):
                existing_recs = old["recommendations"]
        except Exception:
            pass

    now = datetime.now(timezone.utc)
    spot_usd, gold_change, history = fetch_gold_spot_and_history()
    fx_cache: dict[str, float] = {}

    stocks = []
    stocks.extend(fetch_stock_group(SPUS_META, "SPUS_US", "الوزن بالصندوق", fx_cache, existing_map))
    stocks.extend(fetch_stock_group(SPWO_META, "SPWO_GLOBAL", "الوزن بالصندوق", fx_cache, existing_map))
    stocks.extend(fetch_stock_group(SAUDI_META, "SAUDI_TADAWUL", "الوزن التقديري", fx_cache, existing_map))

    payload = {
        "schema_version": 1,
        "updated_at_epoch_ms": int(now.timestamp() * 1000),
        "updated_at_iso": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gold": {
            "ounce_price_usd": spot_usd,
            "usd_to_sar_rate": FX_USD_TO_SAR,
            "daily_change_percent": gold_change,
            "history_6m": history,
        },
        "recommendations": existing_recs,
        "stocks": stocks,
    }

    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} (gold=${spot_usd}, change={gold_change}%, history={len(history)}, stocks={len(stocks)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

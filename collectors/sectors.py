"""섹터별 강세 — 대표 섹터 ETF의 기간별 수익률 (기업·섹터 화면).

- 가격: Yahoo(yfinance) 일별, 수정주가(배당 반영)로 수익률 계산. 한국 ETF는 '코드.KS'
- 구성 상위 종목: 미국 = Yahoo 펀드 정보(top_holdings), 한국 = 네이버 금융 ETF 분석(etfTop10MajorConstituentAssets)
- 결과: docs/data/sectors.json (표) + docs/data/sector_series.json (차트용 5년 일별, 화면에서 차트를 열 때만 읽음)
- 개인 참고용(제3자 자료). ETF 목록·이름은 config.yaml sectors
"""
from __future__ import annotations

import logging
import math
from datetime import date, timedelta

from .common import CollectorError, get

log = logging.getLogger("market-info")
PERIODS = {"1W": 7, "1M": 30, "3M": 91, "6M": 182, "1Y": 365}


def _history(symbol: str) -> list[list]:
    """[[YYYY-MM-DD, 종가, 수정종가], ...] 최근 5년."""
    import yfinance as yf

    df = yf.Ticker(symbol).history(period="5y", auto_adjust=False)
    if df is None or df.empty:
        raise CollectorError(f"Yahoo 데이터 없음: {symbol}")
    out = []
    for ts, row in df.iterrows():
        c, a = float(row["Close"]), float(row.get("Adj Close", row["Close"]))
        if math.isfinite(c) and math.isfinite(a):
            out.append([ts.date().isoformat(), round(c, 4), round(a, 4)])
    return out


def _at_or_before(s: list[list], key: str):
    ans = None
    for r in s:
        if r[0] <= key:
            ans = r
        else:
            break
    return ans


def returns(s: list[list]) -> dict:
    last = s[-1]
    d = date.fromisoformat(last[0])
    out = {}
    for k, days in PERIODS.items():
        ref = _at_or_before(s, (d - timedelta(days=days)).isoformat())
        out[k] = round((last[2] / ref[2] - 1) * 100, 2) if ref and ref[2] else None
    ref = _at_or_before(s, f"{d.year - 1}-12-31")
    out["YTD"] = round((last[2] / ref[2] - 1) * 100, 2) if ref and ref[2] else None
    return out


def _us_holdings(symbol: str) -> list[dict]:
    import yfinance as yf

    th = yf.Ticker(symbol).funds_data.top_holdings
    if th is None or th.empty:
        return []
    return [{"code": str(code), "name": str(r.get("Name", code)), "weight": round(float(r.get("Holding Percent", 0)) * 100, 1)}
            for code, r in th.head(5).iterrows()]


def _kr_holdings(code: str) -> list[dict]:
    from .earnings import BROWSER                       # 네이버 금융 접속 머리글 (실적발표와 같음)

    j = get(f"https://m.stock.naver.com/api/stock/{code}/etfAnalysis", headers=BROWSER, retries=1, timeout=20).json()
    out = []
    for r in (j.get("etfTop10MajorConstituentAssets") or [])[:5]:
        w = str(r.get("etfWeight", "")).replace("%", "")
        out.append({"code": r.get("itemCode", ""), "name": r.get("itemName", ""),
                    "weight": round(float(w), 1) if w.replace(".", "", 1).isdigit() else None})
    return out


def collect(cfg: dict) -> tuple[dict, dict, list[str]]:
    """반환: (표 데이터, 차트용 이력, 실패 메시지). 한 ETF가 실패해도 나머지는 그대로."""
    table, series, errors = {}, {}, []
    for mk in ("us", "kr"):
        mc = cfg.get(mk) or {}
        rows, hist = [], {}
        for it in mc.get("items", []):
            sym = it["code"] if mk == "us" else f"{it['code']}.KS"
            try:
                s = _history(sym)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{mk} {it['name']}({it['code']}): {str(e)[:120]}")
                continue
            hold = []
            if not it.get("bench"):
                try:
                    hold = _us_holdings(sym) if mk == "us" else _kr_holdings(it["code"])
                except Exception as e:  # noqa: BLE001 — 구성종목은 없어도 표는 그림
                    log.info("  · %s 구성종목 못 받음: %s", it["code"], str(e)[:80])
            rows.append({"code": it["code"], "name": it["name"], "bench": bool(it.get("bench")),
                         "price": s[-1][1], "date": s[-1][0], "ret": returns(s), "holdings": hold})
            hist[it["code"]] = s
        if not rows:
            continue
        # 차트용: 날짜 한 줄 + ETF별 수정종가 (같은 날짜에 맞춰 크기 줄임)
        dates = sorted({r[0] for s in hist.values() for r in s})
        cols = {}
        for code, s in hist.items():
            m = {r[0]: r[2] for r in s}
            cols[code] = [m.get(d) for d in dates]
        table[mk] = {"title": mc.get("title", mk), "note": mc.get("note", ""), "rows": rows,
                     "as_of": max(r["date"] for r in rows)}
        series[mk] = {"dates": dates, "values": cols}
        log.info("  ✓ 섹터 %s: %d개 (기준일 %s)", mk, len(rows), table[mk]["as_of"])
    return table, series, errors

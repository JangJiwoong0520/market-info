"""실적발표 일정 (개인 참고용).

국내: KRX KIND 'IR 일정' (기업설명회 일정 중 실적발표만) + 네이버 금융 분기 실적(FnGuide 컨센서스)
  - KIND: POST https://kind.krx.co.kr/corpgeneral/irschedule.do  method=searchIRScheduleSub, forward=searchirschedule_sub
  - 네이버: https://m.stock.naver.com/api/stock/{종목코드}/finance/quarter  (isConsensus=Y 열이 컨센서스, 단위 억원)
미국: Yahoo Finance 실적 캘린더 (yfinance Calendars.get_earnings_calendar, 시가총액 기준으로 추림) — 기본
      ※ 2026-12-22: Nasdaq API가 GitHub 서버에서 며칠째 시간 초과 → Yahoo로 교체 (config earnings.us_source: nasdaq 로 되돌릴 수 있음)
      Yahoo 열: Company, Marketcap, Event Name("Q2 2027 Earnings Announcement"), Event Start Date(UTC), Timing(BMO/AMC), EPS Estimate
      (Nasdaq에 있던 전년 동기 EPS·추정 애널리스트 수는 없음 → 화면엔 회계 분기 표시)
      Nasdaq 실적 캘린더 https://api.nasdaq.com/api/calendar/earnings?date=YYYY-MM-DD
"""
from __future__ import annotations

import html as htmllib
import logging
import re
from datetime import date, timedelta

from .common import get, to_float

log = logging.getLogger("market-info")
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
           "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}
KIND = "https://kind.krx.co.kr/corpgeneral/irschedule.do"
EARN = re.compile(r"실적|Earnings|결산", re.I)
HANGUL = re.compile(r"[가-힣]")


def _cells(tr: str) -> list[str]:
    tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
    return [re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", t))).strip() for t in tds]


def _post(data: dict) -> str:
    import requests
    h = dict(BROWSER, **{"Referer": KIND + "?method=searchIRScheduleMain&gubun=iRSchedule", "X-Requested-With": "XMLHttpRequest"})
    r = requests.post(KIND, data=data, headers=h, timeout=60)
    r.raise_for_status()
    return r.text


def kr_schedule(start: date, end: date, max_pages: int = 10) -> list[dict]:
    rows, seen_log = [], False
    for page in range(1, max_pages + 1):
        text = _post({"method": "searchIRScheduleSub", "forward": "searchirschedule_sub", "currentPageSize": "100",
                      "pageIndex": str(page), "fromDate": start.isoformat(), "toDate": end.isoformat(),
                      "searchFromDate": start.isoformat(), "searchToDate": end.isoformat(), "marketType": "",
                      "searchCorpName": "", "searchCodeType": "", "repIsuSrtCd": ""})
        trs = re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S)
        got = 0
        for tr in trs:
            c = _cells(tr)          # [번호, 회사, 제목, 장소, 날짜, 시간]
            di = next((i for i, x in enumerate(c) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)), None)
            if di is None or di < 3:
                continue
            if not seen_log:
                log.info("  KIND 행 예시: %s", c)
                seen_log = True
            got += 1
            tm = c[di + 1] if di + 1 < len(c) else ""
            isur = re.search(r"companysummary_open\('(\d{5})'\)", tr)        # KIND 회사코드 5자리 → 보통주 종목코드 = 뒤에 0
            mkt = re.search(r"alt='(유가증권|코스닥|코넥스)'", tr)
            rows.append({"company": c[1], "title": c[2], "place": c[3], "date": c[di],
                         "time": tm if re.fullmatch(r"\d{1,2}:\d{2}", tm) else "",
                         "code": (isur.group(1) + "0") if isur else "",
                         "market": {"유가증권": "코스피", "코스닥": "코스닥", "코넥스": "코넥스"}.get(mkt.group(1), "") if mkt else ""})
        if page == 1 and got == 0:                      # 표 구조가 바뀐 경우 원인 파악용
            log.warning("  KIND 행을 못 읽음: tr %d개, 예시 %s", len(trs), [re.sub(r"\s+", " ", t)[:400] for t in trs[1:3]])
        if got < 100:
            break
    # 실적발표만, 같은 회사·날짜는 한글 제목 하나만
    out = {}
    for r in rows:
        if not EARN.search(r["title"]) or re.search(r"NDR|Non-Deal|컨퍼런스|Conference", r["title"], re.I):
            continue
        key = (r["company"], r["date"])
        if key not in out or (HANGUL.search(r["title"]) and not HANGUL.search(out[key]["title"])):
            out[key] = r
    return sorted(out.values(), key=lambda r: (r["date"], r["time"] or "99:99", r["company"]))


def naver_quarter(code: str) -> dict:
    """네이버 분기 실적: 컨센서스 분기 영업이익·매출, 전년 동기 실적 (억원)."""
    d = get(f"https://m.stock.naver.com/api/stock/{code}/finance/quarter", headers=BROWSER, retries=1, timeout=20).json()
    info = d.get("financeInfo") or {}
    cols = info.get("trTitleList") or []
    cons = next((c for c in cols if c.get("isConsensus") == "Y"), None)
    rows = {r.get("title"): r.get("columns") or {} for r in info.get("rowList") or []}
    out = {}
    if cons:
        k = cons["key"]
        ly = f"{int(k[:4]) - 1}{k[4:]}"
        for name, tag in (("영업이익", "op"), ("매출액", "rev")):
            col = rows.get(name, {})
            out[f"{tag}_cons"] = to_float((col.get(k) or {}).get("value"))
            out[f"{tag}_ly"] = to_float((col.get(ly) or {}).get("value"))
        out["quarter"] = cons.get("title", "").rstrip(".")
    return out


def us_schedule(start: date, end: date, min_cap: float) -> list[dict]:
    out = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            data = get(f"https://api.nasdaq.com/api/calendar/earnings?date={d.isoformat()}",
                       headers=dict(BROWSER, Origin="https://www.nasdaq.com", Referer="https://www.nasdaq.com/"),
                       retries=1, timeout=30).json()
            for r in ((data.get("data") or {}).get("rows") or []):
                cap = to_float(re.sub(r"[$,]", "", r.get("marketCap") or "")) or 0
                if cap < min_cap or "." in (r.get("symbol") or ""):      # 같은 회사 다른 주식(PBR.A 등) 제외
                    continue
                out.append({"date": d.isoformat(), "symbol": r["symbol"], "name": r.get("name", ""),
                            "when": {"time-pre-market": "개장 전", "time-after-hours": "장 마감 후"}.get(r.get("time"), ""),
                            "cap_b": round(cap / 1e9, 1), "quarter": r.get("fiscalQuarterEnding", ""),
                            "eps_cons": r.get("epsForecast") or "", "eps_ly": r.get("lastYearEPS") or "",
                            "n_est": r.get("noOfEsts") or ""})
        d += timedelta(days=1)
    return sorted(out, key=lambda r: (r["date"], -r["cap_b"]))


def us_schedule_yahoo(start: date, end: date, min_cap: float) -> list[dict]:
    """Yahoo 실적 캘린더 (100건씩 나눠 받음). 날짜는 미국 동부 기준."""
    import pandas as pd
    import yfinance as yf

    cal = yf.Calendars(start=start, end=end + timedelta(days=1))
    frames = []
    for off in range(0, 1000, 100):
        df = cal.get_earnings_calendar(market_cap=min_cap, filter_most_active=False, limit=100, offset=off)
        if df is None or not len(df):
            break
        frames.append(df)
        if len(df) < 100:
            break
    if not frames:
        return []
    df = pd.concat(frames)
    syms = set(df.index)
    out, seen = [], set()
    for sym, r in df.iterrows():
        sym = str(sym)
        if sym in seen or ("-" in sym and sym.split("-")[0] in syms):   # 같은 회사 다른 주식(BRK-B·PBR-A 등) 중복 제외
            continue
        seen.add(sym)
        ts = pd.Timestamp(r["Event Start Date"])
        ts = (ts.tz_localize("UTC") if ts.tzinfo is None else ts).tz_convert("America/New_York")
        cap = float(r.get("Marketcap") or 0)
        q = re.search(r"Q\d\s+\d{4}", str(r.get("Event Name") or ""))
        eps = r.get("EPS Estimate")
        out.append({"date": ts.date().isoformat(), "symbol": sym, "name": str(r.get("Company") or ""),
                    "when": {"BMO": "개장 전", "AMC": "장 마감 후"}.get(str(r.get("Timing") or ""), ""),
                    "cap_b": round(cap / 1e9, 1), "quarter": q.group(0) if q else "",
                    "eps_cons": f"${float(eps):.2f}" if eps is not None and pd.notna(eps) else "", "eps_ly": "", "n_est": ""})
    return sorted([r for r in out if start.isoformat() <= r["date"] <= end.isoformat()], key=lambda r: (r["date"], -r["cap_b"]))


def collect(cfg: dict, today: date) -> tuple[dict, list[str]]:
    """반환: ({kr: [...], us: [...]}, 실패 메시지). 출처 하나가 실패해도 나머지는 그대로."""
    ec = cfg.get("earnings") or {}
    days = int(ec.get("days", 21))
    result, errors = {"kr": [], "us": []}, []
    if ec.get("kr", True):
        try:
            kr = kr_schedule(today, today + timedelta(days=days))
            for r in kr[: int(ec.get("kr_max_consensus", 80))]:      # 네이버 조회는 너무 많지 않게
                if r["code"]:
                    try:
                        r.update(naver_quarter(r["code"]))
                    except Exception as e:  # noqa: BLE001
                        r["cons_error"] = type(e).__name__
            result["kr"] = kr
        except Exception as e:  # noqa: BLE001
            errors.append(f"국내 실적 일정: {e}")
    if ec.get("us", True):
        try:
            fn = us_schedule if ec.get("us_source", "yahoo") == "nasdaq" else us_schedule_yahoo
            result["us"] = fn(today, today + timedelta(days=int(ec.get("us_days", 14))), float(ec.get("us_min_cap_b", 30)) * 1e9)
        except Exception as e:  # noqa: BLE001
            errors.append(f"미국 실적 일정: {e}")
    return result, errors

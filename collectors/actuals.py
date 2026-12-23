"""주요 일정의 '실제치' — 발표된 美 지표를 FRED에서 직접 계산 (ForexFactory 파일에는 실제치가 없음).

공식 문서: https://fred.stlouisfed.org/docs/api/fred/series_observations.html
- 1) series/vintagedates(https://fred.stlouisfed.org/docs/api/fred/series_vintagedates.html)로
     발표일(미 동부 날짜)~3일 안에 FRED가 이 시리즈를 새로 올린 날(빈티지)이 있는지 확인
     → 없으면 아직 미반영이므로 실제치를 비워 둔다 (이전 값을 실제치로 착각하지 않게)
  2) 그 빈티지 날짜 기준 값(realtime_start = realtime_end = 빈티지)을 받아 마지막 관측치 = 이번 발표치
- 계산 방식(config.yaml calendar_actuals):
    pct1  전월(전기)비 %      pct12 전년동월비 %
    diff  전월 대비 증감(원 단위 × scale)
    level 값 그대로(× scale)
- 표시 자릿수·단위(%, K, M)는 ForexFactory 예상치 글자 모양을 그대로 따른다 (예: "0.3%", "194K", "7.20M").
"""
from __future__ import annotations

import html as html_lib
import logging
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .common import env_key, get, to_float

log = logging.getLogger("market-info")
BASE = "https://api.stlouisfed.org/fred/series/observations"
VINTAGES = "https://api.stlouisfed.org/fred/series/vintagedates"
ET, KST = ZoneInfo("America/New_York"), ZoneInfo("Asia/Seoul")
FRED_TZ = ZoneInfo("America/Chicago")   # FRED(세인트루이스 연준)의 '오늘'은 미 중부 날짜 — 동부보다 1시간 늦게 바뀜
MULT = {"": 1, "%": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
NUM = re.compile(r"(-?\d+(?:\.\d+)?)\s*([KMBT%]?)")


def parse_num(s: str) -> tuple[float, int, str] | None:
    """'0.3%' → (0.3, 1, '%'), '194K' → (194000, 0, 'K'). 숫자가 없으면 None."""
    m = NUM.search(s or "")
    if not m:
        return None
    txt, suf = m.group(1), m.group(2)
    dec = len(txt.split(".")[1]) if "." in txt else 0
    return float(txt) * MULT[suf], dec, suf


def fmt_like(v: float, like: str) -> str:
    """값 v를 예상치(like)와 같은 단위·자릿수로."""
    p = parse_num(like)
    dec, suf = (p[1], p[2]) if p else (1, "")
    return f"{v / MULT[suf]:.{dec}f}{suf}"


def compare(act: str, fc: str) -> str:
    """실제치가 예상치보다 높으면 'up', 낮으면 'dn', 같으면 'eq' (표시된 자릿수 기준)."""
    a, f = parse_num(act), parse_num(fc)
    if not a or not f:
        return ""
    return "up" if a[0] > f[0] + 1e-9 else "dn" if a[0] < f[0] - 1e-9 else "eq"


def et_date(kst_date: str, kst_time: str) -> str:
    """한국시간 날짜·시각 → 미 동부 날짜 (FRED 실시간 기준일)."""
    try:
        dt = datetime.strptime(f"{kst_date} {kst_time}", "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except ValueError:
        return kst_date
    return dt.astimezone(ET).strftime("%Y-%m-%d")


_cache: dict[tuple[str, str], list[dict]] = {}


def release_vintage(series: str, d: str, today: str) -> str | None:
    """발표일 d부터 3일 안(오늘까지)에 FRED가 이 시리즈를 갱신한 첫 날짜. 없으면 None."""
    end = min((date.fromisoformat(d) + timedelta(days=3)).isoformat(), today)
    if end < d:
        return None
    params = {"series_id": series, "api_key": env_key("FRED_API_KEY"), "file_type": "json",
              "realtime_start": d, "realtime_end": end}
    data = get(VINTAGES, params=params).json()
    if "vintage_dates" not in data:
        raise ValueError(f"FRED 오류: {data.get('error_message', data)}")
    vs = [v for v in data["vintage_dates"] if d <= v <= end]
    return vs[0] if vs else None


def vintage(series: str, d: str) -> list[dict]:
    """빈티지 날짜 d 기준으로 알려진 관측값 (최근 15개월)."""
    if (series, d) not in _cache:
        start = (date.fromisoformat(d) - timedelta(days=460)).isoformat()
        params = {"series_id": series, "api_key": env_key("FRED_API_KEY"), "file_type": "json",
                  "realtime_start": d, "realtime_end": d, "observation_start": start}
        obs = get(BASE, params=params).json().get("observations", [])
        _cache[(series, d)] = [o for o in obs if to_float(o["value"]) is not None]
    return _cache[(series, d)]


def compute(rule: dict, d: str, today: str) -> float | None:
    vd = release_vintage(rule["series"], d, today)
    if not vd:                                                # FRED가 아직 안 올림
        return None
    obs = vintage(rule["series"], vd)
    if not obs:
        return None
    log.info("  · 실제치 %s: 빈티지 %s, 관측 %s = %s", rule["series"], vd, obs[-1]["date"], obs[-1]["value"])
    return _calc(rule, obs)


def _calc(rule: dict, obs: list[dict]) -> float | None:
    """관측값 목록(오래된 것부터)의 마지막 값을 규칙(calc)대로 계산."""
    if not obs:
        return None
    vals = [to_float(o["value"]) for o in obs]
    how, scale = rule.get("calc", "pct1"), float(rule.get("scale", 1))
    if how == "level":
        return vals[-1] * scale
    if how == "diff" and len(vals) >= 2:
        return (vals[-1] - vals[-2]) * scale
    if how == "pct1" and len(vals) >= 2:
        return (vals[-1] / vals[-2] - 1) * 100
    if how == "pct12":                                        # 같은 달 1년 전 값
        last = obs[-1]["date"]
        prev = f"{int(last[:4]) - 1}{last[4:]}"
        base = next((to_float(o["value"]) for o in obs if o["date"] == prev), None)
        return (vals[-1] / base - 1) * 100 if base else None
    return None


def add_extra(events: list[dict], extra: list[dict], rules: dict, now: datetime) -> tuple[int, list[str]]:
    """ForexFactory에 없는 항목(예: PCE 전년비)을 이름이 맞는 미국 일정에 덧붙인다 (config calendar_extra_ff).
    예상치는 없고, '이전'은 발표 전날 기준 FRED 값으로 계산해 고정, '실제'는 발표 후 attach()가 FRED로 채움."""
    n, errors = 0, []
    today_fred = now.astimezone(FRED_TZ).date()
    for ev in events:
        if ev.get("country") != "US" or not re.fullmatch(r"\d\d:\d\d", ev.get("time") or ""):
            continue
        for x in extra:
            if x.get("match", "\0") not in ev["event"]:
                continue
            d = date.fromisoformat(et_date(ev["date"], ev["time"]))
            have = {f.get("key") for f in ev.get("ff") or []}
            for it in x.get("items") or []:
                if it["key"] in have:
                    continue
                prev, rule = "", rules.get(it["key"])
                if rule:
                    try:
                        obs = vintage(rule["series"], min(d - timedelta(days=1), today_fred).isoformat())
                        v = _calc(rule, obs)
                        prev = fmt_like(v, it.get("like", "0.0%")) if v is not None else ""
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"{it['key']}(FRED {rule.get('series')} 이전 값): {str(e)[:120]}")
                ev.setdefault("ff", []).append({"name": it.get("name", it["key"]), "key": it["key"], "prev": prev, "fc": "", "extra_item": True})
                n += 1
            # 헤드라인 먼저, 근원 다음 / 전월비 먼저, 전년비 다음
            ev["ff"].sort(key=lambda f: ("근원" in (f.get("name") or ""), "전년" in (f.get("name") or "")))
    return n, errors


# ── Nasdaq 경제지표 일정: FRED에 없거나(ISM PMI·미시간대 심리 등) FRED가 아직 안 올린 지표의 실제치 ──
#   https://api.nasdaq.com/api/calendar/economicevents?date=YYYY-MM-DD  (실적발표 수집과 같은 접속 방식)
#   열: gmt(실제로는 미 동부 시각 HH:MM), country, eventName, actual, consensus, previous
#   ※ 2026-12-03 확인: date=D 로 부르면 미국 날짜 D-1 발표분이 나옴 → 발표일+1을 먼저, 없으면 발표일로
NASDAQ_ECON = "https://api.nasdaq.com/api/calendar/economicevents?date={d}"
_nq: dict[str, list[dict]] = {}
STOP = {"m/m", "y/y", "q/q", "index", "the", "of", "change", "rate"}


def _clean(v: str) -> str:
    v = html_lib.unescape(v or "").replace("\xa0", " ").strip()
    return "" if v in ("", "-") else v


_nq_down: list[str] = []      # 이번 실행에서 Nasdaq 접속이 안 되면 나머지 조회는 바로 건너뜀 (2026-12-22: 시간 초과가 여러 번 반복돼 4분 낭비)


def _nq_rows(q: str) -> list[dict]:
    if q not in _nq:
        if _nq_down:
            raise RuntimeError(f"Nasdaq 접속 불가로 건너뜀 ({_nq_down[0]})")
        from .earnings import BROWSER                    # 실적발표(Nasdaq)와 같은 머리글
        h = dict(BROWSER, Origin="https://www.nasdaq.com", Referer="https://www.nasdaq.com/")
        try:
            j = get(NASDAQ_ECON.format(d=q), headers=h, retries=1, timeout=30).json()
        except Exception as e:  # noqa: BLE001
            if "연결 오류" in str(e):
                _nq_down.append(str(e)[-40:])
            raise
        rows = ((j.get("data") or {}).get("rows")) or []
        _nq[q] = [{k: _clean(r.get(k)) for k in ("gmt", "eventName", "actual", "consensus", "previous")}
                  for r in rows if (r.get("country") or "") == "United States"]
    return _nq[q]


def _norm(v: str) -> str:
    return re.sub(r"[\s,%]", "", v or "").upper()


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower().replace("non-manufacturing", "services")) if w not in STOP}


def nasdaq_actual(f: dict, et_day: str, et_time: str) -> str | None:
    """발표 시각이 같고 '이전' 값이 같은 줄(없으면 이름이 가장 비슷한 줄)의 실제치."""
    d0 = date.fromisoformat(et_day)
    for q in ((d0 + timedelta(days=1)).isoformat(), et_day):
        rows = [r for r in _nq_rows(q) if r["gmt"] == et_time and r["actual"]]
        if not rows:
            continue
        key = _tokens(f.get("key", ""))
        score = lambda r: len(key & _tokens(r["eventName"])) / max(1, len(key))
        same_prev = [r for r in rows if f.get("prev") and _norm(r["previous"]) == _norm(f["prev"])]
        pool = same_prev or [r for r in rows if score(r) >= 0.5]
        if pool:
            best = max(pool, key=score)
            if score(best) > 0 or len(pool) == 1:
                log.info("  · 실제치 Nasdaq %s %s → '%s' %s (이전 %s)", et_day, f.get("key"), best["eventName"], best["actual"], best["previous"])
                return best["actual"]
    return None


# ── Yahoo Finance 경제지표 일정 (2026-12-22~ 기본 보조 출처: Nasdaq API가 GitHub 서버에서 며칠째 시간 초과) ──
#   yfinance Calendars(start, end).get_economic_events_calendar(limit=100, offset=…)
#   열: Region, Event Time(UTC), For, Actual, Expected, Last, Revised / 이름은 'U Mich Sentiment Final*', 'PPI exFood/Energy MM' 식
#   ※ 지난 약 2주치만 조회됨 → 발표 직후 실행에서 채우는 용도
_yh: dict[str, list[dict]] = {}
_yh_down: list[str] = []
YH_ALIAS = [("*", ""), ("deflator", "price index"), ("prices", "price"), ("m/m", "mm"), ("y/y", "yy"), ("q/q", "qq"), ("ex food/energy/tr", "supercore"), ("ex food/energy", "core"),
            ("exfood/energy", "core"), ("final demand", "headline"), ("n-mfg", "services"), ("non-mfg", "services"), ("non-manufacturing", "services"),
            ("mfg", "manufacturing"), ("u mich", "uom"), ("umich", "uom"), ("michigan", "uom"), ("final", "revised"),
            ("1yr inf", "1y inflation expectations"), ("1-yr inf", "1y inflation expectations"),
            ("5-yr inf", "5y inflation"), ("5yr inf", "5y inflation"), ("non-farm", "nonfarm"), ("payrolls", "employment change")]
YH_STOP = {"the", "of", "index", "indx", "sa", "nsa", "consumer", "change", "chg", "rate"}
YH_QUAL = {"core", "supercore", "prelim", "revised", "5y", "services", "manufacturing", "price"}   # 한쪽에만 있으면 다른 지표
YH_PERIOD = {"mm", "yy", "qq"}                                       # 둘 다 적혀 있는데 다르면 다른 지표


def _yscore(key: set[str], name: set[str]) -> float:
    s = len(key & name) / max(1, len(key)) - 0.5 * len((key ^ name) & YH_QUAL)
    if key & YH_PERIOD and name & YH_PERIOD and not key & name & YH_PERIOD:
        s -= 0.5
    return s


def _ytok(s: str) -> set[str]:
    s = (s or "").lower()
    for a, b in YH_ALIAS:
        s = s.replace(a, b)
    return {w for w in re.findall(r"[a-z0-9]+", s) if w not in YH_STOP}


def _yh_rows(day: str) -> list[dict]:
    if day not in _yh:
        if _yh_down:
            raise RuntimeError(f"Yahoo 경제지표 일정 접속 불가로 건너뜀 ({_yh_down[0]})")
        try:
            import pandas as pd
            import yfinance as yf

            d0 = date.fromisoformat(day)
            cal = yf.Calendars(start=d0, end=d0 + timedelta(days=1))
            rows = []
            for off in range(0, 500, 100):
                df = cal.get_economic_events_calendar(limit=100, offset=off)
                if df is None or not len(df):
                    break
                for name, r in df.iterrows():
                    if str(r.get("Region")) != "US" or pd.isna(r.get("Actual")):
                        continue
                    t = pd.Timestamp(r["Event Time"])
                    rows.append({"name": str(name), "t": (t.tz_localize("UTC") if t.tzinfo is None else t).to_pydatetime(),
                                 "actual": float(r["Actual"]), "last": float(r["Last"]) if pd.notna(r.get("Last")) else None})
                if len(df) < 100:
                    break
        except Exception as e:  # noqa: BLE001
            _yh_down.append(type(e).__name__)
            raise
        _yh[day] = rows
    return _yh[day]


def yahoo_actual(f: dict, et_day: str, et_time: str) -> str | None:
    """발표 시각(±5분)이 같고 이름이 가장 비슷한 줄(이전 값이 같으면 우선)의 실제치를 예상치와 같은 글자 모양으로."""
    t = datetime.strptime(f"{et_day} {et_time}", "%Y-%m-%d %H:%M").replace(tzinfo=ET).astimezone(timezone.utc)
    rows = [r for r in _yh_rows(et_day) if abs((r["t"] - t).total_seconds()) <= 300]
    if not rows:
        return None
    key = _ytok(f.get("key", ""))
    like = f.get("fc") or f.get("prev") or ""
    p, pv = parse_num(like), parse_num(f.get("prev") or "")
    scale = MULT[p[2]] if p and p[2] in ("K", "M", "B", "T") else 1      # Yahoo는 표시 단위(천·백만) 그대로
    same = lambda r: bool(pv and r["last"] is not None and abs(r["last"] * (MULT[pv[2]] if pv[2] in ("K", "M", "B", "T") else 1) - pv[0]) <= 0.051 * (MULT[pv[2]] if pv[2] in ("K", "M", "B", "T") else 1))
    score = lambda r: _yscore(key, _ytok(r["name"]))
    pool = [r for r in rows if score(r) >= 0.5]
    if not pool:
        return None
    best = max(pool, key=lambda r: (score(r), same(r), -len(_ytok(r["name"]) - key)))
    log.info("  · 실제치 Yahoo %s %s → '%s' %s (이전 %s)", et_day, f.get("key"), best["name"], best["actual"], best["last"])
    return fmt_like(best["actual"] * scale, like)


def attach(events: list[dict], rules: dict, now: datetime, fallback: tuple = ("yahoo",)) -> tuple[int, list[str]]:
    """발표 시각이 지난 일정의 ForexFactory 항목(ff)에 실제치(act)·비교(vs)를 붙인다.
    1) FRED로 계산(공식) → 2) 안 되면 보조 출처(fallback 순서: yahoo, nasdaq)의 실제치"""
    n, errors = 0, []
    for ev in events:
        if not ev.get("ff") or ev.get("country") != "US":
            continue
        t = ev.get("time") or ""
        if not re.fullmatch(r"\d\d:\d\d", t):
            continue
        if datetime.strptime(f"{ev['date']} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=KST) > now:
            continue
        d = et_date(ev["date"], t)
        et_time = datetime.strptime(f"{ev['date']} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=KST).astimezone(ET).strftime("%H:%M")
        for f in ev["ff"]:
            if f.get("act"):
                continue
            rule = rules.get(f.get("key", ""))
            v, src = None, ""
            if rule:
                src = f"FRED {rule.get('series')}"
                try:
                    v = compute(rule, d, now.astimezone(FRED_TZ).strftime("%Y-%m-%d"))   # FRED는 미 중부 날짜 기준 '오늘'까지만 허용 (한국 14~15시엔 동부와 날짜가 다름, 2026-12-03)
                except Exception as e:  # noqa: BLE001 — 한 항목 실패는 건너뜀
                    errors.append(f"{f.get('key')}({src}): {e}")
            if v is not None:
                f["act"] = fmt_like(v, f.get("fc") or f.get("prev") or "")
            else:
                a = None
                for fb in fallback:
                    name, fn = {"yahoo": ("Yahoo", yahoo_actual), "nasdaq": ("Nasdaq", nasdaq_actual)}.get(fb, (None, None))
                    if not fn:
                        continue
                    try:
                        a = fn(f, d, et_time)
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"{f.get('key')}({name}): {str(e)[:150]}")
                        a = None
                    if a:
                        src = name
                        break
                if not a:
                    log.info("  · 실제치 아직 없음: %s %s", d, f.get("key"))
                    continue
                f["act"] = a
            f["vs"] = compare(f["act"], f.get("fc", ""))
            f["act_src"] = src
            n += 1
    return n, errors

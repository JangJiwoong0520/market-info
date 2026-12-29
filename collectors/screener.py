"""국내주식 스크리너 — 코스피·코스닥 시가총액 상위 종목을 조건으로 거름 (기업·섹터 화면).

출처: 네이버 금융 모바일 API (2026-12-03 GitHub 서버에서 확인, 개인 참고용 제3자 자료)
  - 시가총액 순위: /api/stocks/marketValue/all?page=&pageSize=100   (itemCode, stockName, sosok 0=코스피 1=코스닥, marketValue 억원)
  - 업종 이름:     /api/stocks/industry?page=1&pageSize=100         (groups: no, name)
  - 일별 시세:     /api/stock/{코드}/price?pageSize=60&page=1,2     (최근 것부터: 종가·시고저·거래량, 한 번에 최대 60일)
  - 투자자별:      /api/stock/{코드}/trend?pageSize=10              (외국인·기관 순매매 수량, 종가)
  - 목표주가·업종: /api/stock/{코드}/integration                    (consensusInfo.priceTargetMean, industryCode)
  - 영업이익 E:    /api/stock/{코드}/finance/annual                  (isConsensus=Y 인 올해 '영업이익', 억원)
조건(설정 config.yaml screener):
  외국인 N일 연속 순매수 / 기관 N일 연속 / 컨센서스 상향(목표가 또는 올해 영업이익 추정치가 최대 31일 전 기록보다 높음)
  이평 정배열(5>10>20>60일) / 정배열 전환 N일 이내 / 거래량 N배(당일 ÷ 직전 10거래일 평균)
  52주 신고가(마지막 거래일 고가가 52주 최고가에 닿음 — 네이버 totalInfos highPriceOf52Weeks)
  N일 신고가 돌파(종가 > 직전 N거래일 장중 최고가) / 거래대금 상위 N(종가×거래량 근사, 스크리너 종목 안 순위)
  과열·침체(RSI 14일, 와일더 방식: 70 이상 / 30 이하)
  ★ 밀리어네어 원칙(2026-12-20, 사용자가 좋아하는 트레이더 조언을 조건으로, config screener.millionaire) — 5개 모두 충족
    추세: 종가 > 50일선, 50일선 상승(10거래일 전보다 높음), 5일 > 20일 > 50일선
    돌파: 최근 5거래일 안에 20일 신고가 돌파(종가 > 직전 20일 장중 최고가) 또는 52주 고가 -5% 이내
    거래량: 20일 평균 거래량 ≥ 60일 평균 × 1.2
    주도 업종: 스크리너 종목 안 업종(3종목 이상)별 20일·60일 수익률 중앙값 순위 평균 상위 6개
    대장주: 업종 안 20일 평균 거래대금 1·2위 + 60일 수익률이 업종 중앙값 이상
  ★ 추세추종매매(2026-12-29, 사용자가 준 블로그 '조건검색식 [추세 입문 2편]'의 9개 조건, config screener.trend_following) — 모두 충족
    시가총액 2,000억~2조 · 52주 고점 -25% 이내 · 종가 > 150일선 · 상장주식 1,000만~8,000만 주(시가총액÷종가)
    · 52주 저점 +50% 이상 · 평소 거래대금(50일 평균) 10억 이상 · 최근 120거래일 중 하루 거래대금 500억 이상
    · 종가 > 50일선 · 150일선 20거래일 연속 상승
    보조: 3일 박스권 폭 10% 이하(최근 3거래일 최고가 ÷ 최저가 - 1)
  ※ 대상: 보통주 시가총액 상위 top_n개 + 시가총액 min_cap(억원) 이상 전부, 시세는 180거래일(150일선 20일 연속 상승 계산용)
  ※ '충족 개수'(score)는 매수 쪽 신호만 센다: 외국인·기관 연속, 컨센서스 상향, 정배열, 거래량, 52주·N일 신고가
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from statistics import mean, median

from .common import CollectorError, get, to_float

log = logging.getLogger("market-info")
API = "https://m.stock.naver.com/api"


def _num(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return to_float(re.sub(r"[^\d.\-]", "", str(v).replace("+", "")) or None)


def _get(path: str, **kw):
    from .earnings import BROWSER                       # 네이버 금융 접속 머리글 (실적발표와 같음)
    return get(API + path, headers=BROWSER, retries=1, timeout=20, **kw).json()


def universe(top_n: int, min_cap: float = 0) -> list[dict]:
    """보통주만 시가총액 순으로 top_n개 + 시가총액 min_cap(억원) 이상이면 전부 (ETF·ETN·우선주·스팩 제외)."""
    out, page = [], 1
    while page <= 40 and (len(out) < top_n or (min_cap and out and (out[-1]["cap"] or 0) >= min_cap)):
        j = _get("/stocks/marketValue/all", params={"page": page, "pageSize": 100})
        rows = j.get("stocks") or []
        if not rows:
            break
        for r in rows:
            code, name = r.get("itemCode", ""), r.get("stockName", "")
            if r.get("stockEndType") != "stock" or not code.endswith("0") or "스팩" in name or re.search(r"우[A-C]?$", name):
                continue
            out.append({"code": code, "name": name, "mkt": "코스피" if r.get("sosok") == "0" else "코스닥",
                        "cap": _num(r.get("marketValue"))})
        page += 1
    return [x for i, x in enumerate(out) if i < top_n or (min_cap and (x["cap"] or 0) >= min_cap)]


def industries() -> dict[str, str]:
    j = _get("/stocks/industry", params={"page": 1, "pageSize": 100})
    return {str(g["no"]): g["name"] for g in j.get("groups") or []}


def _op_estimate(fin: dict) -> float | None:
    info = (fin or {}).get("financeInfo") or {}
    keys = [t["key"] for t in info.get("trTitleList") or [] if t.get("isConsensus") == "Y"]
    if not keys:
        return None
    this_year = str(date.today().year)
    key = next((k for k in keys if k.startswith(this_year)), keys[0])
    for row in info.get("rowList") or []:
        if row.get("title") == "영업이익":
            return _num(((row.get("columns") or {}).get(key) or {}).get("value"))
    return None


def fetch_one(s: dict) -> dict:
    # 한 번에 최대 60일 (pageSize=80은 HTTP 400, 2026-12-03 확인) → 60일씩 세 페이지 = 180거래일 (150일선 20일 연속 상승 계산용)
    price = []
    for pg in (1, 2, 3):
        price += _get(f"/stock/{s['code']}/price", params={"pageSize": 60, "page": pg}) or []
    trend = _get(f"/stock/{s['code']}/trend", params={"pageSize": 10})
    integ = _get(f"/stock/{s['code']}/integration")
    try:
        op = _op_estimate(_get(f"/stock/{s['code']}/finance/annual"))
    except Exception:  # noqa: BLE001 — 컨센서스 없는 종목 많음
        op = None
    rows = {r["localTradedAt"][:10]: {"d": r["localTradedAt"][:10], "c": _num(r.get("closePrice")), "v": _num(r.get("accumulatedTradingVolume")),
                                      "ch": _num(r.get("fluctuationsRatio")), "h": _num(r.get("highPrice")), "l": _num(r.get("lowPrice"))}
            for r in price if r.get("localTradedAt")}
    rows = sorted(rows.values(), key=lambda r: r["d"])
    rows = [r for r in rows if r["c"]]
    inv = [{"d": r["bizdate"], "f": _num(r.get("foreignerPureBuyQuant")) or 0, "o": _num(r.get("organPureBuyQuant")) or 0,
            "c": _num(r.get("closePrice")) or 0} for r in trend or []]           # 최근 것부터
    cons = integ.get("consensusInfo") or {}
    info = {t.get("code"): t.get("value") for t in integ.get("totalInfos") or []}
    return {**s, "rows": rows, "inv": inv, "target": _num(cons.get("priceTargetMean")), "op": op,
            "ind_code": str(integ.get("industryCode") or ""), "hi52": _num(info.get("highPriceOf52Weeks")),
            "lo52": _num(info.get("lowPriceOf52Weeks"))}


def _ma(c: list[float], n: int, end: int) -> float | None:
    return mean(c[end - n + 1:end + 1]) if end - n + 1 >= 0 else None


def _streak(vals: list[float]) -> int:
    n = 0
    for v in vals:                                       # 최근 것부터
        if v > 0:
            n += 1
        else:
            break
    return n


def _rsi(c: list[float], n: int = 14) -> float | None:
    """RSI(와일더): 첫 n일 평균 상승·하락폭에서 시작해 (이전×(n−1) + 오늘) ÷ n 으로 이어 계산."""
    if len(c) <= n:
        return None
    d = [c[i] - c[i - 1] for i in range(1, len(c))]
    up, dn = mean(max(x, 0) for x in d[:n]), mean(max(-x, 0) for x in d[:n])
    for x in d[n:]:
        up, dn = (up * (n - 1) + max(x, 0)) / n, (dn * (n - 1) + max(-x, 0)) / n
    return 100.0 if dn == 0 else round(100 - 100 / (1 + up / dn), 1)


def analyze(x: dict, cfg: dict, hist: list[list], today: str) -> dict:
    c, v = [r["c"] for r in x["rows"]], [r["v"] or 0 for r in x["rows"]]
    last = len(c) - 1
    aligned = lambda i: all(m is not None for m in (_ma(c, 60, i),)) and \
        _ma(c, 5, i) > _ma(c, 10, i) > _ma(c, 20, i) > _ma(c, 60, i)
    align_days = 0
    for i in range(last, 58, -1):
        if aligned(i):
            align_days += 1
        else:
            break
    ma20 = _ma(c, 20, last)
    prev10 = v[-11:-1]
    vr = round(v[-1] / mean(prev10), 2) if len(prev10) == 10 and mean(prev10) > 0 else None
    ret = lambda n: round((c[-1] / c[-1 - n] - 1) * 100, 1) if len(c) > n and c[-1 - n] else None
    inv = x["inv"]
    f5 = round(sum(r["f"] * r["c"] for r in inv[:5]) / 1e8, 1) if inv else None   # 억원 (수량×종가 근사)
    o5 = round(sum(r["o"] * r["c"] for r in inv[:5]) / 1e8, 1) if inv else None
    fs, os_ = _streak([r["f"] for r in inv]), _streak([r["o"] for r in inv])
    # 컨센서스 변화: 최대 lookback일 전 기록 중 가장 오래된 것과 비교 (오늘 기록 제외)
    cut = (date.fromisoformat(today) - timedelta(days=cfg.get("consensus_lookback", 31))).isoformat()
    older = [h for h in hist if h[0] < today]
    base = next((h for h in older if h[0] >= cut), None) or (older[-1] if older else None)
    tgc = round((x["target"] / base[1] - 1) * 100, 2) if base and base[1] and x["target"] else None
    opc = round((x["op"] / base[2] - 1) * 100, 1) if base and base[2] and x["op"] and base[2] > 0 else None
    highs = [r.get("h") or r["c"] for r in x["rows"]]
    hi52 = max([v for v in (x.get("hi52"), max(highs) if highs else None) if v] or [0]) or None
    bo = cfg.get("breakout_days", 20)
    prior = highs[-bo - 1:-1]                                        # 직전 N거래일 (오늘 제외)
    rsi = _rsi(c, cfg.get("rsi_days", 14))
    # 밀리어네어 원칙: 종목 하나로 판단하는 3가지 (주도 업종·대장주는 collect()에서 전 종목을 비교해 판단)
    mc = cfg.get("millionaire") or {}
    L, rd = mc.get("ma_long", 50), mc.get("rising_days", 10)
    ma5, maL, maLp = _ma(c, 5, last), _ma(c, L, last), _ma(c, L, last - rd)
    bk, bw = mc.get("breakout_days", 20), mc.get("breakout_within", 5)
    bo_recent = any(c[i] > max(highs[i - bk:i]) for i in range(max(bk, last - bw + 1), last + 1))
    vs, vl = mc.get("vol_short", 20), mc.get("vol_long", 60)
    vtr = round(mean(v[-vs:]) / mean(v[-vl:]), 2) if len(v) >= vl and mean(v[-vl:]) > 0 else None
    h52 = round((c[-1] / hi52 - 1) * 100, 1) if hi52 else None
    # 추세추종매매 (블로그 9개 조건)
    tc = cfg.get("trend_following") or {}
    TL, TM = tc.get("ma_long", 150), tc.get("ma_mid", 50)
    maTL, maTM = _ma(c, TL, last), _ma(c, TM, last)
    up150 = 0                                                        # 150일선이 며칠 연속 올랐나
    for i in range(last, TL, -1):
        a, b = _ma(c, TL, i), _ma(c, TL, i - 1)
        if a is None or b is None or a <= b:
            break
        up150 += 1
    lows = [r.get("l") or r["c"] for r in x["rows"]]
    lo52 = min([v for v in (x.get("lo52"), min(lows) if lows else None) if v] or [0]) or None
    tvs = [c[i] * v[i] / 1e8 for i in range(len(c))]                  # 일별 거래대금(억원, 종가×거래량 근사)
    tva, tvs_n = tc.get("tv_avg_days", 50), tc.get("tv_spike_days", 120)
    tv50 = round(mean(tvs[-tva:]), 1) if len(tvs) >= tva else None
    tvmax = round(max(tvs[-tvs_n:])) if tvs else None
    shares = x["cap"] * 1e8 / c[-1] if x.get("cap") and c[-1] else None   # 상장주식 수 ≈ 시가총액 ÷ 종가
    bd = tc.get("box_days", 3)
    box = round((max(highs[-bd:]) / min(lows[-bd:]) - 1) * 100, 1) if len(lows) >= bd and min(lows[-bd:]) else None
    tf8 = all([
        x.get("cap") is not None and tc.get("cap_min", 2000) <= x["cap"] <= tc.get("cap_max", 20000),
        h52 is not None and h52 >= -tc.get("near_high", 25),
        maTL is not None and c[-1] > maTL,
        shares is not None and tc.get("shares_min", 1e7) <= shares <= tc.get("shares_max", 8e7),
        lo52 is not None and c[-1] >= lo52 * (1 + tc.get("from_low", 50) / 100),
        tv50 is not None and tv50 >= tc.get("tv_avg_min", 10),
        maTM is not None and c[-1] > maTM,
        up150 >= tc.get("ma_long_up_days", 20),
    ])
    n = cfg.get("streak_days", 5)
    flags = {
        "fo": fs >= n and os_ >= n,                                   # 외국인·기관 동시 N일 연속
        "f": fs >= n,
        "o": os_ >= n,
        "cu": bool((tgc is not None and tgc >= 0.05) or (opc is not None and opc >= 1)),
        "al": align_days > 0,
        "an": 0 < align_days <= cfg.get("align_new_days", 5),
        "vx": vr is not None and vr >= cfg.get("volume_mult", 2),
        # 52주 신고가: 마지막 거래일 고가가 52주 최고가(네이버, 당일 포함)에 닿음
        "nh": bool(hi52 and (x["rows"][-1].get("h") or c[-1]) >= hi52 * 0.999),
        "bo": len(prior) == bo and c[-1] > max(prior),               # N일 신고가 돌파 (종가 기준)
        "hot": rsi is not None and rsi >= cfg.get("rsi_hot", 70),
        "cold": rsi is not None and rsi <= cfg.get("rsi_cold", 30),
        "tv": False,                                                  # 거래대금 상위: 전 종목 순위를 매긴 뒤 collect()에서
        "mt": bool(maL and maLp and ma5 and ma20 and c[-1] > maL > maLp and ma5 > ma20 > maL),   # 밀리어네어: 추세
        "mb": bool(bo_recent or (h52 is not None and h52 >= -mc.get("near_high", 5))),               # 밀리어네어: 돌파
        "mv": vtr is not None and vtr >= mc.get("vol_ratio", 1.2),                                    # 밀리어네어: 거래량
        "tf8": tf8,                                                                                   # 추세추종: 500억 조건 뺀 8개
        "tf": tf8 and tvmax is not None and tvmax >= tc.get("tv_spike_min", 500),                     # 추세추종: 9개 모두
        "tb": box is not None and box <= tc.get("box_max", 10),                                       # 3일 박스권 폭 10% 이하
    }
    return {"c": x["code"], "n": x["name"], "m": x["mkt"], "cap": x["cap"], "px": c[-1], "ch": x["rows"][-1]["ch"],
            "d": x["rows"][-1]["d"], "fs": fs, "os": os_, "f5": f5, "o5": o5,
            "tg": x["target"], "tgc": tgc, "op": x["op"], "opc": opc,
            "up": round((x["target"] / c[-1] - 1) * 100, 1) if x["target"] and c[-1] else None,
            "al": align_days, "d20": round((c[-1] / ma20 - 1) * 100, 1) if ma20 else None, "vr": vr,
            "r5": ret(5), "r20": ret(20), "r60": ret(60), "k": flags,
            "hi52": hi52, "h52": h52,                                     # 52주 최고가 대비
            "rsi": rsi, "tv": round(c[-1] * v[-1] / 1e8),                # 거래대금(억원, 종가×거래량 근사)
            "d50": round((c[-1] / maL - 1) * 100, 1) if maL else None, "vtr": vtr,   # 50일선 이격, 거래량 추세(20일÷60일)
            "tv20": round(sum(c[i] * v[i] for i in range(last - 19, last + 1)) / 20 / 1e8) if last >= 19 else None,
            "up150": up150, "lo52": lo52, "l52": round((c[-1] / lo52 - 1) * 100, 1) if lo52 else None,   # 추세추종 지표
            "tv50": tv50, "tvmax": tvmax, "shares": round(shares) if shares else None, "box": box,
            "score": sum(flags[k] for k in ("f", "o", "cu", "al", "vx", "nh", "bo"))}


def update_history(hist: dict, code: str, today: str, target, op, keep_days: int = 45) -> list[list]:
    """목표가·이익 추정치가 바뀐 날만 기록 (용량 절약). 오래된 기록은 정리하되 기준점 하나는 남김."""
    h = hist.get(code, [])
    if target is None and op is None:
        return h
    if not h or h[-1][1:] != [target, op]:
        if h and h[-1][0] == today:
            h[-1] = [today, target, op]
        else:
            h.append([today, target, op])
    cut = (date.fromisoformat(today) - timedelta(days=keep_days)).isoformat()
    old = [r for r in h if r[0] < cut]
    h = ([old[-1]] if old else []) + [r for r in h if r[0] >= cut]
    hist[code] = h
    return h


def collect(cfg: dict, hist: dict) -> tuple[dict, dict, dict]:
    """반환: (표, 차트용 가격(상위 종목만), 갱신된 컨센서스 기록)."""
    uni = universe(cfg.get("top_n", 500), cfg.get("min_cap", 0))
    if len(uni) < 50:
        raise CollectorError(f"시가총액 순위를 충분히 받지 못함 ({len(uni)}종목)")
    ind = industries()
    with ThreadPoolExecutor(max_workers=cfg.get("workers", 6)) as ex:
        res = list(ex.map(lambda s: _safe(fetch_one, s), uni))
    ok = [r for r in res if r and len(r["rows"]) >= 61]
    fail = len(uni) - len(ok)
    # 거래정지 종목(최근 3거래일 거래량 0) 제외 — 가격이 멈춰 있어 '52주 신고가' 등으로 잘못 잡힘 (2026-12-03 금양·STX)
    halted = [x["name"] for x in ok if not any(r["v"] for r in x["rows"][-3:])]
    if halted:
        log.info("  · 거래정지로 제외: %s", ", ".join(halted))
    ok = [x for x in ok if any(r["v"] for r in x["rows"][-3:])]
    if len(ok) < len(uni) * 0.5:
        raise CollectorError(f"종목 자료를 절반 이상 못 받음 ({fail}/{len(uni)})")
    today = max(x["rows"][-1]["d"] for x in ok)
    rows = []
    for x in ok:
        h = update_history(hist, x["code"], today, x["target"], x["op"])
        r = analyze(x, cfg, h, today)
        r["ind"] = ind.get(x["ind_code"], "기타")
        rows.append(r)
    for i, r in enumerate(sorted(rows, key=lambda r: -r["tv"]), 1):  # 거래대금 순위 (스크리너 종목 안)
        r["tvr"] = i
        r["k"]["tv"] = i <= cfg.get("turnover_top", 50)
    mil_sectors = millionaire(rows, cfg.get("millionaire") or {})
    rows.sort(key=lambda r: (-r["score"], -(r["cap"] or 0)))
    # 차트(누르면 펼침)용 가격: 조건을 2개 이상 충족한 상위 80종목 + 밀리어네어 원칙 종목 (저장소 용량)
    charts = {}
    for r in [r for r in rows if r["score"] >= 2][:80] + [r for r in rows if (r["k"].get("mil") or r["k"].get("tf")) and r["score"] < 2]:
        x = next(x for x in ok if x["code"] == r["c"])
        q = x["rows"][-120:]                              # 60일 차트 + 60일 이평 계산분
        charts[r["c"]] = {"d": [z["d"] for z in q], "c": [z["c"] for z in q], "v": [z["v"] for z in q]}
    log.info("  ✓ 스크리너 %d종목 (실패 %d) · 기준일 %s · 조건 2개↑ %d종목 · 밀리어네어 원칙 %d종목 · 추세추종 %d종목(8개 %d)",
             len(rows), fail, today, sum(1 for r in rows if r["score"] >= 2), sum(1 for r in rows if r["k"].get("mil")),
             sum(1 for r in rows if r["k"].get("tf")), sum(1 for r in rows if r["k"].get("tf8")))
    log.info("  · 52주 저점(네이버) 있는 종목 %d/%d", sum(1 for x in ok if x.get("lo52")), len(ok))
    return {"as_of": today, "count": len(rows), "failed": fail, "rows": rows, "mil_sectors": mil_sectors,
            "rules": {**{k: cfg.get(k) for k in ("streak_days", "volume_mult", "align_new_days", "consensus_lookback",
                                                 "breakout_days", "turnover_top", "rsi_days", "rsi_hot", "rsi_cold")},
                      "millionaire": cfg.get("millionaire") or {}, "trend_following": cfg.get("trend_following") or {}}}, charts, hist


def millionaire(rows: list[dict], mc: dict) -> list[list]:
    """밀리어네어 원칙의 주도 업종·대장주 판단 + 5개 모두 충족(mil) 표시. 반환: 업종 순위 상위 [업종, 20일 중앙값, 60일 중앙값, 종목 수]."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r["ind"] != "기타" and r["r20"] is not None and r["r60"] is not None:
            groups.setdefault(r["ind"], []).append(r)
    sec = [(k, median(x["r20"] for x in g), median(x["r60"] for x in g), len(g))
           for k, g in groups.items() if len(g) >= mc.get("min_sector_size", 3)]
    o20 = {s[0]: i for i, s in enumerate(sorted(sec, key=lambda s: -s[1]))}
    o60 = {s[0]: i for i, s in enumerate(sorted(sec, key=lambda s: -s[2]))}
    ranked = sorted(sec, key=lambda s: ((o20[s[0]] + o60[s[0]]) / 2, -s[1]))   # 20일·60일 순위 평균
    srank = {s[0]: i + 1 for i, s in enumerate(ranked)}
    lead = set()
    for k, g in groups.items():                       # 대장주: 20일 평균 거래대금 상위 + 60일 수익률 업종 중앙값 이상
        med = median(x["r60"] for x in g)
        for x in sorted(g, key=lambda x: -(x.get("tv20") or 0))[: mc.get("leaders_per_sector", 2)]:
            if x["r60"] >= med:
                lead.add(x["c"])
    topn = mc.get("top_sectors", 6)
    for r in rows:
        k = r["k"]
        r["srank"] = srank.get(r["ind"])
        k["ms"] = bool(r["srank"] and r["srank"] <= topn)
        k["ml"] = r["c"] in lead
        k["mil"] = all(k.get(x) for x in ("mt", "mb", "mv", "ms", "ml"))
    return [[s[0], round(s[1], 1), round(s[2], 1), s[3]] for s in ranked[:topn]]


def _safe(fn, s):
    try:
        return fn(s)
    except Exception as e:  # noqa: BLE001 — 한 종목 실패는 건너뜀
        log.info("  · 스크리너 %s(%s) 건너뜀: %s", s.get("name"), s.get("code"), str(e)[:80])
        return None

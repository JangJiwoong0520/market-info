"""경제지표 해석 ('지표 한눈에') — 규칙 기반 자동 분류 (참고용).

각 지표의 최근 값을 '직전 3회 평균' 등과 비교해 금리↑ 요인(up) / 금리↓ 요인(down) / 중립(flat)으로 나누고,
시장 영향 설명·다음 발표 일정·예상치를 붙인다. 분류 이름·설명 문구는 config.yaml의 macro_view에서 바꾼다.
결과는 build.py가 manifest.json의 macro_view에 저장한다 (페이지와 일일 브리핑이 함께 읽음).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from statistics import mean

DIRS = ("up", "down", "flat")
TEXT_GROUP = {"inflation": "inflation", "wage": "inflation", "jobs": "labor", "unemployment": "labor",
              "claims": "labor", "openings": "labor", "consumption": "growth", "gdp": "growth",
              "growth": "growth", "sentiment": "growth", "expect": "expect", "curve": "curve"}
# 예상보다 높게 나오면 금리에 어느 쪽인지 (실업률·실업수당 청구는 반대)
SURPRISE_REVERSED = {"unemployment", "claims"}


def _at_or_before(series: list[list], key: str):
    ans = None
    for k, v in series:
        if k <= key:
            ans = v
        else:
            break
    return ans


def classify(typ: str, s: list[list], dec: int) -> tuple[str, dict]:
    """반환: (dir, 근거 수치). s는 [[날짜, 값], ...] (오래된 순)."""
    vals = [round(v, dec) for _, v in s]
    v = vals[-1]
    prev = vals[-2] if len(vals) > 1 else None
    a3 = round(mean(vals[-4:-1]), dec + 1) if len(vals) >= 4 else prev
    info = {"value": v, "prev": prev, "avg3": a3}
    d = "flat"
    if a3 is None:
        return d, info
    diff = v - a3
    if typ in ("inflation", "wage"):
        thr = 0.15 if typ == "inflation" else 0.1
        d = "up" if diff >= thr else "down" if diff <= -thr else "flat"
    elif typ == "jobs":                              # 비농업 고용 증감(천명)
        d = "up" if v >= max(100, a3) else "down" if (v < 50 or v < a3 - 75) else "flat"
    elif typ == "unemployment":
        low12 = min(vals[-13:-1]) if len(vals) > 2 else v
        info["low12"] = low12
        if v - low12 >= 0.5:                         # 1년 최저보다 0.5%p 이상 높음 = 고용 악화 신호
            d = "down"
        else:
            d = "up" if diff <= -0.1 else "down" if diff >= 0.1 else "flat"
    elif typ == "claims":                            # 주간: 최근 4주 평균 vs 그 전 4주 평균
        if len(vals) >= 8:
            n4, p4 = mean(vals[-4:]), mean(vals[-8:-4])
            info.update({"avg4": round(n4, 1), "prev4": round(p4, 1)})
            d = "up" if n4 <= p4 * 0.97 else "down" if n4 >= p4 * 1.03 else "flat"
    elif typ == "openings":
        d = "up" if v >= a3 * 1.03 else "down" if v <= a3 * 0.97 else "flat"
    elif typ == "consumption":                       # 소매판매 전월비
        d = "up" if v >= 0.5 else "down" if (v <= 0 or v < a3 - 0.2) else "flat"
    elif typ == "gdp":                               # 전기비 연율
        d = "up" if (v >= 2.5 or (prev is not None and v >= prev + 0.5)) else \
            "down" if (v < 1 or (prev is not None and v <= prev - 1)) else "flat"
    elif typ == "growth":
        d = "up" if diff >= 0.3 else "down" if diff <= -0.3 else "flat"
    elif typ == "sentiment":
        d = "up" if diff >= 2 else "down" if diff <= -2 else "flat"
    elif typ in ("expect", "curve"):                 # 일별: 1개월 전과 비교
        k = s[-1][0]
        m1 = _at_or_before(s, (date.fromisoformat(k) - timedelta(days=30)).isoformat())
        if m1 is not None:
            m1 = round(m1, dec)
            info["m1"] = m1
            d = "up" if v - m1 >= 0.1 else "down" if v - m1 <= -0.1 else "flat"
    return d, info


def short_name(it: dict, ind: dict) -> str:
    """칩에 쓸 짧은 이름: config의 name, 없으면 지표 이름에서 국가 표시·괄호 설명을 뺀 것."""
    if it.get("name"):
        return it["name"]
    n = re.sub(r"^(美|韓|브라질)\s*", "", ind["name"])
    return re.sub(r"\s*\(.*\)\s*$", "", n)


def period_label(k: str, cycle: str | None) -> str:
    if len(k) == 7:
        y, m = k[2:4], int(k[5:7])
        return f"{y}.{(m - 1) // 3 + 1}Q" if cycle == "Q" else f"{y}.{m:02d}"
    return f"{k[5:7]}.{k[8:10]}"


def build(cfg: dict, inds: dict, objs: dict, events: list[dict], today: date) -> dict | None:
    mv = cfg.get("macro_view") or {}
    if not mv.get("enabled"):
        return None
    countries, labels, texts = mv.get("countries", {}), mv.get("labels", {}), mv.get("texts", {})
    items = []
    for it in mv.get("items", []):
        ind, obj = inds.get(it["id"]), objs.get(it["id"]) or {}
        s = obj.get("series") or []
        if not ind or len(s) < 2:
            continue
        typ, dec = it["type"], ind.get("decimals", 2)
        d, info = classify(typ, s, dec)
        c = countries.get(it.get("country", "US"), {})
        lab = (labels.get(typ) or ["", "", ""])[DIRS.index(d)]
        tmpl = (texts.get(TEXT_GROUP.get(typ, "growth")) or ["", "", ""])[DIRS.index(d)]
        impact = tmpl.format(cb=c.get("cb", ""), rates=c.get("rates", ""), fx_up=c.get("fx_up", ""), fx_dn=c.get("fx_dn", ""))
        row = {"id": it["id"], "name": short_name(it, ind), "full": ind["name"], "flag": c.get("flag", ""),
               "country": it.get("country", "US"), "type": typ, "dir": d, "label": lab, "impact": impact,
               "date": s[-1][0], "period": period_label(s[-1][0], ind.get("cycle")), **info,
               "recent": [[period_label(k, ind.get("cycle")), round(v, dec)] for k, v in s[-6:]]}
        if it.get("target") is not None:
            row["target"] = it["target"]
            row["target_gap"] = round(info["value"] - it["target"], dec)
        if it.get("note"):
            row["note"] = it["note"]
        if it.get("schedule"):
            row["schedule"] = it["schedule"]
        # 다음 발표 (주요 일정에서 같은 지표의 가장 가까운 미래 일정) + ForexFactory 예상치(이번 주만)
        if it.get("event"):
            nxt = next((e for e in events if e.get("ind") == it["event"] and e["date"] >= today.isoformat()), None)
            if nxt:
                keys = it.get("ff")                    # 이 지표에 해당하는 ForexFactory 항목만 (없으면 전부)
                cons = [{"name": f.get("name", ""), "fc": f["fc"]} for f in (nxt.get("ff") or [])
                        if f.get("fc") and (not keys or f.get("key") in keys)]
                row["next"] = {"date": nxt["date"], "time": nxt.get("time", ""), "event": nxt["event"], "cons": cons}
                hi, lo = ("금리↓", "금리↑") if typ in SURPRISE_REVERSED else ("금리↑", "금리↓")
                row["surprise"] = f"예상 상회 시 {hi} / 하회 시 {lo}"
        items.append(row)

    us = [r for r in items if r["country"] == "US"]
    cnt = {k: sum(1 for r in items if r["dir"] == k) for k in DIRS}
    up, dn = sum(r["dir"] == "up" for r in us), sum(r["dir"] == "down" for r in us)
    if up - dn >= 2:
        head = "美 지표는 물가·경기 견조 쪽이 우세 → 금리인하 기대가 약해지기 쉬운 환경 (금리·달러 상승, 성장주 변동성 유의)."
    elif dn - up >= 2:
        head = "美 지표는 물가·경기 둔화 쪽이 우세 → 금리인하 기대가 커지기 쉬운 환경 (금리·달러 하락, 채권 우호)."
    else:
        head = "美 지표 신호가 엇갈림 → 다음 물가·고용 발표가 금리 방향을 가를 가능성."
    return {"counts": cnt, "us_counts": {"up": up, "down": dn, "flat": len(us) - up - dn},
            "headline": head, "items": items,
            "note": "최근 값과 직전 3회 평균(일별 지표는 1개월 전) 등을 비교한 규칙 기반 자동 분류 · 투자 판단 근거가 아닌 참고용"}

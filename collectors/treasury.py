"""미 재무부 일일 국채 금리 (Daily Treasury Par Yield Curve Rates).

공식 페이지: https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve
CSV(2026-12 사이트 개편 후, 2026-12-02 확인): .../interest-rates/daily-treasury-rate-archives/
  - par-yield-curve-rates-{연도}.csv  (2024년부터 연도별, 올해 파일은 매일 갱신)
  - par-yield-curve-rates-1990-2023.csv  (그 이전 묶음, 열 이름이 소문자)
  ※ 예전 주소(daily-treasury-rates.csv/{연도}/all?...)는 404
- 미국 정부 자료(공개). FRED의 DGS2·DGS10·DGS30과 같은 숫자이며, 재무부는 당일 장 마감 후 바로 올린다(FRED는 하루 늦음).
- 열 이름(예: "10 Yr")으로 찾는다 — 연도마다 열 구성이 다르다(30년물은 2002~2006년 발행 중단으로 빈칸).
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime

from .common import CollectorError, get, to_float

BASE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rate-archives/"
OLD_FILE, FIRST_YEARLY = "par-yield-curve-rates-1990-2023.csv", 2024
_cache: dict[str, list[dict]] = {}     # 한 번 실행하는 동안 파일 재사용 (2년·10년·30년이 같은 파일)


def _file(name: str) -> list[dict]:
    if name not in _cache:
        text = get(BASE + name, timeout=90).text
        if not text.lstrip().lower().startswith("date"):
            raise CollectorError(f"재무부 {name} 형식이 예상과 다름: {text[:60]!r}")
        # 열 이름을 소문자로 통일 ("10 Yr" / "10 yr")
        _cache[name] = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]
    return _cache[name]


def _year(y: int) -> list[dict]:
    if y < FIRST_YEARLY:
        return [r for r in _file(OLD_FILE) if r.get("date", "").endswith(str(y))]
    return _file(f"par-yield-curve-rates-{y}.csv")


def fetch(ind: dict, start: date, end: date) -> list[list]:
    col = ind["column"].lower()
    out = {}
    for y in range(start.year, end.year + 1):
        for row in _year(y):
            d = datetime.strptime(row["date"], "%m/%d/%Y").date()
            v = to_float(row.get(col))
            if v is not None and start <= d <= end:
                out[d.isoformat()] = v
    if not out:
        raise CollectorError(f"재무부 '{col}' 데이터 없음 ({start}~{end})")
    return sorted([k, v] for k, v in out.items())

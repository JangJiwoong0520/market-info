"""브라질 수집기.

1) 중앙은행 SGS: https://api.bcb.gov.br/dados/serie/bcdata.sgs.{코드}/dados?formato=json
   - 일별 시리즈는 한 번에 최대 10년만 조회 가능 → 5년씩 나눠 받는다.
   - Selic(432)은 다음 회의 전까지 미래 날짜가 채워져 있어 오늘 이후는 버린다.
2) 국고청 Tesouro Direto 금리 CSV (ODbL 라이선스)
   - NTN-F(Tesouro Prefixado com Juros Semestrais) 중 잔존만기가 10년에 가장 가까운 종목.
   - ⚠️ 2026-11 말부터 국고청 사이트가 GitHub 서버 접속을 막음(연결 단계에서 끊김) → 3)으로 최근일 보충
3) ANBIMA 일별 국채 시장금리 파일: https://www.anbima.com.br/informacoes/merc-sec/arqs/msAAMMDD.txt
   - 'Tx. Indicativas' = 시장 종가 기준 지표금리 (블룸버그·HTS의 브라질 국채 금리와 같은 기준, 매매에서 보는 값)
   - 최근 약 1주(영업일 6~7일)치만 받을 수 있음(오래된 날짜는 404)
   - 구분자 '@', 소수점 ',', 열: Titulo@Data Referencia@...@Data Vencimento@Tx. Compra@Tx. Venda@Tx. Indicativas@PU@...
   → 브라질 국채 10년(source: anbima): ANBIMA로 받을 수 있는 날은 전부 ANBIMA, 그 이전 과거만 국고청(2)
     (국고청은 개인 매수 금리·오전 기준이라 같은 날 종가와 수~수십 bp 차이 날 수 있음)
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

import logging

from .common import CollectorError, get, today_kst, to_float

log = logging.getLogger("market-info")

SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
CKAN = "https://www.tesourotransparente.gov.br/ckan/api/3/action/package_show"
TD_DATASET = "df56aa42-484a-4a59-8184-7676580c81e3"   # Taxas dos Títulos Ofertados pelo Tesouro Direto
# 위 데이터셋의 CSV 주소 (2026-11-30 카탈로그에서 확인). 카탈로그 조회가 끊기면 이 주소로 바로 받는다
TD_CSV = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
          "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv")
# 국고청 사이트는 GitHub 서버에서 접속이 막혀 있어 오래 기다려도 소용없음 → 짧게 시도하고 ANBIMA로 보충
TD_RETRIES = 2
ANBIMA = "https://www.anbima.com.br/informacoes/merc-sec/arqs/ms{d}.txt"
ANBIMA_TITLE = {"Tesouro Prefixado com Juros Semestrais": "NTN-F"}


def _br_date(s: str) -> date:
    return datetime.strptime(s, "%d/%m/%Y").date()


def _sgs_call(code, s: date, e: date) -> list[dict]:
    """SGS는 가끔 특정 날짜 조합에 빈 응답(HTTP 304)을 준다 → 날짜를 하루씩 옮겨 재시도."""
    one = timedelta(days=1)
    for s2, e2 in ((s, e), (s - one, e), (s + one, e), (s, e - one)):
        params = {"formato": "json", "dataInicial": s2.strftime("%d/%m/%Y"), "dataFinal": e2.strftime("%d/%m/%Y")}
        r = get(SGS.format(code=code), params=params)
        if r.status_code == 200 and r.content.strip():
            rows = r.json()
            if isinstance(rows, dict):
                raise CollectorError(f"SGS 오류: {rows}")
            return rows
    raise CollectorError(f"SGS {code}: 빈 응답 ({s}~{e})")


def fetch_sgs(ind: dict, start: date, end: date) -> list[list]:
    end = min(end, today_kst())
    monthly = ind.get("cycle") == "M"
    out, s = {}, start
    while s <= end:
        e = min(date(s.year + 5, s.month, 1), end) if not monthly else end
        rows = _sgs_call(ind["sgs"], s, e)
        for row in rows:
            d = _br_date(row["data"])
            v = to_float(row["valor"])
            if v is None or d > end:
                continue
            out[d.strftime("%Y-%m") if monthly else d.isoformat()] = v
        if monthly or e >= end:
            break
        s = date(e.year, e.month, e.day)
    return sorted([k, v] for k, v in out.items())


def _td_csv_url() -> str:
    """카탈로그에서 최신 CSV 주소를 찾는다. 카탈로그 접속이 실패하면 확인해 둔 주소(TD_CSV) 사용."""
    try:
        meta = get(CKAN, params={"id": TD_DATASET}, timeout=30, retries=1).json()
        for res in meta["result"]["resources"]:
            if res.get("format", "").upper() == "CSV":
                return res["url"]
    except Exception as e:  # noqa: BLE001
        log.info("  · 국고청 카탈로그 접속 실패(%s) → 저장해 둔 CSV 주소로 받음", str(e)[:80])
    return TD_CSV


def fetch_tesouro(ind: dict, start: date, end: date) -> list[list]:
    text = get(_td_csv_url(), timeout=180, retries=TD_RETRIES).content.decode("latin-1")   # 약 15MB
    target = ind.get("target_years", 10)
    want = ind["title_type"]
    best: dict[date, tuple[float, float]] = {}   # 기준일 → (만기와 목표의 차이, 금리)
    for row in csv.DictReader(io.StringIO(text), delimiter=";"):
        if row["Tipo Titulo"] != want:
            continue
        base = _br_date(row["Data Base"])
        if base < start or base > end:
            continue
        rate = to_float(row["Taxa Compra Manha"].replace(",", ".")) or to_float(row["Taxa Venda Manha"].replace(",", "."))
        if not rate:
            continue
        years = (_br_date(row["Data Vencimento"]) - base).days / 365.25
        gap = abs(years - target)
        if base not in best or gap < best[base][0]:
            best[base] = (gap, rate)
    return [[d.isoformat(), v[1]] for d, v in sorted(best.items())]


def fetch_anbima(ind: dict, days: int = 10) -> list[list]:
    """ANBIMA 최근 영업일 파일에서 잔존만기가 목표(10년)에 가장 가까운 종목의 지표금리."""
    code = ANBIMA_TITLE[ind["title_type"]]
    target = ind.get("target_years", 10)
    out = []
    today = today_kst()
    for i in range(days):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:                                  # 주말은 파일 없음
            continue
        try:                                                  # 공휴일·아직 안 나온 날은 404 → 건너뜀
            text = get(ANBIMA.format(d=d.strftime("%y%m%d")), timeout=30, retries=1,
                       headers={"User-Agent": "Mozilla/5.0"}).content.decode("latin-1")
        except CollectorError:
            continue
        best = None
        for line in text.splitlines():
            f = line.split("@")
            if len(f) < 8 or f[0] != code:
                continue
            base = datetime.strptime(f[1], "%Y%m%d").date()
            years = (datetime.strptime(f[4], "%Y%m%d").date() - base).days / 365.25
            rate = to_float(f[7].replace(",", "."))
            if rate and (best is None or abs(years - target) < best[0]):
                best = (abs(years - target), base, rate)
        if best:
            out.append([best[1].isoformat(), round(best[2], 4)])
    if not out:
        raise CollectorError(f"ANBIMA 최근 {days}일 파일에서 {code} 값을 찾지 못함")
    return sorted(out)


def fetch_anbima_hist(ind: dict, start: date, end: date) -> list[list]:
    """ANBIMA 지표금리(주 출처) + ANBIMA에 없는 과거만 국고청.
    - 평소(증분): start = 저장된 마지막 날(lookback_days: 0) → ANBIMA만으로 충분
    - 며칠 실패해 ANBIMA 범위보다 오래된 빈칸이 생기면 국고청으로 채워보고, 안 되면 빈칸으로 둠
    - 처음부터 다시 받기(--full)처럼 긴 과거가 필요한데 국고청이 안 되면 실패 처리 (저장된 이력을 지우지 않게)"""
    rows = fetch_anbima(ind, days=14)
    first = date.fromisoformat(rows[0][0])
    old = []
    if start < first:
        try:
            old = [r for r in fetch_tesouro(ind, start, first - timedelta(days=1)) if r[0] < rows[0][0]]
        except Exception as e:  # noqa: BLE001
            if (first - start).days > 60:
                raise CollectorError(f"과거 이력(국고청) 받기 실패 — 저장된 이력 유지: {e}") from e
            log.info("  · %s~%s 빈칸: 국고청 접속 실패(%s)", start, first - timedelta(days=1), str(e)[:60])
    return old + rows


def fetch(ind: dict, start: date, end: date) -> list[list]:
    if ind["source"] == "anbima":
        return fetch_anbima_hist(ind, start, end)
    return fetch_tesouro(ind, start, end) if ind["source"] == "tesouro" else fetch_sgs(ind, start, end)

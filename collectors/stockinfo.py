"""스크리너 종목의 기업 소개 + 최근 뉴스 제목 (종목을 누르면 상세에 표시, docs/data/screener_info.json).

출처 (2026-12-17 GitHub 서버에서 실제 호출로 형식 확인)
- KRX KIND 상장법인목록: https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13
  EUC-KR HTML 표 1개 (회사명·시장구분·종목코드·업종·주요제품·상장일·결산월·대표자명·홈페이지·지역) — 요청 1번으로 전 종목
- Yahoo Finance 영문 사업 개요: yfinance Ticker("005930.KS").info["longBusinessSummary"]
  잘 안 바뀌므로 없거나 오래된(refresh_days) 종목만 받는다
- 네이버 금융 종목 뉴스: https://m.stock.naver.com/api/news/stock/{코드}?pageSize=5&page=1
  응답 = [{total, items:[{officeName, datetime(YYYYMMDDHHMM), title, titleFull, body, mobileNewsUrl, ...}]}, ...]
  ※ 기사 본문(body)은 저장하지 않는다 (CLAUDE.md: 리포트·기사 본문 저장·게시 금지) → 제목·언론사·시각·링크만
- 네이버 '기업개요' 문구는 공개 API에 없고(integration.description = null), 원천인 WiseReport는 GitHub 서버 접속을 막음
"""
from __future__ import annotations

import html as html_lib
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from .common import get

log = logging.getLogger("market-info")
KIND_LIST = "https://kind.krx.co.kr/corpgeneral/corpList.do"
NEWS = "https://m.stock.naver.com/api/news/stock/{code}"
KIND_COLS = ["name", "mkt", "code", "ind", "prod", "listed", "fy", "ceo", "web", "region"]


def _cell(s: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def kind_list() -> dict[str, dict]:
    """종목코드 → {업종, 주요제품, 상장일, 대표자, 홈페이지}"""
    from .earnings import BROWSER

    r = get(KIND_LIST, params={"method": "download", "searchType": "13"}, headers=BROWSER, timeout=60)
    text = r.content.decode("euc-kr", "replace")
    out = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I):
        cells = [_cell(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if len(cells) < len(KIND_COLS):
            continue
        row = dict(zip(KIND_COLS, cells))
        if re.fullmatch(r"[0-9A-Z]{6}", row["code"]):
            web = row["web"]
            if web and not web.startswith("http"):
                web = "http://" + web
            out[row["code"]] = {"ind": row["ind"], "prod": row["prod"], "listed": row["listed"],
                                "ceo": row["ceo"], "web": web}
    return out


def _yahoo_summary(sym: str) -> str | None:
    import yfinance as yf

    s = (yf.Ticker(sym).info or {}).get("longBusinessSummary") or ""
    s = s.strip()
    if len(s) > 900:                                    # 너무 길면 문장 단위로 자름
        cut = s[:900].rfind(". ")
        s = s[: cut + 1] if cut > 300 else s[:900] + "…"
    return s or None


def _news(code: str, n: int) -> list[dict]:
    from .earnings import BROWSER

    j = get(NEWS.format(code=code), params={"pageSize": n, "page": 1}, headers=BROWSER, retries=1, timeout=20).json()
    out, seen = [], set()
    for grp in j or []:
        for it in (grp.get("items") or [])[:1]:         # 같은 사건 묶음에서 첫 기사만
            t = _cell(it.get("titleFull") or it.get("title") or "")
            if not t or t in seen:
                continue
            seen.add(t)
            dt = str(it.get("datetime") or "")
            url = it.get("mobileNewsUrl") or (f"https://n.news.naver.com/mnews/article/{it.get('officeId')}/{it.get('articleId')}"
                                              if it.get("officeId") and it.get("articleId") else "")
            out.append({"t": t, "o": it.get("officeName", ""), "d": f"{dt[:4]}-{dt[4:6]}-{dt[6:8]} {dt[8:10]}:{dt[10:12]}" if len(dt) >= 12 else "",
                        "u": url})
    return out[:n]


def collect(cfg: dict, rows: list[dict], old: dict) -> tuple[dict, list[str]]:
    """rows = 스크리너 표의 종목들. 반환: (screener_info 내용, 실패 메시지). 각 출처가 실패해도 지난 자료를 남긴다."""
    errors = []
    today = date.today()
    codes = [r["c"] for r in rows]
    desc = {c: v for c, v in (old.get("desc") or {}).items() if c in codes}

    # 1) KIND 상장법인목록 — 매번 1번 요청
    try:
        kind = kind_list()
        for c in codes:
            if c in kind:
                desc[c] = {**desc.get(c, {}), **kind[c]}
        log.info("  ✓ 기업 소개(KIND) %d/%d종목", sum(1 for c in codes if c in kind), len(codes))
    except Exception as e:  # noqa: BLE001
        errors.append(f"KIND 상장법인목록: {str(e)[:150]}")

    # 2) Yahoo 영문 사업 개요 — 없거나 오래된 종목만 (한 번에 max_yahoo개까지)
    stale = (today - timedelta(days=cfg.get("refresh_days", 180))).isoformat()
    todo = [r for r in rows if not desc.get(r["c"], {}).get("en_at") or desc[r["c"]]["en_at"] < stale][: cfg.get("max_yahoo", 600)]
    if todo:
        def one(r):
            sym = r["c"] + (".KQ" if r.get("m") == "코스닥" else ".KS")
            try:
                return r["c"], _yahoo_summary(sym), None
            except Exception as e:  # noqa: BLE001
                return r["c"], None, str(e)[:80]
        with ThreadPoolExecutor(max_workers=cfg.get("workers", 4)) as ex:
            res = list(ex.map(one, todo))
        got = 0
        for c, s, err in res:
            if err:
                continue                                # 다음 실행에서 다시 시도
            d = desc.setdefault(c, {})
            d["en_at"] = today.isoformat()
            if s:
                d["en"] = s
                got += 1
        fails = sum(1 for _, _, e in res if e)
        log.info("  ✓ 영문 사업 개요(Yahoo) %d건 새로 받음 (시도 %d, 실패 %d)", got, len(todo), fails)
        if fails > len(todo) * 0.5:
            errors.append(f"Yahoo 사업 개요: {fails}/{len(todo)}건 실패")

    # 3) 네이버 뉴스 제목 — 조건 충족 종목 + 시가총액 상위
    top = {r["c"] for r in sorted(rows, key=lambda r: -(r.get("cap") or 0))[: cfg.get("news_top_cap", 100)]}
    # 너무 흔한 조건(3일 박스권 등)·밀리어네어 세부 조건은 빼고, 매수 신호(충족 개수)·밀리어네어·추세추종 종목만 (2026-12-29)
    key_flags = ("mil", "tf", "tf8", "nh", "bo", "hot", "cold", "tv")
    targets = [r["c"] for r in rows if r["c"] in top or (r.get("score") or 0) >= 1 or any((r.get("k") or {}).get(f) for f in key_flags)]
    news = {}
    n = cfg.get("news_count", 5)

    def one_news(c):
        try:
            return c, _news(c, n), None
        except Exception as e:  # noqa: BLE001
            return c, None, str(e)[:80]
    with ThreadPoolExecutor(max_workers=cfg.get("workers", 4)) as ex:
        res = list(ex.map(one_news, targets))
    old_news = old.get("news") or {}
    for c, items, err in res:
        if items:
            news[c] = items
        elif err and old_news.get(c):                   # 실패하면 지난번 제목 유지
            news[c] = old_news[c]
    fails = sum(1 for _, _, e in res if e)
    log.info("  ✓ 뉴스 제목 %d종목 (대상 %d, 실패 %d)", len(news), len(targets), fails)
    if targets and fails > len(targets) * 0.5:
        errors.append(f"네이버 뉴스: {fails}/{len(targets)}건 실패")
    return {"desc": desc, "news": news}, errors

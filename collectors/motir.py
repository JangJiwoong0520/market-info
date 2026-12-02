"""산업통상부 '월간 수출입 동향' 보도자료 — 매월 1일 발표되는 잠정 수출 (20대 주요 품목).

- 보도자료 게시판: https://www.motir.go.kr/kor/article/ATCL3f49a5a8c  (제목 "YYYY년 M월 수출입 동향")
  robots.txt(2026-12-01 확인): /kor/article·/attach/down 허용 (/attach/viewer, 검색만 금지)
- 첨부 PDF의 '참고 20대 주요 수출 품목 규모 및 증감률' 표(단위: 백만 달러, %)를 읽는다.
  표 열: 전년 같은 달 · 지지난달 · 지난달 · 이번 달 (각각 금액, (증감률)), 감소는 △
- 관세청 통관 '잠정치' 기준이며 품목은 산업부 분류(MTI) → 관세청 HS 4단위 카드와 범위가 달라 숫자가 다를 수 있음
- 하루 여러 번 실행돼도 게시판 목록 1번만 보고, 새 보도자료가 있을 때만 PDF를 받는다.
"""
from __future__ import annotations

import io
import logging
import re
from datetime import date

from .common import CollectorError, get

log = logging.getLogger("market-info")
BASE = "https://www.motir.go.kr"
TITLE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*수출입\s*동향")
PAIR = re.compile(r"([\d,]+)\s*\(\s*([△\-]?[\d.]+)\s*\)")
ROW = re.compile(r"^\s*(?:\d{1,2}\s+)?(?P<name>[^\d\s(][^\s(]*)\s+(?P<rest>(?:[\d,]+\s*\(\s*[△\-]?[\d.]+\s*\)\s*){4})$")
MON = re.compile(r"[’‘'`]\s*(\d{2})\.\s*(\d{1,2})\.")


def _num(s: str) -> float:
    return float(s.replace(",", "").replace("△", "-"))


def latest_article(board: str, pages: int = 3) -> tuple[str, str, str] | None:
    """게시판 1~3페이지에서 가장 최근 'YYYY년 M월 수출입 동향' → (글 번호, 제목, 대상 월 YYYY-MM).
    매월 1일 글이 며칠 지나면 새 글에 밀려 2페이지 이후로 넘어감 (2026-12-03)."""
    for page in range(1, pages + 1):
        html = get(f"{BASE}/kor/article/{board}", params={"pageIndex": page}, timeout=30).text
        for m in re.finditer(r'/kor/article/' + board + r'/(\d+)/view[^"]*"[^>]*>(.*?)</a>', html, re.S):
            title = re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
            t = TITLE.search(title)
            if t and "10일" not in title and "20일" not in title:
                return m.group(1), title, f"{t.group(1)}-{int(t.group(2)):02d}"
    return None


def _pdf(board: str, aid: str) -> bytes:
    html = get(f"{BASE}/kor/article/{board}/{aid}/view", timeout=30).text
    links = list(dict.fromkeys(re.findall(r"(/attach/down/[0-9a-f]+/[0-9a-f]+/[0-9a-f]+)", html)))
    for a in links:                                   # 첨부 중 PDF만 (한글 파일 등은 건너뜀)
        r = get(BASE + a, timeout=90)
        if r.content[:4] == b"%PDF":
            return r.content
    raise CollectorError(f"보도자료 {aid}에서 PDF 첨부를 찾지 못함 (첨부 {len(links)}개)")


def parse_table(text: str) -> dict:
    """'20대 주요 수출 품목 규모 및 증감률' 쪽 글자 → {months:[YYYY-MM×4], rows:[{name, vals:[(억$, %)×4]}]}"""
    months = [f"20{y}-{int(m):02d}" for y, m in MON.findall(text)][:4]
    if len(months) != 4:
        raise CollectorError(f"표 머리(월)를 읽지 못함: {months}")
    rows = []
    for line in text.splitlines():
        m = ROW.match(line.strip())
        if not m:
            continue
        pairs = PAIR.findall(m.group("rest"))
        rows.append({"name": m.group("name"),
                     "vals": [(round(_num(a) / 100, 2), _num(b)) for a, b in pairs]})   # 백만$ → 억$
    if len(rows) < 15 or not any(r["name"] == "전체" for r in rows):
        raise CollectorError(f"품목 행을 충분히 읽지 못함 ({len(rows)}행)")
    return {"months": months, "rows": rows}


def fetch(cfg: dict, old: dict | None) -> dict | None:
    """새 보도자료가 있으면 읽어서 결과 dict, 이미 읽은 것이면 None."""
    board = cfg.get("board", "ATCL3f49a5a8c")
    art = latest_article(board)
    if not art:
        if old and old.get("article_id"):                # 이미 받은 자료가 있으면 실패가 아님 (새 글에 밀려 안 보일 뿐)
            log.info("  · 산업부 수출입 동향: 게시판 앞쪽에 없음 — 지난번 자료(%s) 유지", old.get("as_of"))
            return None
        raise CollectorError("게시판에서 '수출입 동향' 보도자료를 찾지 못함")
    aid, title, month = art
    if old and old.get("article_id") == aid:
        log.info("  · 산업부 수출입 동향: 새 보도자료 없음 (%s)", title)
        return None
    import pdfplumber                                 # requirements.txt

    with pdfplumber.open(io.BytesIO(_pdf(board, aid))) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if "주요 수출 품목 규모" in text:
                table = parse_table(text)
                break
        else:
            raise CollectorError("PDF에서 '20대 주요 수출 품목 규모' 표를 찾지 못함")
    if table["months"][-1] != month:
        raise CollectorError(f"표의 마지막 달({table['months'][-1]})이 제목({month})과 다름")
    log.info("  ✓ 산업부 수출입 동향 %s: 품목 %d개", month, len(table["rows"]) - 1)
    return {"article_id": aid, "title": title, "month": month,
            "url": f"{BASE}/kor/article/{board}/{aid}/view", "checked": date.today().isoformat(), **table}

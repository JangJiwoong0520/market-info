# 데이터 출처 확인 기록

> 실제 API 호출과 공식 페이지로 확인한 내용만 적는다. (확인일: 2026-11-09)
> 공개 게시: ✅ 가능 / ⚠️ 확인 필요·애매 / ❌ 불가

## 한국은행 ECOS — `https://ecos.bok.or.kr/api/StatisticSearch/{KEY}/json/kr/{시작}/{끝}/{통계표}/{주기}/{시작일}/{종료일}/{항목}`
연습용 키 `sample`(최대 10건)로 실제 호출해 확인함.

| 지표 | 통계표 | 항목코드 | 주기 | 단위 | 비고 |
|---|---|---|---|---|---|
| 한국은행 기준금리 | 722Y001 | 0101000 | D | 연% | 1999-05-06~ |
| 국고채 3년 | 817Y002 | 010200000 | D | 연% | |
| 국고채 10년 | 817Y002 | 010210000 | D | 연% | 2000-12-18~ |
| 국고채 30년 | 817Y002 | 010230000 | D | 연% | |
| 회사채 3년 (AA-) — 화면 숨김 | 817Y002 | 010300000 | D | 연% | 1995~, 개인 계산기(S-RIM)용 |
| 회사채 3년 (BBB-) — 화면 숨김 | 817Y002 | 010320000 | D | 연% | 2000-09~, 개인 계산기(S-RIM)용 |
| 원/달러(종가 15:30) | 731Y003 | 0000003 | D | 원 | 1990-03~ |
| 원/100엔(하나은행 고시) | 731Y003 | 0000006 | D | 원 | 2005-03~ |
| 코스피 | 802Y001 | 0001000 | D | 지수 | 1995~ |
| 코스닥 | 802Y001 | 0089000 | D | 지수 | 2003~ |
| 소비자물가지수(총지수) | 901Y009 | 0 | M | 지수 | 전년비는 직접 계산 |

※ 2026-12-16 변경: 전에는 731Y001(매매기준율)을 썼으나, 매매기준율은 **전 영업일 거래의 시장평균환율**이라 하루 늦게 움직임
(예: 12-15 시장은 1,322→1,344원 상승인데 매매기준율은 1,331.5→1,321.5원 하락으로 표시). 그래서 서울외환시장 15:30 종가와
하나은행 고시 환율(당일)로 바꿈. 원/달러는 그날 종가가 ECOS에 아직 없으면 Yahoo(KRW=X)로 잠정 표시 후 덮어씀.

- 공개 게시: ⚠️ ECOS 이용약관 원문 확인 필요(인증키 신청 화면에서 확인, 이용형태는 "비영리" 선택).

## 브라질 중앙은행 SGS — `https://api.bcb.gov.br/dados/serie/bcdata.sgs.{코드}/dados?formato=json&dataInicial=dd/mm/yyyy`
키 불필요. 실제 호출로 확인함. 날짜 형식은 `dd/mm/yyyy`, 값은 문자열.

| 지표 | SGS 코드 | 확인값 | 비고 |
|---|---|---|---|
| Selic 목표금리 | 432 | 13.75 | **미래 날짜(다음 회의 전까지)까지 채워져 있음 → 오늘 이후는 잘라낼 것** |
| 달러/헤알 (PTAX 매도) | 1 | 5.5013 (2026-11-06) | 원/헤알 = 원/달러 ÷ 이 값 |
| IPCA 12개월 누적 | 13522 | 4.58 (2026-09) | 월간 |

- 공개 게시: ⚠️ 중앙은행 공개 데이터. 이용조건 원문 추가 확인 예정.

## 브라질 국고청 Tesouro Direto — 금리 CSV
- 카탈로그: `https://www.tesourotransparente.gov.br/ckan/api/3/action/package_search?q=taxas tesouro direto`
- 데이터셋 "Taxas dos Títulos Ofertados pelo Tesouro Direto" → CSV(약 15MB, 전체 이력), 구분자 `;`, 소수점 `,`
- 컬럼: `Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;...`
- 10년 근사: `Tesouro Prefixado com Juros Semestrais`(NTN-F) 중 잔존만기 10년에 가장 가까운 종목 (예: 2026-11-06 기준 2037-01-01 만기, Taxa Venda 15.21)
- 공개 게시: ✅ 라이선스 ODbL(Open Data Commons) — 출처 표시 조건
- ⚠️ 2026-11-30 확인: GitHub Actions 서버에서는 국고청 사이트(www.tesourotransparente.gov.br) 접속이 막힘
  (첫 페이지까지 TLS 연결 단계에서 끊김, 11월 말부터). 다른 곳에서는 받아짐 → 과거 이력은 국고청 유지, 최근일은 아래 ANBIMA로 보충

## ANBIMA (브라질 금융시장협회) — 국채 시장금리 일별 파일 (브라질 국채 10년 주 출처, 2026-11-30부터)
- `https://www.anbima.com.br/informacoes/merc-sec/arqs/msAAMMDD.txt` (예: ms261127.txt = 2026-11-27). GitHub 서버에서 접속됨
- 구분자 `@`, 소수점 `,`. 열: `Titulo@Data Referencia@Codigo SELIC@Data Base/Emissao@Data Vencimento@Tx. Compra@Tx. Venda@Tx. Indicativas@PU@...`
- 최근 며칠치만 받을 수 있음 (1년 전·5년 전 날짜는 404) → 과거 이력은 받을 수 없음
- 같은 NTN-F 2037-01-01 종목 비교(2026-11-27): ANBIMA 지표금리 14.28 / 국고청 매수금리(오전) 14.02 → 출처가 바뀌는 날 수십 bp 차이가 날 수 있음
- `Tx. Indicativas` = 장 마감 기준 지표금리(시장 표준, 매매에서 보는 값). 가격(PU)→금리 계산식(252영업일, 반기 쿠폰 48.80885, 브라질 공휴일)으로 ANBIMA 값과 소수점 넷째 자리까지 일치 확인
- 사용 방식: ANBIMA로 받을 수 있는 날(최근 약 1주)은 전부 ANBIMA, 그 이전 과거는 국고청 (`config.yaml` br10y `source: anbima`)
- robots.txt 없음(404). 공개 게시: ⚠️ 협회 자료 — 개인 참고용 결정(2026-11-10)에 따라 사용. 문제가 되면 br10y의 `source`를 `tesouro`로 되돌림

## 브라질 중앙은행 국채 거래 자료 (검토 후 사용 안 함, 2026-11-30)
- `https://www4.bcb.gov.br/pom/demab/negociacoes/download/NegTAAAAMM.ZIP` — 월별, 2006년부터, 매일 밤 갱신, GitHub 서버에서 접속됨
- NTN-F는 금리 칸이 비어 있고 가격(PU 최소·평균·최대)만 있음. 평균가격으로 계산한 금리가 시장 종가와 크게 다름
  (2026-11-27 2037년물: 평균가격 기준 15.02% vs ANBIMA 14.28%, 가격 범위 783~863 — 레포 등 비시장 거래가 섞인 것으로 보임) → 과거 이력용으로 쓰지 않음

## 관세청 품목별 수출입실적 (공공데이터포털)
- 페이지: https://www.data.go.kr/data/15101609/openapi.do — "관세청_품목별 수출입실적 (GW)"
- 서비스 주소: `https://apis.data.go.kr/1220000/Itemtrade` (세부 오퍼레이션은 키 발급 후 확인)
- HS 2·4·6·10단위, 무료, 개발계정 자동승인, 하루 10,000건
- 공개 게시: ✅ 이용허락범위 "제한 없음"
- 필요: 공공데이터포털 회원가입 → 위 페이지에서 "활용신청"

## FRED (미국 연준 세인트루이스) — 키 필요
각 시리즈 페이지의 저작권 표시를 확인함.

| 시리즈 | 원 출처 | 공개 게시 |
|---|---|---|
| DGS10 등 국채금리, DFEDTARU | 연준(Board of Governors) | ✅ 저작권 표시 없음 |
| CPIAUCSL, PAYEMS 등 고용·물가 | 美 노동통계국(BLS) | ✅ 저작권 표시 없음 |
| DCOILWTICO (WTI) | 美 에너지정보청(EIA) | ✅ 저작권 표시 없음 |
| SP500 (S&P500) | S&P Dow Jones Indices | ❌ "사전 서면 허락 없이 어떤 형태로도 복제 금지" |
| NASDAQCOM (나스닥) | Nasdaq, Inc. | ⚠️ 저작권 표시 있음, 명시적 금지 문구는 없음 |
| CBBTCUSD (비트코인) | Coinbase | ❌ "사전 서면 허락 없이 어떤 형태로도 복제 금지" |

## Yahoo Finance (yfinance) — S&P500(^GSPC), 나스닥(^IXIC), 금(GC=F), 비트코인(BTC-USD)
- ⚠️ 개인적·비상업적 이용 조건. 공개 페이지 게시는 재배포로 볼 여지가 있음.
- **사용자 결정(2026-11-09): 개인·비상업 목적이므로 야후 데이터 사용.**
- 대응: `config.yaml`에서 지표별 `public: false`로 바꾸면 다음 실행 때 공개 JSON에서 삭제됨.

## 개인 참고용 추가 출처 (2026-11-10, 사용자 결정: 본인만 참고·배포 안 함)
| 항목 | 출처 | 비고 |
|---|---|---|
| VIX | Yahoo `^VIX` | 당일 값 |
| 美 공포·탐욕 | CNN `production.dataviz.cnn.io/index/fearandgreed/graphdata/{날짜}` | 공식 API 아님, 약 1년 이력 → 매일 누적 |
| 韓 공포·탐욕 | StockHub `stockhub.kr/api/fear-greed/history` | 최근 30일만 → 매일 누적 |
| 코인 공포·탐욕 | alternative.me `api.alternative.me/fng/` | 출처 표기 조건으로 이용 허용, 2018년~ |
| 일정 컨센서스 | ForexFactory 이번 주 내보내기 | 발표 주간만 |
| 국내 실적 일정 | KRX KIND IR 일정 (`irschedule.do`, method=searchIRScheduleSub, forward=searchirschedule_sub) | 실적·Earnings 제목만, 회사코드 5자리+0 = 종목코드 |
| 국내 영업이익 컨센서스·전년 동기 | 네이버 `m.stock.naver.com/api/stock/{코드}/finance/quarter` (FnGuide) | 억원, isConsensus=Y 열 |
| 미국 실적 일정·EPS 컨센서스 | **Yahoo Finance** 실적 캘린더 (yfinance `Calendars.get_earnings_calendar`, 2026-12-22~). 이전: Nasdaq `api.nasdaq.com/api/calendar/earnings?date=` (GitHub 서버에서 며칠째 시간 초과로 교체, config `earnings.us_source`) | 시가총액 300억 달러 이상. Yahoo엔 전년 EPS·추정 수 없음 → 회계 분기 표시 |
- 모두 `config.yaml`에서 끌 수 있음 (`public: false`, `calendar_auto.forexfactory: false`, `earnings.enabled: false`).

## 더 빠른 출처로 교체 (2026-11-10)
| 지표 | 이전 | 변경 | 이유 |
|---|---|---|---|
| 美국채 2·10·30년 | FRED DGS2·10·30 | 미 재무부 일일 금리 CSV — 2026-12 사이트 개편으로 주소 변경: `interest-rates/daily-treasury-rate-archives/par-yield-curve-rates-{연도}.csv`(2024년~) + `par-yield-curve-rates-1990-2023.csv`(열 이름 소문자), 열 "2 Yr"·"10 Yr"·"30 Yr" | FRED는 하루 늦음. 같은 날짜 값은 동일(11/5 4.84, 11/6 4.86 확인). 미국 정부 자료 |
| 美 장단기 금리차 | FRED 금리로 계산 | 재무부 금리로 계산 | 위와 같음 |
| WTI | FRED DCOILWTICO (EIA 현물) | Yahoo `CL=F` (NYMEX 선물 근월물) | EIA는 약 1주 지연. 같은 날 선물−현물 차이 2025년 이후 평균 −1.2달러 |

## 추가 지표 (2026-11-09)
- 美 장단기 금리차(10년−2년): FRED DGS10 − DGS2 직접 계산 (FRED의 T10Y2Y와 같은 정의, 원자료는 연준 H.15)
- 달러인덱스(DXY): Yahoo `DX-Y.NYB` (ICE 지수, Yahoo 조건 — `public` 스위치로 끌 수 있음)

## 컨센서스(예상치) 조사 (2026-11-09)
- ForexFactory: 공식 안내(forexfactory.com/notices)에 "일정표(calendar schedules)를 포함한 콘텐츠의 복사·재게시·재배포는 사전 허락 없이 금지" 명시.
  사이트·robots.txt 모두 자동 접속을 보안 인증으로 차단(403). 주간 내보내기 피드(nfs.faireconomy.media)도 같은 회사 콘텐츠라 같은 조건으로 판단 → **공개 페이지에 사용하지 않음**.
- Investing.com: 자동 접속 차단(403).
- 현재: `config.yaml`의 `calendar_consensus`에 직접 입력 (공개 가능한 출처 값만).

## 주요 일정 (2026-11-09 확인)
| 일정 | 출처 | 방식 |
|---|---|---|
| 美 CPI·고용·PPI·소매판매·PCE·GDP 발표일 | FRED `fred/release/dates` (release_id 10·50·46·9·54·53, `include_release_dates_with_no_data=true`) | 자동 (FRED 달력 페이지 날짜와 대조 일치) |
| 브라질 Copom | 브라질 중앙은행 달력 API `api/servico/sitebcb/calendar?lista=Reuniões do Copom` ('Day 2'가 결정일) | 자동 |
| FOMC | federalreserve.gov/monetarypolicy/fomccalendars.htm (2026·2027) | 수동 (`config.yaml`) |
| 한은 금통위 | bok.or.kr 통화정책방향 결정회의 일정 (2026년분, 2027년 미공개) | 수동 (`config.yaml`) |

- 美 발표 시각은 동부시간 08:30(FOMC 14:00) → 한국시간 자동 변환(서머타임 반영)
- 할 일: 한은 2027년 일정 공개되면 `config.yaml`에 추가

## 경제지표 추가 (FRED, 2026-12-01 시리즈 페이지·실제 값 확인)
| 지표 | 시리즈 | 원 출처 | 저작권 표시 |
|---|---|---|---|
| 시간당 임금(전년비) | CES0500000003 (pc1) | 美 노동통계국(BLS) | 없음 |
| 신규 실업수당 청구(주간) | ICSA | 美 노동부 | 없음 |
| 구인건수(JOLTS) | JTSJOL | 美 노동통계국(BLS) | 없음 |
| 산업생산(전년비) | INDPRO (pc1) | 연준 | 없음 |
| 10년 기대인플레이션 | T10YIE | 세인트루이스 연준 | "Copyrighted: Citation Required" → 출처 표시 |
| 미시간대 소비자심리 | UMCSENT | 미시간대 | ⚠️ "Copyright, University of Michigan" — 개인 참고용 결정에 따라 사용(`public` 스위치) |
- 美 CPI·근원 CPI: 2025년 10월 지수가 美 정부 셧다운으로 발표되지 않아(FRED 값 비어 있음) 2026년 10월 전년비가 계산되지 않음
- 경제지표 해석('지표 한눈에')은 위 데이터로 규칙에 따라 자동 분류한 것 (analysis.py, config.yaml macro_view)

## 산업통상부 '월간 수출입 동향' 보도자료 — 잠정 수출 (2026-12-01 확인)
- 게시판: https://www.motir.go.kr/kor/article/ATCL3f49a5a8c (보도·참고자료), 매월 1일 11:00 "YYYY년 M월 수출입 동향"
- robots.txt: `/kor/article`·`/attach/down` 허용 (`/attach/viewer`·검색만 금지). GitHub 서버에서 접속됨
- 첨부: 한글(HWPX)·PDF → PDF의 '참고 20대 주요 수출 품목 규모 및 증감률' 표(백만 달러, 전년 같은 달·지지난달·지난달·이번 달) 사용
- 관세청 통관 잠정치, 산업부 품목 분류(MTI) → 관세청 HS 4단위와 범위가 다름 (예: 반도체 '26.10 산업부 564.4억$ vs HS 8542 400.2억$)
  → 관세청 카드와 섞지 않고 별도 표로 표시. 확정치(관세청 API)는 매월 10일 전후
- 공개 게시: 정부 보도자료(공공저작물). 출처 표시

## 주요 일정 실제치 보충 — Yahoo Finance 경제지표 일정 (2026-12-22~ 기본)
- yfinance `Calendars(start, end).get_economic_events_calendar(limit=100, offset=…)` → Region, Event Time(UTC), Actual, Last 등
- FRED에서 못 구한 실제치를 발표 시각(±5분)·이름(별칭 맞춤: U Mich→UoM, Final→Revised, exFood/Energy→Core 등)·이전 값으로 찾아 채움
- 지난 약 2주치만 조회됨(발표 직후 실행에서 채우는 용도). Nasdaq이 다시 되면 config `calendar_actuals_fallback: [yahoo, nasdaq]`로 함께 사용 가능

## (이전) 주요 일정 실제치 보충 — Nasdaq 경제지표 일정 (2026-12-03 확인, 2026-12-22부터 사용 안 함)
- FRED에 없는 지표(ISM PMI: ISM이 2016년 FRED 제공 중단, 미시간대 심리 등)와 FRED가 아직 안 올린 지표의 실제치
- `https://api.nasdaq.com/api/calendar/economicevents?date=YYYY-MM-DD` (실적발표 수집과 같은 접속 방식)
  열: gmt(실제로는 미 동부 시각), country, eventName, actual, consensus, previous
- ⚠️ date=D로 부르면 미국 날짜 D-1 발표분이 나옴 (11/26 → 11/25 GDP·PCE·실업수당청구)
- ForexFactory 항목과 맞추기: 같은 발표 시각 + 같은 '이전' 값 + 이름이 가장 비슷한 줄
- ISM 공식 사이트는 로그인 필요, PR Newswire는 프로그램 접속에 수치를 주지 않아 사용하지 않음
- 개인 참고용 결정(2026-11-10)에 따른 제3자 자료. 끄려면 build.py의 actuals.attach(…, nasdaq=False)

## 기업·섹터 화면 (2026-12-03 확인, 개인 참고용 제3자 자료)
### 섹터 강세 — 섹터 ETF
- 가격: Yahoo Finance(yfinance) 일별 5년, 수익률은 수정주가(Adj Close, 배당 반영). 한국 ETF는 `코드.KS`
- 미국: SPDR 섹터 ETF(XLK·XLC·XLY·XLP·XLE·XLF·XLV·XLI·XLB·XLRE·XLU) + VanEck 반도체 SMH, 기준 SPY
- 한국: KODEX·TIGER·SOL·PLUS 섹터 ETF 24개, 기준 KODEX 200 — 코드·이름은 네이버 금융 종목 정보로 확인
- 구성 상위 종목: 미국 = yfinance `funds_data.top_holdings`, 한국 = 네이버 금융 `/api/stock/{코드}/etfAnalysis`의 etfTop10MajorConstituentAssets
### 국내주식 스크리너 — 네이버 금융 모바일 API
- 시가총액 순위 `/api/stocks/marketValue/all?page=&pageSize=100` (보통주만: ETF·ETN·우선주·스팩 제외), 업종 이름 `/api/stocks/industry`
- 종목별: 일별 시세 `/price?pageSize=60&page=1,2`(한 번에 최대 60일, 80은 HTTP 400), 투자자별 순매매 `/trend?pageSize=10`,
  목표주가 평균·업종 `/integration`(consensusInfo.priceTargetMean), 올해 영업이익 컨센서스 `/finance/annual`
- 500종목 × 5요청 ≈ 70초. 하루 한 번(한국 장 마감 15:30 후, 코스피에 새 거래일 자료가 있을 때, config screener.after)만 받음
- 컨센서스 상향: 목표가·이익 추정치가 바뀐 날만 `screener_history.json`에 쌓아 최대 31일 전과 비교 (2026-12-03부터 기록)
- KRX(pykrx)는 이제 KRX 계정 로그인이 필요해 사용하지 않음

### 스크리너 종목 기업 소개·뉴스 (`collectors/stockinfo.py` → `docs/data/screener_info.json`, 2026-12-17)
- 기업 소개: **KRX KIND 상장법인목록** `kind.krx.co.kr/corpgeneral/corpList.do?method=download&searchType=13` (EUC-KR HTML 표, 요청 1번에 전 종목: 업종·주요제품·상장일·대표자·홈페이지)
- 영문 사업 개요: **Yahoo Finance** `longBusinessSummary` (yfinance). 잘 안 바뀌어 없거나 180일 지난 종목만 다시 받음
- 뉴스: **네이버 금융** `m.stock.naver.com/api/news/stock/{코드}?pageSize=5&page=1` → **제목·언론사·시각·링크만 저장** (기사 본문 저장·게시 금지). 조건 충족 종목 + 시가총액 상위 100종목, 하루 한 번(스크리너와 함께)
- 확인했지만 못 쓴 것: 네이버 integration `description`은 일반 종목에서 null, 모바일 `front-api/stock/domestic/overview`는 404, 네이버 기업개요 원천(WiseReport)은 GitHub 서버 접속 차단
- 개인 참고용 사이트 결정(2026-11-10)에 따른 제3자 자료. 끄기: config `screener.info.enabled: false`

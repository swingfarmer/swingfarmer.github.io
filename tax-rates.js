/* 세율 공통 (086) — 세법이 바뀌면 이 파일 하나만 고치면 됨
 * 쓰는 법: 페이지에서 script 태그로 /tax-rates.js?v=N 를 페이지 스크립트보다 먼저 넣고 window.SF_TAX 를 읽는다.
 * 구간 배열: [[상한(원), 세율%], ...] 누진. 세율은 국세 기준, 지방소득세(국세의 10%)는 별도 → SF_TAX.wl(세율)로 포함값.
 * 바꾼 뒤: 이 파일 ?v= 를 쓰는 페이지 전부 올릴 것. 확인일(checked)도 고칠 것.
 * 이 파일을 쓰는 페이지: /bond/, /tax/stock-kr/, /dividend-manager/, /property/, /realestate/entity-choice/, /realestate/commercial-yield/, /tax/income/, /tax/retirement/, /tax/retirement-compare/, /severance-exec/, /salary/, /insurance4/, /tax/corp-invest/, /tax/house/, /tax/land/, /realestate/home-swap/, /stock-tools/dividend/, /finance-tools/compound/, /fire/, /tax/financial-income/, /barbell/, /paygrowth/, /landtax/, /tax/inheritance/, /tax/gift/, /tax/acquisition/, /corp-tax/, /tax/pension-deduction/, /pension/, /realestate/office-buy-vs-rent/, /realestate/jeonse-vs-buy/, /gambuk/, /tax-calendar/, /realestate/jaechohwan/, /tax/holding/ 외 (나머지 세금 페이지는 순차 이전 예정)
 */
window.SF_TAX = Object.freeze({
  year: 2027,
  checked: '2027-01-02',  // 189: 새해 점검 — 고용보험 실업급여 1.8 → 2.0%(대통령령 37053호, 2026.12.31 공포·2027.1.1 시행) 추가, 국민연금 10%·건보 7.19%·장기요양 13.90% 다시 확인, 증권거래세 2027년 변경 발표 못 찾음(0.20 그대로) / 188: 지방세법 2026.12.31 본회의 통과(기사 여러 곳) — 재산세 1주택 특례 2029년분까지. 공포문은 아직 못 봄 / 188: 지방세특례제한법 2026.12.29 본회의 통과(의안 2224184, 위원회 의결안 원문 대조) — 생애최초 40세 미만 300만·오피스텔(2027.1.1 취득분부터), 자경농민 2029까지. 185: 2026.12.22 공포 법률(법인 22148·상증 22150·소득 22151·조특 22152호) 개정문 대조 — 공익수용 감면 2028까지(landExprop.until), 생산적금융 ISA(isaProd) 추가. 법인세율·중간예납·상속증여 세율과 일괄·배우자공제는 개정 없음. 지방세 4법(생애최초·자경농민·재산세 1주택)은 12/21 행안위·법사위 통과, 본회의 전 / 177: 재산세·종부세(propHouse·jongbu·jongbuPlan·holdTax) 추가 / 160: 장특 개편(소득세법) 2026.12.2 국회 통과 → cgtPlan status '확정', 2028 보유공제 최대 20%(40 잘못)·1주택 우대 기본요건 3년 보유+2년 거주 유지(minLive 2)·다주택 2028 보유 연1% 최대 15%(ltcGen holdMax) / 150: 이월과세 giftCarry(기간·사망 배제·부당행위 기간) / 149: 건보 연도별(healthPlan·healthRule — 2027 장기요양 13.90%)·금융소득 1천만 기준(finFloor)·보수외소득 건보료(nhisOther)·개편안 공제 1천만(healthGov, 미확정) / 131: 취득세 감면·중과 입력(acq.first 생애최초·farmCut 자경농민·acqCalc firstCap·inheritOne·farmer) / 104: 고배당 적자 특례 highDivReq.lossPayout·lossDebt / 103: 재초환 부담금 rebuild, 고배당 요건 highDivReq·이월결손금 기간·장례비 한도, kor·korc 형식은 sf-fmt.js sfKor / 102: 부가세율 vat / 101: 화면 문구는 data-tx 하나로(옛 tx- 클래스 + put 방식 없앰) — 함수 경로·data-tx-a 인자·=계산식·배열(구간표) 형식 추가, wl 이 local 을 씀, cgtRule·childAge 연도 생략 = 올해 / 100: data-tx 차이 형식(-경로) / 099: 양도세 공통(fullYears·ltcHouse·ltcLand·cgtTax), 화면 문구 data-tx, personalDed·nontaxMeal / 089: 4대보험·간이세액표 자녀·퇴직소득 칸 추가 / 090: 고용보험 사업주분·고배당 분리과세·미국 배당 원천·주택·토지 양도세 추가, 양도세 정부안도 여기로(cgtPlan·cgtRule), ISA·연금 분리과세 / 092: 근로소득공제·근로소득세액공제·자녀세액공제(나이 연도별)·공익수용 감면(조특법 77) 추가, 토지 자경 5년 한도 / 092_03: 국민연금 연도별 인상(socialPlan·socialRule), 4대보험 근로자분 계산(ins4), 간이세액 근사(wageTax) 공통 함수 / 093: 상속·증여세 구간·공제(inhGift·inhDed·giftDed), 취득세(acq·acqHouseRate·acqCalc) / 094: 법인세 연도별(corpBr)·최저한세·이월결손금·기업업무추진비 한도, 연금계좌 세액공제·사적연금 분리과세, 국민연금 수급연령·조기/연기 / 094_03: 과밀억제권역 법인 취득세 중과(acqCalc capHeavy) / 094_04: 가족 간 금전대여 적정이자율(famLoan) / 095_01: 법인세 중간예납(corpInt·corpInterim·splitMax), 자동차세 연납 공제율(carPre)
  // 이자·배당 원천징수 (소득세 14% + 지방소득세 1.4%)
  interest: 15.4,
  // 금융소득 종합과세 기준 (이자+배당, 연)
  finThreshold: 20000000,
  // 종합소득세 (소득세법 55조, 2023~)
  income: [[14e6,6],[50e6,15],[88e6,24],[150e6,35],[300e6,38],[500e6,40],[1e9,42],[Infinity,45]],
  // 법인세 일반법인 (법인세법 55조, 2026.1.1 이후 시작 사업연도)
  corp: [[2e8,10],[2e10,20],[3e11,22],[Infinity,25]],
  // 성실신고대상 소규모법인 (지배주주 50% 초과 + 상시근로자 5인 미만 + 임대·이자·배당 수입 50% 이상 등)
  corpSmall: [[2e10,20],[3e11,22],[Infinity,25]],
  // 2025.12.31 이전 시작 사업연도 (094) — 일반 9/19/21/24. 성실신고 소규모법인은 2025.1.1 이후 시작 사업연도부터 2억 이하 구간 없이 19
  //   → 페이지는 SF_TAX.corpBr(사업연도 시작 연도, 소규모법인 여부)로 받는다. corpFrom 이후 = corp·corpSmall
  corpOld: [[2e8,9],[2e10,19],[3e11,21],[Infinity,24]], corpSmallOld: [[2e10,19],[3e11,21],[Infinity,24]], corpSmallFrom: 2025, corpFrom: 2026,
  // 최저한세 (조특법 132조, 094) — 중소기업 7 / 일반은 과세표준 구간 누진 100억 이하 10·1,000억 이하 12·초과 17 (중소기업 졸업 유예 구간은 단순화로 뺌)
  corpMin: {sme: 7, gen: [[1e10,10],[1e11,12],[Infinity,17]]},
  // 이월결손금 공제 한도 (법인세법 13조, 094) — 각사업연도소득의 중소기업 100 / 일반 80 %
  corpLoss: {sme: 100, gen: 80, years: 15},   // (103) years: 이월 공제 기간(2020년 이후 발생분)
  // 기업업무추진비(옛 접대비) 한도 (법인세법 25조, 094) — 기본 연 중소 3,600만·일반 1,200만(사업연도 개월 비례) + 수입금액 구간 누진 %(중소·일반 같음)
  //   100억 이하 0.3 / 500억 이하 0.2 / 초과 0.03. 부동산임대업 주업 소규모법인(성실신고 요건)은 한도 smallRent% (= 50)
  corpEnt: {sme: 36e6, gen: 12e6, br: [[1e10,0.3],[5e10,0.2],[Infinity,0.03]], smallRent: 50},
  // 지방소득세 = 국세 × 10%
  local: 0.1,
  vat: 10,   // (102) 부가가치세율 % (부가가치세법 30조) — 페이지는 SF_TAX.vat / 100
  // 해외주식 양도소득세 (지방세 포함 22%, 연 250만원 공제)
  overseasStock: {rate: 22, deduct: 2500000},
  // 증권거래세 (매도대금 대비 %, 2026.1.1 양도분부터) — 코스피는 거래세 0.05 + 농특세 0.15, 코스닥은 거래세 0.20 (087 확인)
  stockTx: {kospi: 0.20, kosdaq: 0.20},
  // 국내주식 대주주 양도소득세 (국세 %, 지방세 별도 → wl) — 과표 3억 이하 20, 초과 25 / 1년 미만 보유 30
  majorCgt: [[3e8,20],[Infinity,25]],
  majorCgtShort: 30,
  // 국내주식 양도세 기본공제 (소득세법 103조, 주식 그룹 따로 연 250만) — 099
  majorCgtDed: 2.5e6,
  // 대주주 판정 (종목별) — 평가액 50억 이상, 또는 지분율 코스피 1%·코스닥 2% 이상 (2025.9 정부가 10억 하향안 철회, 087 확인)
  majorHold: {amount: 5e9, kospiPct: 1, kosdaqPct: 2},
  // 법인 수입배당금 익금불산입률 (법인세법 18조의2, 2023~) — 지분율 20% 미만 30, 20~50% 80, 50% 이상 100. 배당기준일 현재 3개월 이상 보유. ETF·리츠 분배금은 대상 아님 (087 확인)
  divExcl: [[20,30],[50,80],[Infinity,100]],
  // 고배당기업 배당소득 분리과세 (조특법 104조의27, 2026~2028 지급 배당 한시, 090 확인) — 국세 %, 지방세 별도.
  //   2천만 이하 14 / 3억 이하 20 / 50억 이하 25 / 초과 30. 일반 금융소득 2천만 기준과 별도 계산. 선택제(종합과세가 유리하면 안 고름)
  highDiv: [[2e7,14],[3e8,20],[5e9,25],[Infinity,30]],
  //   (103) 고배당기업 요건 — 직전 연도 배당성향 payout% 이상, 또는 payoutGrow% 이상 + 이익배당금 grow% 이상 증가. 전년보다 현금배당이 줄면 안 됨.
  //   배당성향 = 현금배당만(자사주 소각 제외) ÷ 연결 지배주주 순이익 (시행령 104조의24). 적자 배당은 25%로 간주(+10% 필요), 부채비율 200% 초과면 0%
  //   (104) lossPayout: 지배주주 순이익 0 이하(적자 배당)면 배당성향을 이 값으로 간주 / lossDebt: 그때 부채비율(부채÷자본) 이 값 초과면 0%로 간주 — 시행령 104조의24
  //   (178) baseYear: 1항 2호 「직전 사업연도 배당소득이 2024년 사업연도보다 줄지 않을 것」. 관계 기관 해석(SK네트웍스 2026-04-14 공시에 인용)으로는 여기 「직전」이
  //         배당성향을 보는 해의 한 해 앞 → 2025년 실적은 2024 vs 2024라 저절로 충족, 2026년 실적은 2025 vs 2024로 봄. 거래소 KIND 고배당기업 목록과 대조함(배당이 준 7곳도 「해당」)
  highDivReq: {payout: 40, payoutGrow: 25, grow: 10, lossPayout: 25, lossDebt: 200, baseYear: 2024},
  //   (178) 주주환원형 — 위 두 가지에 더해짐(하나만 맞으면 됨). 2026.12.2 국회 통과, 「2027.12.31이 속하는 사업연도에 발생하는 배당소득」부터.
  //         주주환원율 = (이익배당 + 소각한 자기주식 취득가액) ÷ 순이익. ret% 이상, 또는 retGrow% 이상 + 환원액 grow% 이상 증가. 둘 다 이익배당이 줄지 않아야 함.
  //         첫 적용이 2027년 봄 배당인지 2027년 결산배당인지는 설명이 갈림 → 시행령·부칙 확인. 정부 방침: 새로 사서 소각한 것만 인정, 기존 보유분 제외(2027 경제정책방향) — 시행령 확정 전
  highDivNew: {ret: 40, retGrow: 25, grow: 10, from: 2027, status: '시행령 확정 전'},
  // ── 양도소득세 (090) ─────────────────────────────────────────────
  // 페이지는 숫자를 직접 쓰지 말고 SF_TAX.cgtRule('house' 또는 'land', 양도연도)로 그 해 규칙을 받아 쓴다.
  //   → 법이 바뀌면 아래 cgtHouse·cgtLand(현행) 또는 cgtPlan(예정)만 고치면 /tax/house/, /tax/land/, /realestate/home-swap/ 이 같이 바뀐다.
  //   → 2027.1.1이 되면 「지금 매도」가 자동으로 2027 규칙을 쓴다(오늘 연도로 고름).
  // 주택 현행 (2026.11, 소득세법 89·95·104조) — 1세대1주택 비과세 12억, 단기 1년 미만 70·1~2년 60(국세 %),
  //   조정대상지역 다주택 중과 2주택 +20·3주택+ +30%p (2026.5.9 유예 종료 → 5.10 양도분부터, 장특공제 배제), 기본공제 250만.
  //   ltcOne: 1세대1주택 장특공제 — 보유 3년 이상 + 거주 minLive년 이상일 때 보유 연 hold%(최대 holdMax) + 거주 연 live%(최대 liveMax), 합계 최대 max, 공제액 한도 cap
  //   ltcGen: 일반 장특공제 — mode 'hold' 보유 연 hold% / 'max' 보유·거주 중 큰 쪽 / 'live' 거주만. 보유 3년 이상부터, 최대 max
  //   basicLong: 장기거주 1주택 기본공제(0 = 없음), 조건 양도가액 longMaxPrice 이하·거주 longMinLive년 이상
  cgtHouse: {nontax: 12e8, short1: 70, short2: 60, heavy2: 20, heavy3: 30, basicDed: 2.5e6,
    basicLong: 0, longMaxPrice: 30e8, longMinLive: 10,
    ltcOne: {hold: 4, holdMax: 40, live: 4, liveMax: 40, max: 80, minLive: 2, cap: Infinity},
    ltcGen: {mode: 'hold', hold: 2, live: 0, max: 30, minLive: 0}},
  // 토지 현행 — 비사업용 가산 +10%p(장특공제 됨), 단기 1년 미만 50·1~2년 40, 8년 자경농지 세액감면 1년 1억·5년 2억(farmCap5, 조특법 69·133조, 092 — 2027.12.31 양도분까지로 1년 연장, 185), 기본공제 250만
  cgtLand: {nonBiz: 10, nonBizLtc: true, short1: 50, short2: 40, farmCap: 1e8, farmCap5: 2e8, basicDed: 2.5e6, ltcRate: 2, ltcMax: 30},
  // 예정 변경 — 2026 세제개편(2026.8.3 정부안 → 2026.12.2 국회 본회의 통과, 160 확인: 세무사회 12/3 브리핑·기사 대조, 정부안과 같은 숫자).
  //   해당 연도 이후 양도분에 현행 위로 덮어씀(누적). 시행된 해가 지나면 현행(cgtHouse·cgtLand)으로 옮겨도 됨.
  //   장기거주소득공제 한도(ltcOne.cap)는 「사람별 1년」과 「양도 물건별」 두 가지 — 공동명의는 물건 한도를 지분대로 나눔(부부 반반이면 2029년 각 5억 → 합계 10억 그대로).
  //   1주택 우대(ltcOne) 기본요건 3년 보유 + 2년 거주는 2028·2029에도 그대로(minLive 2). 공제율만 바뀜.
  cgtPlan: {
    status: '확정', note: '2026 세제개편 (소득세법 개정안 2026.12.2 국회 통과)',
    2027: {house: {heavy2: 5, heavy3: 10, basicLong: 25e6}},
    2028: {house: {heavy2: 10, heavy3: 15,
             ltcOne: {hold: 2, holdMax: 20, live: 6, liveMax: 60, max: 80, minLive: 2, cap: 20e8},
             ltcGen: {mode: 'max', hold: 1, holdMax: 15, live: 2, max: 30, minLive: 0}},
           land: {nonBiz: 20, nonBizLtc: false}},
    2029: {house: {heavy2: 20, heavy3: 30,
             ltcOne: {hold: 0, holdMax: 0, live: 8, liveMax: 80, max: 80, minLive: 2, cap: 10e8},
             ltcGen: {mode: 'live', hold: 0, live: 2, max: 30, minLive: 2}}}
  },
  // cgtRule('house'|'land', 연도) → 그 해 양도분 규칙. 결과의 plan = 예정 변경이 섞였는지, planYears = 섞인 연도들
  cgtRule: function(kind, year){
    if (year == null) year = new Date().getFullYear();   // (101) 연도 생략 = 올해 (data-tx="cgtRule.heavy2" data-tx-a='["house"]')
    var T = window.SF_TAX, base = kind === 'land' ? T.cgtLand : T.cgtHouse, r = {}, k, used = [];
    for (k in base) r[k] = base[k];
    var ys = Object.keys(T.cgtPlan).filter(function(y){ return /^\d{4}$/.test(y); }).map(Number).sort();
    for (var i = 0; i < ys.length; i++){
      var o = T.cgtPlan[ys[i]][kind];
      if (ys[i] <= year && o){ for (k in o) r[k] = o[k]; used.push(ys[i]); }
    }
    r.plan = used.length > 0; r.planYears = used; r.year = year;
    return r;
  },
  // 절세계좌 분리과세 (090) — ISA 비과세 한도 넘는 이익 9.9%(지방세 포함), 연금 수령 연금소득세(지방세 포함) 70세 미만 5.5 / 80세 미만 4.4 / 80세 이상 3.3
  // 특수관계인 금전 무상·저리 대여 (상증세법 41조의4, 시행규칙 10조의5, 094_04) — 적정이자율 rate%, 이자 차액이 연 free원 미만이면 증여 안 봄
  //   → 무이자 가능 원금 = free ÷ rate% (4.6% → 약 2억 1,739만). 2016.3 이후 4.6% 유지 (2026.6 기사까지 같은 기준 확인)
  famLoan: {rate: 4.6, free: 1e7},
  // 법인세 중간예납 (법인세법 63조·63조의2, 095_01) — 직전 기준 = (직전 산출세액 − 공제·감면 − 원천징수 − 수시부과) × 6/12
  //   가결산 = 상반기 과표 × 12/6 에 세율 → × 6/12 (corpInterim). 중소기업이 직전 기준 계산액 exempt원 미만이면 의무 없음(2023 개정 30만 → 50만)
  //   법인지방소득세는 중간예납 없음 — 확정신고(사업연도 종료 4개월 이내) 때 전액. 분납: split원 초과면 가능(splitMax)
  corpInt: {exempt: 5e5, split: 1e7},
  // 자동차세 1월 연납 공제율 % (지방세법 시행령, 2024까지 7 → 2025~ 5). 실제 공제는 남은 11개월분이라 연세액 대비 약 4.6%
  carPre: 5,
  // (185) 생산적금융 ISA (조특법 91조의29 신설, 법률 22152호, 2027.1.1 이후 가입·연장분부터, 일몰 없음) — 이자·배당 전액 비과세, 국내 상장주식·국내 주식형 펀드 등만(국내 상장 해외 ETF 안 됨).
  //   일반 ISA와 따로 가입. year 연 한도(덜 넣은 몫 이월) / total 총 한도 / minYears 그 전에 해지·인출하면 추징 / 직전 3년 안에 금융소득 종합과세 대상이면 가입 불가
  //   youthDed: 청년(19~34세 등 시행령) 납입액 소득공제 %, 연 youthDedMax까지, 직전 해 총급여 youthWage 이하 또는 종합소득금액 youthInc 이하. 연 한도·이월은 세무사회 개정세법 책자로 확인(법 개정문은 계산식이 그림)
  isaProd: {from: 2027, year: 2e7, total: 2e8, minYears: 3, youthDed: 10, youthDedMax: 2e6, youthWage: 7.5e7, youthInc: 6.3e7},
  isaSep: 9.9, pensionTax: [5.5, 4.4, 3.3],
  // 연금계좌 세액공제 (소득세법 59조의3, 094) — 연금저축 cap 600만, IRP 합산 total 900만, 연금계좌 연 납입 한도 payMax 1,800만(099). 공제율(국세 %) 총급여 wage 이하(근로소득만) 또는 종합소득금액 inc 이하 hi, 초과 lo
  //   → 지방세 포함은 SF_TAX.wl(). 페이지는 pensionCrPct(총급여)로 받음
  pensionCr: {payMax: 1.8e7, cap: 6e6, total: 9e6, hi: 15, lo: 12, wage: 5.5e7, inc: 4.5e7},
  // 사적연금 연 sepCap 넘게 받으면 종합과세 또는 sepRate% 분리과세 선택 (2024~) / 중도해지·연금외 수령 기타소득세 other% (지방세 포함, 094)
  pensionSep: {sepCap: 1.5e7, sepRate: 16.5, other: 16.5},
  // 국민연금 수령 (국민연금법 61·62·63조의2, 094) — 수급개시연령 [출생연도 상한, 나이]. 조기 1년당 early% 감액(최대 maxYears년), 연기 1년당 late% 가산(최대 maxYears년)
  npsRecv: {age: [[1952,60],[1956,61],[1960,62],[1964,63],[1968,64],[Infinity,65]], early: 6, late: 7.2, maxYears: 5},
  // 미국 배당 원천징수 (한미 조세조약, 090) — 개인은 2천만 이하면 이걸로 끝, 법인은 외국납부세액공제
  usWithhold: 15,
  // 건강보험료율 (세금은 아니지만 매년 바뀌어 같이 둠) — 2026년 7.19%, 장기요양 = 건보료의 13.14%. 직장가입자 보수 외 소득 연 2천만 초과분에 소득월액보험료(전액 본인) (087 확인)
  health: {rate: 7.19, ltc: 13.14, otherIncomeFree: 20000000, finFloor: 10000000},
  //   (149) 연도별 바뀌는 값 — 그 해부터 health 위에 덮어씀(socialPlan과 같은 방식). 페이지는 SF_TAX.healthRule(연도)로 받는다.
  //   2027: 건보료율 7.19% 동결(2026.9.8 건정심), 장기요양 = 건보료의 13.90%(2026.10.30 장기요양위원회)
  healthPlan: {2027: {rate: 7.19, ltc: 13.90}},
  //   finFloor: 보수외소득(소득월액) 계산 때 이자·배당 합계가 연 1천만 이하이면 아예 안 넣고, 넘으면 전액 넣음(국민건강보험법 시행규칙 44조, 149 확인)
  //   반영 시기: 매년 11월~다음 해 10월 보험료에 전년도 소득(1~10월은 전전년도) — 올해 소득은 내년 11월부터 1년간
  // (149) 정부 개편안(미확정) — 2026.7.23 건정심 소위에 보고: 직장가입자 보수외소득 공제 2천만 → 1천만. 시행 시기·확정 전이라 페이지에서 「개편안 적용」 체크로만
  healthGov: {otherIncomeFree: 10000000, note: '2026.7 건정심 소위 보고 개편안(미확정)'},
  // 4대보험 근로자 부담 (089 확인) — 국민연금 2026년 9.5%(근로자 4.75, 매년 1월 0.5%p씩 2033년 13%까지),
  //   기준소득월액 하한 41만·상한 659만 (2026.7~2027.6, 매년 7월 바뀜), 고용보험 근로자 0.9(2027~ 1.0 → socialPlan). 건보는 위 health(근로자 = rate/2)
  social: {nps: 4.75, npsMin: 410000, npsMax: 6590000, emp: 0.9},
  // 국민연금 근로자분 예정 인상 (092, 국민연금법 2025.3 개정 — 전체 9.5%에서 매년 1월 0.5%p씩 2033년 13%) — 그 해부터 social 위에 덮어씀(누적).
  //   페이지는 SF_TAX.socialRule(연도)로 그 해 요율을 받는다 → 2027.1.1이 되면 자동으로 5.0. 상·하한(npsMin/npsMax)은 매년 7월 고시라 미리 못 넣음(그때 social만 고칠 것)
  socialPlan: {2027: {nps: 5.0, emp: 1.0}, 2028: {nps: 5.25}, 2029: {nps: 5.5}, 2030: {nps: 5.75}, 2031: {nps: 6.0}, 2032: {nps: 6.25}, 2033: {nps: 6.5}},
  // 4대보험 사업주 부담 (090 확인) — 국민연금·건보·장기요양은 근로자와 같은 비율. 고용보험은 실업급여(근로자와 같은 비율 → socialRule().emp, 189) + 고용안정·직업능력개발(사업주만):
  //   상시근로자 150인 미만 0.25 / 150인 이상 우선지원대상기업 0.45 / 150~1,000인 미만 0.65 / 1,000인 이상·국가·지자체 0.85. 산재는 업종별(페이지 입력)
  socialEmp: {stab: {u150: 0.25, prio: 0.45, u1000: 0.65, o1000: 0.85}},
  // 근로소득 간이세액표 8~20세 자녀 월 공제 (2026.3.1 지급분부터, 089 확인) — 1명 20,830 / 2명 45,830 / 3명 이상 2명 초과 1명당 33,330 추가
  childMonthly: {one: 20830, two: 45830, extra: 33330},
  // 근로소득 기본공제(인적공제) 1인당 연 personalDed (소득세법 50조) / 식대 비과세 월 nontaxMeal (소득세법 시행령 17조의2, 2023~ 20만) — 099
  personalDed: 1.5e6, nontaxMeal: 2e5,
  // 근로소득공제 (소득세법 47조, 092 확인) — 총급여 구간별 누적 공제율 %, 공제 한도 2천만 → earnedDedAmt(총급여)
  earnedDed: {br: [[5e6,70],[15e6,40],[45e6,15],[1e8,5],[Infinity,2]], cap: 2e7},
  // 근로소득세액공제 (소득세법 59조, 092 국세청 확인) — 산출세액 130만 이하 55%, 초과분 30%. → earnedCrAmt(산출세액, 총급여)
  //   한도 lim: [총급여 상한, 시작액, (총급여 − 앞 구간 상한) × 비율 만큼 차감, 최소] — 3,300만↓ 74만 / 7천만↓ 74만−×0.008(최소 66만) / 1.2억↓ 66만−×1/2(최소 50만) / 초과 50만−×1/2(최소 20만)
  earnedCr: {base: 1.3e6, r1: 55, r2: 30, lim: [[3.3e7,74e4,0,74e4],[7e7,74e4,0.008,66e4],[1.2e8,66e4,0.5,50e4],[Infinity,50e4,0.5,20e4]]},
  // 자녀세액공제 (소득세법 59조의2, 092 확인) — 1명 25만 / 2명 55만 / 3명 이상 2명 초과 1명당 40만 (2025 귀속~). → childCrAmt(자녀 수)
  //   대상 나이(그 해 귀속 기준 이상, 20세 이하): 2026.4.21 개정 — 아동수당과 겹치지 않게 매년 1세씩 올라감 → childAge(연도)
  childCr: {one: 25e4, two: 55e4, extra: 4e5, minAge: {2025: 8, 2026: 9, 2027: 10, 2028: 11, 2029: 12, 2030: 13}},
  // 공익사업 수용·협의매수 토지 양도세 감면 (조특법 77조, 2025.1.1 양도분~, 092 확인) — 감면율 % 현금 15 / 일반채권 20 / 3년 만기특약 35 / 5년 만기특약 45.
  //   감면세액의 20% 농어촌특별세. until = 그 해 12.31 양도분까지(일몰, 연장되면 숫자만 고칠 것. 185: 법률 22152호로 2026 → 2028, 감면율·한도는 그대로). 감면 종합한도(133조) 연 2억·5년 3억(다른 감면 합산)
  landExprop: {cash: 15, bond: 20, bond3: 35, bond5: 45, rural: 20, until: 2028, capYear: 2e8, cap5: 3e8},
  // 퇴직소득세 (소득세법 48·55조, 2023~ / 089 확인)
  //   근속연수공제: [근속 상한(년), 1년당 공제(원)] — ~5년 100만, ~10년 200만, ~20년 250만, 20년 초과 300만 (누적)
  retireYear: [[5,1e6],[10,2e6],[20,2.5e6],[Infinity,3e6]],
  //   환산급여공제: [환산급여 상한(원), 공제율%] 누적 → prog(환산급여, retireConv)
  retireConv: [[8e6,100],[7e7,60],[1e8,55],[3e8,45],[Infinity,35]],
  //   퇴직금을 연금계좌로 받아 연금으로 수령 시 퇴직소득세 부과율% — 실제 수령연차 10년 이하 70, 20년 이하 60, 20년 초과 50 (50은 2026.1.1 수령분부터)
  pensionRetire: [[10,70],[20,60],[Infinity,50]],
  // ── 상속세·증여세 (093, 상증세법 26·56조 — 두 세금 구간 같음) ──────────────────
  //   2026.12.22 공포 상증세법(22150호)에서도 세율·일괄공제·배우자공제·증여재산공제는 안 바뀜(가업상속·저PBR 주식 평가만 바뀜, 185). 유산취득세·공제 확대는 시행 안 됨 → 나중에 확정되면 여기만 고치면 /tax/inheritance/·/tax/gift/ 같이 바뀜
  inhGift: [[1e8,10],[5e8,20],[1e9,30],[3e9,40],[Infinity,50]],
  //   신고세액공제 % (상속 6개월·증여 3개월 안 신고, 상증세법 69조)
  inhGiftReport: 3,
  //   상속공제 (상증세법 18~22조) — 일괄 5억 vs 기초 2억+인적공제 중 큰 쪽. 미성년: 19세까지 남은 해 × 1천만, 장애인: 기대여명 × 1천만, 65세 이상 동거가족 5천만
  //   배우자: 실제 상속분(법정상속분·30억 한도), 최소 5억. 법정지분: 배우자 1.5 : 자녀 각 1
  //   금융재산(순금융재산 = 금융재산 − 금융채무): 2천만 이하 전액 / 1억 이하 2천만 / 1억 초과 20% (한도 2억)
  inhDed: {lump: 5e8, basic: 2e8, child: 5e7, minorYear: 1e7, minorAge: 19, elderly: 5e7, disabledYear: 1e7,
           spouseMin: 5e8, spouseMax: 3e9, spouseShare: 1.5, finAll: 2e7, finFlatTo: 1e8, finRate: 20, finMax: 2e8,
           funeral: 1e7},   // (103) 장례비 공제 한도(봉안시설·자연장지 500만 별도, 상증령 9조)
  //   증여재산공제 (상증세법 53조·53조의2, 10년 합산) — 배우자 6억, 직계존속→성년 5천만·미성년 2천만, 직계비속→존속 5천만, 기타친족 1천만, 혼인·출산 1억(직계존속에게서, 2024~)
  //   세대생략(조부모→손자녀) 산출세액 30% 할증, 미성년 손자녀가 20억 넘게 받으면 40% (57조)
  // (150) 이월과세(소득세법 97조의2) — 배우자·직계존비속에게 증여받은 자산을 기간 안에 팔면 취득가 = 증여자 취득가, 보유기간 = 증여자 취득일부터,
  //   낸 증여세 중 그 자산 몫(산출세액 × 그 자산가액 ÷ 증여세 과세가액, 양도차익 한도)을 필요경비로. 이월과세 세금이 미적용보다 적으면 적용 안 함(97조의2 ②3).
  //   부동산(토지·건물·분양권 등) reFrom 이후 증여분 reYears년, 그 전 증여분 reYearsOld년 / 주식 등 stockFrom 이후 증여분 stockYears년(그 전 증여분은 이월과세 없음).
  //   증여자 배우자 사망 = 배제, 직계존비속 사망 = lineDeathFrom 이후 양도분부터 배제(2025 개정). unfairYears = 특수관계인 증여 후 양도 부당행위계산부인(101조 ②) 기간
  giftCarry: {reFrom: '2023-01-01', reYears: 10, reYearsOld: 5, stockFrom: '2025-01-01', stockYears: 1, lineDeathFrom: '2026-01-01', unfairYears: 10},
  giftDed: {spouse: 6e8, adult: 5e7, minor: 2e7, parent: 5e7, other: 1e7, marriage: 1e8, genSkip: 30, genSkipBig: 40, genSkipBigOver: 2e9},
  // ── 취득세 (093, 지방세법 11·13조의2·15조, 지방교육세 151조, 농특세법 5조) ─────────────
  //   취득세율 %. 주택 유상: 6억 이하 1, 9억 초과 3, 사이 (가액×2/3억 − 3)%. 중과: 조정 2주택 8 / 3주택 12, 비조정 3주택 8 / 4주택 12, 법인 12
  //   증여 주택 중과 12: 조정지역 + 시가표준액 3억 이상 + 증여자 다주택(1세대 1주택자가 배우자·직계존비속에게 주면 제외)
  //   오피스텔은 실제 주거용이어도 취득할 때는 주택이 아님 → 비주택 4% (주거용은 그 뒤 다른 주택 살 때 주택 수에만 들어감)
  //   지방교육세 = (표준세율 − 2%) × 20% — 주택 유상 1~3%는 취득세 × 10%, 중과는 4% 기준(0.4%)
  //   농특세 = 표준세율을 2%로 본 취득세 × 10% = 0.2%, 중과 주택은 (세율 − 2%) × 10% (8% → 0.6, 12% → 1.0). 주택은 전용 85㎡ 이하 비과세
  acq: {house: {lo: 6e8, hi: 9e8, rLo: 1, rHi: 3, heavy2: 8, heavy3: 12, gift: 3.5, giftHeavy: 12, giftHeavyMin: 3e8, inherit: 2.8, build: 2.8},
        farm: {buy: 3, gift: 3.5, inherit: 2.3, build: 2.8}, other: {buy: 4, gift: 3.5, inherit: 2.8, build: 2.8},
        base: 2, eduHeavy: 4, eduR: 20, ruralR: 10, ruralArea: 85, capMul: 3,
  //   (131) 생애최초 주택 구입 감면 (지특법 36조의3, 2028.12.31 취득분까지) — 무주택 세대가 12억 이하 주택을 유상 취득: 취득세에서 cap 공제(세액이 그 이하면 면제)
  //     capSmall: 소형주택(전용 60㎡ 이하·수도권 6억/비수도권 3억 이하·아파트 제외 공동주택·도시형·다가구 호수) 또는 인구감소지역 주택 / 지방교육세도 같은 비율로 줄어듦
  //     농특세: 85㎡ 초과면 원래 0.2% + 감면받은 취득세 × rural% (농특세법 5조), 85㎡ 이하는 없음
  //     (188) 2026.12.29 본회의 통과, 2027.1.1 이후 취득분(부칙 1·3조): youngAge세 미만은 한도 capYoung / 오피스텔도 대상(12억 이하·본인 거주, 60㎡ 이하·수도권 6억/비수도권 3억 이하는 capSmall)
  //     오피스텔은 주택이 아니라 취득세 4%에서 빼 줌. 농특세는 서민주택 비과세를 못 받는 것으로 보고 면적과 상관없이 감면분 rural% 를 더함(해석례 못 찾음 — 나오면 acqCalc의 officetel 줄만 고칠 것)
        first: {max: 12e8, cap: 2e6, capSmall: 3e6, capYoung: 3e6, youngAge: 40, rural: 20, until: 2028, newFrom: 2027},
  //   (131) 자경농민 농지 감면 (지특법 6조1항, farmUntil년 12.31까지 — 188: 3년 연장안 2026.12.29 본회의 통과) — 2년 이상 영농 농업인이 직접 경작할 농지 매매·증여: 취득세·지방교육세 farmCut% 경감, 농특세 비과세
  //     상속(지방세법 15조1항 — 감면 대상 농지·무주택 1주택): 상속 세율 − base(2.3 → 0.3, 2.8 → 0.8), 지방교육세는 특례 전 세율 기준 그대로, 농특세 없음
        farmCut: 50, farmUntil: 2029},
  //   과밀억제권역 법인 중과 (지방세법 13조2항, 094_03) — 설립·지점설치 5년 안에 권역(서울 전역·경기 일부) 부동산 취득: 취득세 = 표준세율 × capMul − 2% × 2,
  //   지방교육세도 × capMul(151조), 농특세 그대로 → 상가 4.6% → 9.4%. acqCalc({..., capHeavy: true})
  // (103) 재건축초과이익 환수 부담금 (재건축초과이익 환수법, 2024.3.27 시행) — /realestate/jaechohwan/
  //   br: 조합원 1인당 초과이익 누진 [[상한(원), 부과율%]], 첫 구간 0% = 면제 → prog(초과이익, rebuild.br)
  //   hold: 1세대 1주택 장기보유 감경 [[보유 연수 이상, 감경률%]] (준공 시점 기준 보유기간)
  rebuild: {br: [[8e7,0],[1.3e8,10],[1.8e8,20],[2.3e8,30],[2.8e8,40],[Infinity,50]], hold: [[6,10],[7,20],[8,30],[9,40],[10,50],[15,60],[20,70]]},
  // ── 보유세: 재산세(주택)·종합부동산세(주택) (177) — /tax/holding/, 🔒 목동6 계산기 ──────────────
  // 재산세 주택 (지방세법 110·111조·111조의2, 시행령 109조) — 과세표준 = 공시가격 × 공정시장가액비율 fmr%, 1세대1주택은 fmrOne 구간별 [공시가 상한, %]
  //   br 표준세율 / brOne 1주택 특례세율(공시 oneMax 이하). city 도시지역분(과세표준 대비 %) / edu 지방교육세(재산세 본세 대비 %)
  //   baseCap 과세표준상한율: 올해 과세표준은 「작년 과세표준 상당액 + 올해 과세표준 × baseCap%」를 못 넘음. 작년 상당액 = 작년 공시가격 × 올해 비율(시행령 109조의2 — 작년에 깎인 값이 아님, 179 고침)
  //   fmrOne 43~45%는 시행령이 해마다 정함(2026년분까지 확정, 2027~은 이어진다고 가정). brOne은 2026년분까지 → 2029년분까지 연장(지방세법, 2026.12.31 본회의 통과). 다음 연장은 2029년 12월에 볼 것
  propHouse: {fmr: 60, fmrOne: [[3e8,43],[6e8,44],[Infinity,45]], fmrOneSure: 2026, br: [[6e7,0.1],[1.5e8,0.15],[3e8,0.25],[Infinity,0.4]],
    brOne: [[6e7,0.05],[1.5e8,0.1],[3e8,0.2],[Infinity,0.35]], oneMax: 9e8, brOneUntil: 2029, brOneSure: 2029, city: 0.14, edu: 20, baseCap: 5},
  // 종부세 주택 개인 (종부세법 7~10조) — 2026년분 현행. 다음 해부터는 jongbuPlan이 덮어씀 → 페이지는 jongbuRule(연도)
  //   thrOne·thr 과세 기준(이하면 0) / dedLive·dedOut 1세대1주택 공제(거주·비거주) / jointLive·jointOut 부부 공동 1주택 각자 공제
  //   etcBase + etcLive × (사는 집 공시가 ÷ 합계) 그 밖 / fmr·fmrMulti 공정시장가액비율(fmrMulti = 3주택↑·조정지역 주택 보유, 1세대1주택 제외)
  //   br 2주택 이하·br3 3주택 이상 / age 고령자·term 기간 공제율 [이상, %] / holdPct·livePct 보유·거주 기간에 term의 몇 %를 주나(큰 쪽) / crMax 합계 상한 % / crCap 공제 금액 한도
  //   burden 세부담 상한 %(재산세 본세 + 종부세, 작년 대비) / rural 농특세 % / prop 재산세 중복분 뺄 때 쓰는 세율 %
  jongbu: {thrOne: 12e8, thr: 9e8, dedLive: 12e8, dedOut: 12e8, jointLive: 9e8, jointOut: 9e8, etcBase: 9e8, etcLive: 0, fmr: 60, fmrMulti: 60,
    br: [[3e8,0.5],[6e8,0.7],[12e8,1],[25e8,1.3],[50e8,1.5],[94e8,2],[Infinity,2.7]], br3: [[3e8,0.5],[6e8,0.7],[12e8,1],[25e8,2],[50e8,3],[94e8,4],[Infinity,5]],
    age: [[60,20],[65,30],[70,40]], term: [[5,20],[10,40],[15,50]], holdPct: 100, livePct: 0, crMax: 80, crCap: Infinity, burden: 150, rural: 20, prop: 0.4},
  //   2026.12.2 국회 본회의 통과(종부세법 개정안 대안). 공정시장가액비율은 법이 하한 70%만 정함 — fmr 70·fmrMulti 2028년 80은 정부 발표안, 시행령 확정 전
  jongbuPlan: {
    2027: {thrOne: 14e8, dedLive: 14e8, jointOut: 6e8, etcBase: 4e8, etcLive: 5e8, fmr: 70, fmrMulti: 70,
      br: [[3e8,0.5],[6e8,0.7],[12e8,1.3],[25e8,1.5],[50e8,2],[94e8,2.7],[Infinity,3.5]], br3: [[3e8,0.5],[6e8,0.7],[12e8,1.3],[25e8,2],[50e8,3],[94e8,4],[Infinity,5]],
      holdPct: 50, livePct: 100, crCap: 8e6},
    2028: {fmrMulti: 80, br: [[3e8,0.5],[6e8,0.7],[12e8,1.3],[25e8,2],[50e8,3],[94e8,4],[Infinity,5]], holdPct: 0, crCap: 6e6}
  },
  // corpBr(사업연도 시작 연도, 소규모 성실신고법인) → 그 해 법인세 구간
  corpBr: function(y, small){ var T=window.SF_TAX; y = y || new Date().getFullYear();
    if (y >= T.corpFrom) return small ? T.corpSmall : T.corp;
    return (small && y >= T.corpSmallFrom) ? T.corpSmallOld : T.corpOld; },
  // 최저한세 (감면 전 과세표준 기준) / 이월결손금 공제 가능액 / 기업업무추진비 한도
  corpMinTax: function(base, sme){ var m=window.SF_TAX.corpMin; if(!(base>0)) return 0; return sme ? base*m.sme/100 : window.SF_TAX.prog(base, m.gen); },
  corpLossAmt: function(inc, loss, sme){ if(!(inc>0)||!(loss>0)) return 0; return Math.min(loss, inc*window.SF_TAX.corpLoss[sme?'sme':'gen']/100); },
  corpEntLimit: function(rev, months, sme, smallRent){ var e=window.SF_TAX.corpEnt, m = months || 12;
    var lim = (sme ? e.sme : e.gen) * m / 12 + window.SF_TAX.prog(rev, e.br);
    return smallRent ? lim * e.smallRent / 100 : lim; },
  // 연금계좌 세액공제율 % (지방세 포함) — 총급여 기준
  pensionCrPct: function(wage){ var c=window.SF_TAX.pensionCr; return window.SF_TAX.wl(wage <= c.wage ? c.hi : c.lo); },
  // 국민연금 수급개시연령
  npsAge: function(birth){ var a=window.SF_TAX.npsRecv.age; for(var i=0;i<a.length;i++){ if(birth <= a[i][0]) return a[i][1]; } return 65; },
  wl: function(r){ return Math.round(r*(1+window.SF_TAX.local)*100)/100; },   // (101) 1.1 박힘 → local
  // 누진 구간 세금(국세) — prog(과표, SF_TAX.corp) 처럼 쓴다. 지방세 포함은 결과 × (1 + local)
  // 근속연수공제 — 근속연수는 1년 미만 끝수를 1년으로 올려서 넣을 것 (페이지에서 Math.ceil)
  retYearDed: function(y){ var br=window.SF_TAX.retireYear, t=0, lo=0; for(var i=0;i<br.length;i++){ var hi=br[i][0]; if(y>lo){ t += (Math.min(y,hi)-lo)*br[i][1]; } lo=hi; } return t; },
  // socialRule(연도) → 그 해 4대보험 근로자 요율 {nps, npsMin, npsMax, emp, hh(건보 근로자분), hr(건보 전체), ltc}. 연도 생략 = 올해
  socialRule: function(year){ var T=window.SF_TAX, r={}, k, y = year == null ? new Date().getFullYear() : year;
    var H = T.healthRule(y);
    for (k in T.social) r[k] = T.social[k]; r.hh = Math.round(H.rate / 2 * 10000) / 10000; r.hr = H.rate; r.ltc = H.ltc;
    var ys = Object.keys(T.socialPlan).map(Number).sort(function(a,b){return a-b;});
    for (var i = 0; i < ys.length; i++){ if (ys[i] <= y){ var o = T.socialPlan[ys[i]]; for (k in o) r[k] = o[k]; } }
    r.year = y; return r; },
  // (149) healthRule(연도, 개편안) → 그 해 건보 {rate 건보료율%, ltc 장기요양(건보료 대비 %), otherIncomeFree 보수외소득 공제, finFloor, year}. 연도 생략 = 올해, 개편안 true면 healthGov 덮어씀
  healthRule: function(year, gov){ var T=window.SF_TAX, r={}, k, y = year == null ? new Date().getFullYear() : year;
    for (k in T.health) r[k] = T.health[k];
    var ys = Object.keys(T.healthPlan).map(Number).sort(function(a,b){return a-b;});
    for (var i = 0; i < ys.length; i++){ if (ys[i] <= y){ var o = T.healthPlan[ys[i]]; for (k in o) r[k] = o[k]; } }
    if (gov) for (k in T.healthGov) if (k !== 'note') r[k] = T.healthGov[k];
    r.year = y; return r; },
  // (149) nhisOther(이자·배당 합계, 그 밖 보수외소득, {year, gov}) → 직장가입자 보수외소득 건보료(연, 원, 전액 본인)
  //   {finIn 금융소득이 들어갔나, base 반영 소득, excess 공제 넘은 부분, health 건보료, care 장기요양, total, rule}
  //   이자·배당은 finFloor(1천만) 이하면 0, 넘으면 전액. 소득평가율 100%(이자·배당·사업·임대 기준). 상한(월 450만쯤)은 안 봄
  nhisOther: function(fin, other, opt){ opt = opt || {}; var H = window.SF_TAX.healthRule(opt.year, opt.gov);
    fin = Math.max(0, +fin || 0); other = Math.max(0, +other || 0);
    var finIn = fin > H.finFloor, base = (finIn ? fin : 0) + other, ex = Math.max(0, base - H.otherIncomeFree),
        h = ex * H.rate / 100, c = h * H.ltc / 100;
    return {finIn: finIn, base: base, excess: ex, health: h, care: c, total: h + c, rule: H}; },
  // ins4(비과세 뺀 월급, 연도, 요율 덮어쓰기) → 4대보험 근로자분 월액 {base(국민연금 기준소득월액), pension, health, care, employ, total, rate}
  //   국민연금은 상·하한으로 자른 뒤 요율, 급여 0이면 0. 사업주분 국민연금·건보·장기요양은 같은 금액(고용보험만 다름 → socialEmp)
  ins4: function(wage, year, over){ var s = window.SF_TAX.socialRule(year), k; if (over) for (k in over) if (over[k] != null) s[k] = over[k];
    var b = wage > 0 ? Math.min(s.npsMax, Math.max(s.npsMin, wage)) : 0, p = b * s.nps / 100, h = wage * s.hh / 100, c = h * s.ltc / 100, e = wage * s.emp / 100;
    return {base: b, pension: p, health: h, care: c, employ: e, total: p + h + c + e, rate: s}; },
  // 간이세액표 자녀 공제 월액 (childMonthly)
  childMonAmt: function(n){ var c = window.SF_TAX.childMonthly; n = parseInt(n,10) || 0; if (n <= 0) return 0; if (n === 1) return c.one; return c.two + (n - 2) * c.extra; },
  // (181) 매달 떼는 소득세는 /wage-table.js 의 SF_WAGE.tax (국세청 간이세액표 그대로)
  earnedDedAmt: function(g){ var T=window.SF_TAX; if(!(g>0)) return 0; return Math.min(T.prog(g, T.earnedDed.br), T.earnedDed.cap); },
  earnedCrAmt: function(tax, g){ var c=window.SF_TAX.earnedCr, lo=0, cap=0, cr; if(!(tax>0)) return 0;
    cr = tax <= c.base ? tax*c.r1/100 : c.base*c.r1/100 + (tax-c.base)*c.r2/100;
    for(var i=0;i<c.lim.length;i++){ var L=c.lim[i]; if(g <= L[0]){ cap = Math.max(L[3], L[1] - (g-lo)*L[2]); break; } lo=L[0]; }
    return Math.min(cr, cap); },
  childCrAmt: function(n){ var c=window.SF_TAX.childCr; n=parseInt(n,10)||0; if(n<=0) return 0; if(n===1) return c.one; return c.two + (n-2)*c.extra; },
  childAge: function(y){ if (y == null) y = new Date().getFullYear(); var m=window.SF_TAX.childCr.minAge, ks=Object.keys(m).map(Number).sort(function(a,b){return a-b;}), r=m[ks[0]]; for(var i=0;i<ks.length;i++){ if(ks[i]<=y) r=m[ks[i]]; } return r; },
  // 상속세·증여세 산출세액(국세, 지방세 없음) — 과세표준 → 10~50% 누진
  inhGiftTax: function(base){ var T=window.SF_TAX; return T.prog(base, T.inhGift); },
  // 금융재산 상속공제 (순금융재산)
  finDedAmt: function(net){ var d=window.SF_TAX.inhDed; if(!(net>0)) return 0; if(net<=d.finAll) return net; if(net<=d.finFlatTo) return d.finAll; return Math.min(net*d.finRate/100, d.finMax); },
  // 배우자 상속공제 — actual 실제 상속분, base 법정상속분 계산 기준(상속재산 − 채무), kids 자녀 수(0이면 배우자 지분 100%로 봄)
  spouseDedAmt: function(actual, base, kids){ var d=window.SF_TAX.inhDed, k=parseInt(kids,10)||0, legal = k>0 ? Math.max(0,base)*d.spouseShare/(d.spouseShare+k) : Math.max(0,base);
    return Math.max(d.spouseMin, Math.min(Math.max(0,actual), legal, d.spouseMax)); },
  // 주택 취득세율 % (매매) — price 취득가액, houses 취득 후 주택 수, reg 조정대상지역, corp 법인
  acqHouseRate: function(price, houses, reg, corp){ var a=window.SF_TAX.acq.house, n=parseInt(houses,10)||1;
    if (corp) return a.heavy3;
    if (n >= 4 || (n === 3 && reg)) return a.heavy3;
    if (n === 3 || (n === 2 && reg)) return a.heavy2;
    if (price <= a.lo) return a.rLo; if (price > a.hi) return a.rHi;
    return a.rLo + (price - a.lo) / (a.hi - a.lo) * (a.rHi - a.rLo); },
  // acqCalc({kind:'house'|'farm'|'other', type:'buy'|'gift'|'inherit'|'build', price, area(㎡), houses, reg, corp, giftHeavy})
  //   → {rate, eduRate, ruralRate(%), totalRate, acq, edu, rural, total, heavy, cut}. capHeavy: 비주택 과밀억제권역 법인 중과. giftHeavy: 주택 증여 중과 요건(증여자 다주택·3억 이상·조정) 충족 여부를 페이지가 판정해서 넘김
  //   (131) firstCap: 생애최초 감면 한도(원, 0·없음 = 안 함 — 주택 또는 officetel:true·매매·중과 아님·12억 이하일 때만 적용) → acq 는 공제 뒤 세액, cut = 공제액, 세율(%) 칸은 공제 전
  //         inheritOne: 무주택 세대 1주택 상속(주택·상속) / farmer: 자경농민(농지 매매·증여·상속)
  acqCalc: function(o){ var A=window.SF_TAX.acq, kind=o.kind||'other', type=o.type||'buy', p=o.price||0, rate, heavy=false, edu, rural, std;
    if (kind === 'house'){
      if (type === 'buy'){ rate = window.SF_TAX.acqHouseRate(p, o.houses, o.reg, o.corp); heavy = rate >= A.house.heavy2; }
      else if (type === 'gift'){ heavy = !!o.giftHeavy; rate = heavy ? A.house.giftHeavy : A.house.gift; }
      else rate = A.house[type];
      if (heavy) edu = (A.eduHeavy - A.base) * A.eduR / 100;
      else if (type === 'buy') edu = rate / 10;
      else edu = (rate - A.base) * A.eduR / 100;
      rural = (o.area > A.ruralArea) ? (heavy ? (rate - A.base) * A.ruralR / 100 : A.base * A.ruralR / 100) : 0;
    } else {
      std = A[kind === 'farm' ? 'farm' : 'other'][type];
      edu = (std - A.base) * A.eduR / 100; rural = A.base * A.ruralR / 100; rate = std;
      if (o.capHeavy){ rate = std * A.capMul - A.base * 2; edu = edu * A.capMul; heavy = true; }
      else if (o.farmer && kind === 'farm'){
        if (type === 'inherit'){ rate = Math.round((std - A.base) * 1e6) / 1e6; rural = 0; }
        else if (type === 'buy' || type === 'gift'){ rate = std * (100 - A.farmCut) / 100; edu = edu * (100 - A.farmCut) / 100; rural = 0; }
      }
    }
    if (kind === 'house' && type === 'inherit' && o.inheritOne){ rate = Math.round((A.house.inherit - A.base) * 1e6) / 1e6; rural = 0; }
    edu = Math.round(edu * 1e6) / 1e6; rural = Math.round(rural * 1e6) / 1e6;
    var acq = p * rate / 100, e = p * edu / 100, r = p * rural / 100, cut = 0;
    if (o.firstCap > 0 && (kind === 'house' || (kind === 'other' && o.officetel)) && type === 'buy' && !heavy && p <= A.first.max && acq > 0){
      cut = Math.min(acq, o.firstCap); e = e * (acq - cut) / acq;
      if (kind !== 'house' || o.area > A.ruralArea) r += cut * A.first.rural / 100;
      acq -= cut;
    }
    return {rate: rate, eduRate: edu, ruralRate: rural, totalRate: Math.round((rate + edu + rural) * 1e6) / 1e6, acq: acq, edu: e, rural: r, total: acq + e + r, heavy: heavy, cut: cut}; },
  // corpInterim(상반기 과표, 구간) → 가결산 중간예납 산출세액(국세). 6개월 기준: 연환산 × 2 → 세율 → ÷ 2
  corpInterim: function(half, br){ if(!(half>0)) return 0; return window.SF_TAX.prog(half*2, br)/2; },
  // splitMax(납부세액) → 분납 가능한 최대 금액 (국세: split 초과 ~ 2×split 이하는 초과분, 그보다 크면 50% 이하)
  splitMax: function(tax){ var k=window.SF_TAX.corpInt.split; if(!(tax>k)) return 0; return tax <= 2*k ? tax-k : Math.floor(tax/2); },
  // ── 금융소득종합과세 (099) — /tax/corp-invest/, /dividend-manager/, /realestate/entity-choice/ 가 같이 씀 ──
  // finNat() 금융소득 원천징수 국세율 % (15.4 → 14)
  finNat: function(){ var T = window.SF_TAX; return Math.round(T.interest / (1 + T.local) * 1e6) / 1e6; },
  // finCompTax(금융소득, 다른 종합소득 과세표준) → 금융소득 때문에 늘어나는 국세 (지방세는 × (1 + local))
  //   기준(finThreshold) 이하: 금융소득 × 14% / 넘으면 비교과세(소득세법 62조) = max(다른 소득 + 초과분 누진 + 기준 × 14%, 다른 소득 누진 + 금융소득 전체 × 14%) − 다른 소득 누진
  //   배당 Gross-up·배당세액공제는 뺀 단순화
  finCompTax: function(F, other){ var T = window.SF_TAX, th = T.finThreshold, r = T.finNat() / 100, o = Math.max(0, other || 0);
    if (!(F > 0)) return 0; if (F <= th) return F * r;
    var base = T.prog(o, T.income); return Math.max(T.prog(o + F - th, T.income) + th * r, base + F * r) - base; },
  // ── 양도세 공통 계산 (099) — /tax/house/, /tax/land/, /realestate/home-swap/, /landtax/ 가 같이 씀 ──
  // fullYears(시작일, 끝날) 만 년수 (달력 기준, 끝수 버림) — 장특공제·단기세율·비과세 2년은 「몇 년 이상 보유」라서
  fullYears: function(a, b){ if (!a || !b || b <= a) return 0; var y = b.getFullYear() - a.getFullYear();
    if (b.getMonth() < a.getMonth() || (b.getMonth() === a.getMonth() && b.getDate() < a.getDate())) y--; return Math.max(0, y); },
  // ltcHouse(규칙 R = cgtRule('house', 연도), 보유 만 년수, 거주 만 년수, 1주택 장특 대상(비과세 요건 충족), 중과 여부)
  //   → {rate(0~1), cap(공제액 한도), kind: 'heavy'|'one'|'short'|'hold'|'max'|'live', h, l(1주택 보유·거주분 0~1)}
  ltcHouse: function(R, holdY, liveY, isOne, heavy){ var O = R.ltcOne, G = R.ltcGen, r;
    if (heavy) return {rate: 0, cap: Infinity, kind: 'heavy'};
    if (isOne && holdY >= 3 && liveY >= O.minLive){ var h = Math.min(O.holdMax, holdY * O.hold) / 100, l = Math.min(O.liveMax, liveY * O.live) / 100;
      return {rate: Math.min(O.max / 100, h + l), cap: O.cap, kind: 'one', h: h, l: l}; }
    if (holdY < 3) return {rate: 0, cap: Infinity, kind: 'short'};
    if (G.mode === 'hold') r = Math.min(G.max, holdY * G.hold) / 100;
    else if (G.mode === 'max') r = Math.min(G.max, Math.max(Math.min(holdY * G.hold, G.holdMax || G.max), liveY * G.live)) / 100;   // (160) 2028 다주택 보유 연 1% 최대 15%
    else r = liveY >= G.minLive ? Math.min(G.max, liveY * G.live) / 100 : 0;
    return {rate: r, cap: Infinity, kind: G.mode}; },
  // ltcLand(규칙 R = cgtRule('land', 연도), 보유 만 년수, 비사업용) → 공제율 0~1 (보유 3년부터 연 ltcRate%, 최대 ltcMax%, 비사업용은 nonBizLtc가 false면 0)
  ltcLand: function(R, holdY, nonBiz){ if (nonBiz && !R.nonBizLtc) return 0; return holdY >= 3 ? Math.min(Math.floor(holdY) * R.ltcRate, R.ltcMax) / 100 : 0; },
  // cgtTax(규칙 R, 과세표준, 보유 만 년수, 가산 %p(중과·비사업용, 없으면 0)) → 양도세 산출세액(국세) {tax, basic(기본세율 세액), kind: 'basic'|'short'|'add', short(단기세율 %)}
  //   단기보유는 기본세율 대신 단기세율(소득세법 104조 1항 2·3호). 가산(중과·비사업용)과 겹치면 둘 중 큰 세액(같은 항 후단, 국세청 세율표 「경합」).
  cgtTax: function(R, base, holdY, add){ var T = window.SF_TAX, b = T.prog(base, T.income), sr = holdY < 1 ? R.short1 : (holdY < 2 ? R.short2 : 0),
      st = sr ? Math.max(0, base) * sr / 100 : b, at = add ? b + Math.max(0, base) * add / 100 : -1;
    if (at > st) return {tax: at, basic: b, kind: 'add', short: sr};
    return {tax: st, basic: b, kind: sr ? 'short' : 'basic', short: sr}; },
  // ── 보유세 계산 (177) ──
  jongbuRule: function(year){ var T = window.SF_TAX, r = {}, k, y = year == null ? new Date().getFullYear() : year;
    for (k in T.jongbu) r[k] = T.jongbu[k];
    Object.keys(T.jongbuPlan).map(Number).sort(function(a,b){return a-b;}).forEach(function(p){ if (p <= y) for (var q in T.jongbuPlan[p]) r[q] = T.jongbuPlan[p][q]; });
    r.year = y; return r; },
  // propTax(공시가격, {year, one 1세대1주택, prevPrice 작년 공시가격(없으면 상한 안 봄), city false면 도시지역분 없음, oneFmr false면 1주택도 fmr 60%})
  //   → {fmr, raw 상한 전 과세표준, base, capped, special 특례세율, main 본세, city, edu, total}
  propTax: function(price, o){ o = o || {}; var T = window.SF_TAX, P = T.propHouse, f = P.fmr, i, y = o.year || new Date().getFullYear(); price = Math.max(0, +price || 0);
    if (o.one && o.oneFmr !== false) for (i = 0; i < P.fmrOne.length; i++) if (price <= P.fmrOne[i][0]){ f = P.fmrOne[i][1]; break; }
    var raw = price * f / 100, base = o.prevPrice > 0 ? Math.min(raw, o.prevPrice * f / 100 + raw * P.baseCap / 100) : raw,
        sp = !!o.one && price <= P.oneMax && y <= P.brOneUntil, main = T.prog(base, sp ? P.brOne : P.br), c = o.city === false ? 0 : base * P.city / 100, e = main * P.edu / 100;
    return {fmr: f, raw: raw, base: base, capped: base < raw - 0.5, special: sp, main: main, city: c, edu: e, total: main + c + e}; },
  // jongbuCalc — 한 사람(또는 1세대1주택 특례)의 한 해 종부세, 세부담 상한 전
  //   {year, kind: 'one' 1세대1주택 | 'joint' 부부 공동 각자 | 'etc' 그 밖, sum 내 몫 공시 합계, liveSum 그중 사는 집, count 주택 수, adj 조정지역 주택 보유, living 거주 중,
  //    age, hold, live(만 년수), main 내 몫 재산세 본세, propFmr 재산세 공정시장가액비율 %}
  //   재산세 중복분 = 재산세 본세 × (종부세 과세표준 × 재산세 비율 × 0.4%) ÷ (공시 합계 × 재산세 비율에 표준세율) — 시행규칙 서식 계산식
  jongbuCalc: function(o){ var T = window.SF_TAX, R = T.jongbuRule(o.year), one = o.kind === 'one', S = Math.max(0, o.sum || 0), r = {rule: R, sum: S, thr: one ? R.thrOne : R.thr};
    r.ded = one ? (o.living ? R.dedLive : R.dedOut) : o.kind === 'joint' ? (o.living ? R.jointLive : R.jointOut) : R.etcBase + (S > 0 ? R.etcLive * Math.min(1, (o.liveSum || 0) / S) : 0);
    r.fmr = (!one && o.kind !== 'joint' && (o.count >= 3 || o.adj)) ? R.fmrMulti : R.fmr;
    r.base = S > r.thr ? Math.max(0, S - r.ded) * r.fmr / 100 : 0;
    r.gross = T.prog(r.base, o.count >= 3 ? R.br3 : R.br);
    var std = T.prog(S * o.propFmr / 100, T.propHouse.br);
    r.dup = std > 0 ? Math.min(r.gross, (o.main || 0) * Math.min(1, r.base * o.propFmr / 100 * R.prop / 100 / std)) : 0;
    r.after = r.gross - r.dup;
    function pick(t, v){ var x = 0; t.forEach(function(a){ if (v >= a[0]) x = a[1]; }); return x; }
    r.ageR = one ? pick(R.age, o.age || 0) : 0; r.termR = one ? Math.max(pick(R.term, o.hold || 0) * R.holdPct, pick(R.term, o.live || 0) * R.livePct) / 100 : 0;
    r.crR = Math.min(R.crMax, r.ageR + r.termR); r.crRaw = r.after * r.crR / 100; r.cr = Math.min(r.crRaw, R.crCap); r.crCapped = r.crRaw > R.crCap;
    r.net = r.after - r.cr; return r; },
  // holdTax(o, 연도) → 그 해 보유세 전체. 작년 값(세부담 상한·과세표준상한)은 o.from 해부터 차례로 계산
  //   o: {type 'one'|'joint'|'etc', price(집 번호, 연도) → 공시가격, homes: [{share 내 지분 %, live 사는 집}], from 첫 해, base 나이·보유·거주의 기준 연도,
  //       age, hold, live, living(1주택에 지금 거주), adj, city, fmrEnd(이 해부터 1주택 재산세 비율 특례가 끝난다고 볼 때), method 'auto'|'each'|'one'(공동명의)}
  //   → {year, sum(집값 합, 내 몫), prop:{main, city, edu, total, homes}, jb(종부세 계산 과정), jbEach·jbOne(공동명의 두 방식), burdenCut, jongbu, rural, total, method}
  holdTax: function(o, year){ var T = window.SF_TAX, H = o.homes && o.homes.length ? o.homes : [{share: 100, live: !!o.living}], isOne = o.type !== 'etc', prev = null, out = null, y;
    function sharp(h){ return Math.max(0, Math.min(100, h.share == null ? 100 : +h.share)) / 100; }
    function burden(main, net, pm, pn, R){ var lim = (pm + pn) * R.burden / 100; return pm + pn > 0 ? Math.min(net, Math.max(0, main + net - lim)) : 0; }
    for (y = o.from; y <= year; y++){
      var d = y - o.base, pr = {main: 0, city: 0, edu: 0, total: 0, homes: []}, sum = 0, liveSum = 0, n = 0;
      H.forEach(function(h, i){ var p = Math.max(0, +o.price(i, y) || 0), t = T.propTax(p, {year: y, one: isOne, prevPrice: y > o.from ? +o.price(i, y - 1) || 0 : 0, city: o.city, oneFmr: !(o.fmrEnd && y >= o.fmrEnd)}), s = o.type === 'etc' ? sharp(h) : 1;
        if (p <= 0) return; n++;
        pr.main += t.main * s; pr.city += t.city * s; pr.edu += t.edu * s; pr.total += t.total * s; pr.homes.push(t); sum += p * s; if (h.live) liveSum += p * s; });
      var living = !!o.living, yr = {age: (o.age || 0) + d, hold: Math.max(0, (o.hold || 0) + d), live: Math.max(0, (o.live || 0) + (living ? d : 0))},
          c = {year: y, living: living, count: n, adj: !!o.adj, age: yr.age, hold: yr.hold, live: yr.live, propFmr: pr.homes.length ? pr.homes[0].fmr : T.propHouse.fmr},
          R = T.jongbuRule(y), pp = prev && prev.prop.main, cur = {year: y, sum: sum, prop: pr, who: yr, method: o.type};
      function mk(kind, w){ var q = {}; for (var k in c) q[k] = c[k]; q.kind = kind; q.sum = sum * w; q.liveSum = liveSum * w; q.main = pr.main * w; return T.jongbuCalc(q); }
      if (o.type === 'joint'){
        var sh = sharp(H[0]), a = [mk('joint', sh), mk('joint', 1 - sh)], one = mk('one', 1),
            ce = prev ? burden(pr.main * sh, a[0].net, pp * sh, prev.raw.each[0], R) + burden(pr.main * (1 - sh), a[1].net, pp * (1 - sh), prev.raw.each[1], R) : 0, co = prev ? burden(pr.main, one.net, pp, prev.raw.one, R) : 0,
            te = a[0].net + a[1].net - ce, to = one.net - co, useOne = o.method === 'one' || (o.method !== 'each' && to < te);
        cur.raw = {each: [a[0].net, a[1].net], one: one.net}; cur.jbEach = a; cur.jbOne = one; cur.jb = useOne ? one : a[0]; cur.each = te; cur.one = to; cur.method = useOne ? 'one' : 'each';
        cur.burdenCut = useOne ? co : ce; cur.jongbu = useOne ? to : te;
      } else {
        cur.jb = mk(o.type, 1); cur.raw = {one: cur.jb.net}; cur.burdenCut = prev ? burden(pr.main, cur.jb.net, pp, prev.raw.one, R) : 0; cur.jongbu = cur.jb.net - cur.burdenCut;
      }
      cur.rural = cur.jongbu * R.rural / 100; cur.total = pr.total + cur.jongbu + cur.rural; prev = cur; out = cur;
    }
    return out; },
  // ── 화면 문구 채우기 (099, 101 확장) — <span data-tx="경로" data-tx-f="형식">기본값</span> ──
  //   페이지 JS로 글을 넣지 말고 이 속성만 쓴다 (101: 옛 class="tx-…" + put() 방식 전부 이걸로 바꿈). 공통 파일을 못 읽으면 span 안 기본값이 그대로 보인다.
  //   경로: SF_TAX 안 점 경로, 숫자 칸은 배열 번호(음수 = 뒤에서, 객체도 키 순서). 예) income.0.1 → 6, income.-1.1 → 45, socialPlan.-1.nps → 6.5
  //     경로 중간에 함수가 있으면 불러서 이어 감: data-tx="socialRule.hh" → socialRule() 결과의 hh(올해 규칙).
  //     함수 인자는 data-tx-a='[{"kind":"other","type":"buy","price":1}]' (JSON 배열) → data-tx="acqCalc.totalRate"
  //   계산식: data-tx="=usWithhold + corp.0.1*local" (앞에 =, 경로·숫자·+ - * / 괄호). 경로 안 함수는 인자 없이 불림,
  //     인자가 필요하면 함수(JSON).경로: data-tx='=acqCalc({"kind":"other","type":"buy","price":1,"capHeavy":true}).totalRate - acqCalc({"kind":"other","type":"buy","price":1}).totalRate'
  //   글자 값(checked 날짜 등)은 그대로 넣음
  //   배열(구간표 등): 칸마다 형식을 적용해 data-tx-j(기본 '/')로 이음. 구간표 [[상한, 세율]]는 세율 칸(data-tx-c로 다른 칸)
  //   형식(공백으로 여러 개, 앞에서부터): -경로 그 값을 뺌(차이 %p, 예 data-tx="usWithhold" data-tx-f="-corp.0.1" → 5, 100) / wl 지방세 포함 / nat 지방세 뺀 국세(15.4 → 14) / pct ×100 / x2 ×2 / inv 100−값
  //     / r0 r1 r2 반올림 / f1 f2 소수 자리 고정(0.20) / kor 금액 「2,000만」「12억」「2억 1,739만」 / korc 「2천만」 식 / eok 억 단위 숫자 / man 만 단위 숫자 / y 쉼표 없이(연도) / 없으면 숫자 그대로(소수 넷째 자리까지)
  //     배열 전용: len 개수 / brk 「1억 이하: 10% / … / 30억 초과: 50%」(금액은 korc)
  //   <option>처럼 span을 못 넣는 곳은 data-tx-t="혼인·출산 ({} 추가 공제)" 틀을 주면 {} 자리에 값을 넣어 글 전체를 바꾼다.
  //   페이지가 문구를 나중에 그리면 그린 뒤 SF_TAX.txFill(그 요소) 를 부른다.
  txGet: function(path, args){ var T = window.SF_TAX, v = T, ps = String(path).split('.');
    for (var i = 0; i < ps.length; i++){ if (typeof v === 'function'){ v = v.apply(T, args || []); args = null; } if (v == null) return undefined; var k = ps[i];
      if (/^-?\d+$/.test(k) && !(k in v)){ var ks = Array.isArray(v) ? null : Object.keys(v).filter(function(x){ return typeof v[x] !== 'string'; }), n = parseInt(k, 10), len = ks ? ks.length : v.length; if (n < 0) n += len; v = ks ? v[ks[n]] : v[n]; }
      else v = v[k]; }
    if (typeof v === 'function') v = v.apply(T, args || []);
    return v; },
  // (101) data-tx="=…" 계산식 — 경로·숫자·+ - * / ( ) 만
  txEval: function(src){ var T = window.SF_TAX, s = String(src), p = 0;
    function sp(){ while (p < s.length && s.charAt(p) === ' ') p++; }
    function factor(){ sp(); var c = s.charAt(p), m;
      if (c === '('){ p++; var v = expr(); sp(); p++; return v; }
      if (c === '-'){ p++; return -factor(); }
      if ((m = /^\d+(\.\d+)?(e\d+)?/.exec(s.slice(p)))){ p += m[0].length; return parseFloat(m[0]); }
      if ((m = /^[A-Za-z_]\w*(\.(-?\d+|[A-Za-z_]\w*))*/.exec(s.slice(p)))){ p += m[0].length; var path = m[0], args = null;
        if (s.charAt(p) === '('){ var e = s.indexOf(')', p); args = JSON.parse('[' + s.slice(p + 1, e) + ']'); p = e + 1;   // 함수(JSON 인자).경로
          if ((m = /^(\.(-?\d+|[A-Za-z_]\w*))+/.exec(s.slice(p)))){ p += m[0].length; path += m[0]; } }
        return +T.txGet(path, args); }
      throw new Error('txEval ' + s); }
    function term(){ var v = factor(); for (;;){ sp(); var c = s.charAt(p); if (c === '*'){ p++; v *= factor(); } else if (c === '/'){ p++; v /= factor(); } else return v; } }
    function expr(){ var v = term(); for (;;){ sp(); var c = s.charAt(p); if (c === '+'){ p++; v += term(); } else if (c === '-'){ p++; v -= term(); } else return v; } }
    return expr(); },
  txFmt: function(v, f){ var T = window.SF_TAX, fs = String(f || '').split(/\s+/), out = v;
    function num(x){ return (Math.round(x * 1e4) / 1e4).toLocaleString('ko-KR', {maximumFractionDigits: 4}); }
    for (var i = 0; i < fs.length; i++){ var k = fs[i]; if (!k) continue;
      if (k.charAt(0) === '-' && k.length > 1) out = out - T.txGet(k.slice(1));   // (100) 차이
      else if (k === 'wl') out = T.wl(out); else if (k === 'pct') out = Math.round(out * 1e6) / 1e4; else if (k === 'x2') out = out * 2; else if (k === 'inv') out = 100 - out; else if (k === 'nat') out = Math.round(out / (1 + T.local) * 1e6) / 1e6;
      else if (k === 'r0' || k === 'r1' || k === 'r2'){ var d = Math.pow(10, +k.charAt(1)); out = Math.round(out * d) / d; }
      else if (k === 'f1' || k === 'f2') return out.toFixed(+k.charAt(1));   // (101) 소수 자리 고정 (0.20)
      else if (k === 'y') return String(out); else if (k === 'eok') return num(out / 1e8); else if (k === 'man') return num(out / 1e4);
      else if (k === 'kor' || k === 'korc') return window.sfKor(out, k); }   // (103) 금액 라벨은 sf-fmt.js sfKor 하나로
    return typeof out === 'number' ? num(out) : String(out); },
  // (101) 한 요소의 글 만들기 — txFill 이 부름. 못 만들면 null (기본값 그대로 둠)
  txText: function(el){ var T = window.SF_TAX, path = el.getAttribute('data-tx'), f = el.getAttribute('data-tx-f') || '', a = el.getAttribute('data-tx-a'), v;
    v = path.charAt(0) === '=' ? T.txEval(path.slice(1)) : T.txGet(path, a ? JSON.parse(a) : null);
    if (typeof v === 'string') return v;
    if (Array.isArray(v)){ var col = el.getAttribute('data-tx-c'), j = el.getAttribute('data-tx-j');
      if (/\b(len)\b/.test(f)) return String(v.length);
      if (/\b(brk)\b/.test(f)){ var lo = 0; return v.map(function(b){ var s = b[0] === Infinity ? T.txFmt(lo, 'korc') + ' 초과: ' + T.txFmt(b[1], '') + '%' : T.txFmt(b[0], 'korc') + ' 이하: ' + T.txFmt(b[1], '') + '%'; lo = b[0]; return s; }).join(j == null ? ' / ' : j); }
      return v.map(function(x){ var n = Array.isArray(x) ? x[col == null ? 1 : +col] : x; return T.txFmt(n, f); }).join(j == null ? '/' : j); }
    if (typeof v !== 'number' || !isFinite(v)) return null;
    return T.txFmt(v, f); },
  txFill: function(root){ var T = window.SF_TAX; (root || document).querySelectorAll('[data-tx]').forEach(function(el){
      var s; try { s = T.txText(el); } catch (e) { s = null; } if (s == null) return; var t = el.getAttribute('data-tx-t');
      el.textContent = t ? t.split('{}').join(s) : s; }); },
  prog: function(base, br){ var t=0, lo=0; if(!(base>0)) return 0; for(var i=0;i<br.length;i++){ var hi=br[i][0]; if(base>lo){ t += (Math.min(base,hi)-lo)*br[i][1]/100; } lo=hi; } return t; }
});
// (099) 화면 문구 자동 채우기 — data-tx 칸
(function(){ function run(){ try { window.SF_TAX.txFill(document); } catch (e) {} }
  if (typeof document === 'undefined') return;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run(); })();

#!/usr/bin/env python3
"""거시지표 대시보드 자동 업데이트.
매일(평일) 실행 → 현재 분기는 '기준일 현재' 값으로 갱신, 분기가 끝나면 확정(고정)하고 새 분기 열을 추가.
 - 미국 근원 CPI/PCE: 발표일 기준(ALFRED 시점값)이라 새 발표가 나면 다음 실행에서 자동 반영
 - 수동 입력/덮어쓰기: data/overrides.csv (indicator,quarter,value,note)  예) krgdp,2026Q4,3.9,BOK 속보
사용: python update_macro.py [--rebuild] [--asof YYYY-MM-DD] [--offline]
키: .env 의 FRED_API_KEY, ECOS_API_KEY (둘 다 무료)
"""
import os, sys, json, csv, argparse, datetime as dt, calendar, urllib.request, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(HERE, "data", "history.json")
OVR = os.path.join(HERE, "data", "overrides.csv")
TPL = os.path.join(HERE, "template.html")
OUT = os.path.join(HERE, "docs", "index.html")

def load_env():
    p = os.path.join(HERE, ".env")
    if os.path.exists(p):
        for l in open(p, encoding="utf-8"):
            if "=" in l and not l.strip().startswith("#"):
                k, v = l.strip().split("=", 1); os.environ.setdefault(k, v.strip().strip('"'))

def http_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "macro-dash"}), timeout=30) as r:
        return json.load(r)

# ---------- 데이터 소스 ----------
def fred(series, start, end, realtime=None):
    k = os.environ["FRED_API_KEY"]
    p = {"series_id": series, "api_key": k, "file_type": "json", "observation_start": start, "observation_end": end}
    if realtime: p["realtime_start"] = p["realtime_end"] = realtime
    js = http_json("https://api.stlouisfed.org/fred/series/observations?" + urllib.parse.urlencode(p))
    return [(o["date"], float(o["value"])) for o in js["observations"] if o["value"] not in (".", "")]

def ecos(stat, item, start, end):
    k = os.environ["ECOS_API_KEY"]
    s, e = start.replace("-", ""), end.replace("-", "")
    js = http_json(f"https://ecos.bok.or.kr/api/StatisticSearch/{k}/json/kr/1/10000/{stat}/D/{s}/{e}/{item}")
    rows = js["StatisticSearch"]["row"]
    return [(f"{r['TIME'][:4]}-{r['TIME'][4:6]}-{r['TIME'][6:]}", float(r["DATA_VALUE"])) for r in rows if r["DATA_VALUE"]]

def yahoo(ticker, start, end):
    import yfinance as yf
    df = yf.Ticker(ticker).history(start=start, end=(dt.date.fromisoformat(end) + dt.timedelta(days=1)).isoformat(), auto_adjust=False)
    rows = [(i.strftime("%Y-%m-%d"), float(c)) for i, c in df["Close"].dropna().items()]
    print(f"[yahoo] {ticker} 최근 {rows[-3:]}")   # 데이터 누락 진단용 (Actions 로그에서 확인)
    return rows

SRC = dict(fred=fred, ecos=ecos, yahoo=yahoo)   # 테스트에서 교체 가능

# ---------- 지표 계산 ----------
def qrange(y, q):
    s = dt.date(y, 3*q-2, 1); e = dt.date(y, 3*q, calendar.monthrange(y, 3*q)[1]); return s, e

def last_le(rows, asof):
    r = [x for x in rows if x[0] <= asof]; return r[-1][1] if r else None

def yoy_vintage(series, asof):
    d = dt.date.fromisoformat(asof)
    rows = SRC["fred"](series, f"{d.year-3}-01-01", asof, realtime=asof)
    if len(rows) < 13: return None
    dd = dict(rows); ld, lv = rows[-1]
    py = f"{int(ld[:4])-1}{ld[4:]}"
    return round((lv / dd[py] - 1) * 100, 2) if py in dd else None

def calc(ind, y, q, asof):
    s, _ = qrange(y, q); s = s.isoformat(); b = (dt.date.fromisoformat(asof) - dt.timedelta(days=12)).isoformat()
    if ind == "fed":  return last_le(SRC["fred"]("DFEDTARU", b, asof), asof)
    if ind == "us10y":return last_le(SRC["fred"]("DGS10", b, asof), asof)
    if ind == "cpi":  return yoy_vintage("CPILFENS", asof)
    if ind == "pce":  return yoy_vintage("PCEPILFE", asof)
    if ind == "bok":  return last_le(SRC["ecos"]("722Y001", "0101000", b, asof), asof)
    if ind == "fx":
        r = [v for d, v in SRC["ecos"]("731Y001", "0000001", s, asof)]; return round(sum(r)/len(r), 2) if r else None
    if ind == "kospi":
        yr = SRC["yahoo"]("^KS11", b, asof)
        try: er = SRC["ecos"]("802Y001", "0001000", b, asof)   # 한국은행 ECOS 코스피 일별 종가
        except Exception as ex: print("[ecos] 코스피 조회 실패:", ex); er = []
        yd = dict(yr)
        common = [d for d, v in er if d in yd]
        if er and common and all(abs(v / yd[d] - 1) < 0.005 for d, v in er if d in yd):
            yd.update(dict(er))          # 같은 날짜는 공식 종가(ECOS) 우선, 야후에 없는 날짜는 보충
        elif er and not common:
            yd.update({d: v for d, v in er if d > max(yd or [""])})   # 겹치는 날이 없으면 야후보다 최신 날짜만 보충
        return last_le(sorted(yd.items()), asof)
    t = dict(wti="CL=F", gold="GC=F", spx="^GSPC", kospi="^KS11")
    if ind in t:      return last_le(SRC["yahoo"](t[ind], b, asof), asof)
    if ind == "usgdp" and q == 4:
        r = dict(SRC["fred"]("A191RL1A225NBEA", f"{y}-01-01", f"{y}-12-31")); return r.get(f"{y}-01-01")
    return None   # krgdp 등은 overrides.csv

# 칸 메모에는 "현재 값의 기준"만 표시한다
BASIS = dict(
    fed="FRED DFEDTARU (연방기금금리 목표 상단)",
    cpi="발표일 시점 최초 발표치 기준 전년동월비 (ALFRED, CPILFENS)",
    pce="발표일 시점 최초 발표치 기준 전년동월비 (ALFRED, PCEPILFE)",
    bok="한국은행 기준금리 (ECOS)",
    fx="한국은행 ECOS 원/달러 매매기준율의 분기 평균 (분기 시작~기준일 최신 공시분)",
    wti="NYMEX WTI 근월물 선물 정산가 (야후 CL=F 종가)",
    gold="COMEX 금 근월물 선물 정산가 (야후 GC=F 종가)",
    spx="S&P 500 종가 (야후 ^GSPC)",
    kospi="KOSPI 종가 (야후 ^KS11)",
    us10y="미국 10년물 국채 수익률 종가 (FRED DGS10)",
    usgdp="BEA 연간 실질 GDP 성장률 (FRED A191RL1A225NBEA)",
)
NOTE_FIX = {
    ("bok", "2026Q2"): "2026.7·8월 인상 전, 2분기말 기준금리 2.50%",
    ("usgdp", "2022Q4"): "BEA 현재 개정치 기준 (2023~25년과 동일 기준)",
    ("krgdp", "2023Q4"): "한국은행 발표 기준 (2024.1 속보·2024.3 잠정 모두 1.4%)",
}

def quarters_until(today):
    out, y, q = [], 2022, 1
    cq = (today.month - 1)//3 + 1
    while (y, q) <= (today.year, cq):
        out.append(f"{y}Q{q}"); q += 1
        if q == 5: y, q = y+1, 1
    return out

def quarters_display(today):
    end_year = today.year   # 올해 4/4까지만 표시 (내년 칸은 해가 바뀐 뒤 생김)
    out, y, q = [], 2022, 1
    while (y, q) <= (end_year, 4):
        out.append(f"{y}Q{q}"); q += 1
        if q == 5: y, q = y+1, 1
    return out

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--only", help="쉼표로 구분한 지표 id만 처리 (예: wti)"); ap.add_argument("--asof"); ap.add_argument("--offline", action="store_true"); a = ap.parse_args(argv)
    load_env()
    today = dt.date.fromisoformat(a.asof) if a.asof else dt.date.today()
    H = json.load(open(HIST, encoding="utf-8"))
    disp = quarters_display(today)
    H["quarters"] = [q for q in H["quarters"] if q in disp]   # 아직 표시 시점이 아닌 칸 제거
    for qq in disp:
        if qq not in H["quarters"]: H["quarters"].append(qq)
    log = []
    if not a.offline:
        for qq in H["quarters"]:
            y, q = int(qq[:4]), int(qq[5]); qs, qe = qrange(y, q)
            if qs > today: continue   # 아직 시작 안 한 분기는 빈 칸
            current = qe >= today
            asof = today.isoformat() if current else qe.isoformat()
            for ind in H["indicators"]:
                i = ind["id"]; c = H["cells"][i].get(qq, {})
                if a.only and i not in a.only.split(","): continue
                if not a.rebuild and c and "v" in c and not c.get("provisional") and not current: continue
                if c.get("status") == "corrected" and not a.rebuild and not c.get("provisional"): continue
                try:
                    v = calc(i, y, q, asof)
                except Exception as ex:
                    log.append(f"WARN {i} {qq}: {ex}"); continue
                if v is None: continue
                c = dict(c); c["v"] = v; c["asof"] = asof; c.pop("note", None)
                if current: c["provisional"] = True
                else: c.pop("provisional", None)
                if c.get("status") in ("check", "corrected"): c.pop("status", None)
                c.pop("orig", None)
                if i in BASIS: c["note"] = BASIS[i]
                H["cells"][i][qq] = c
    for i, cs in H["cells"].items():          # 원표 값(orig) 제거, 옛 메모는 기준 설명으로 교체
        for q, c in cs.items():
            c.pop("orig", None)
            if "원표" in c.get("note", "") or c.get("note") == "자동 재계산값으로 대체됨": c["note"] = NOTE_FIX.get((i, q)) or BASIS.get(i, "")
            if c.get("status") == "corrected": c.pop("status")
    if os.path.exists(OVR):
        for r in csv.DictReader(open(OVR, encoding="utf-8-sig")):
            if r["indicator"] in H["cells"] and r["value"].strip():
                c = H["cells"][r["indicator"]].setdefault(r["quarter"], {})
                c.update(v=float(r["value"]), note="수동입력: " + r.get("note", ""), status="manual")
                if (r.get("provisional") or "").strip() == "1": c["provisional"] = True
                else: c.pop("provisional", None)
    H["updated"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")  # 한국시간(KST); H["asof"] = today.isoformat()
    json.dump(H, open(HIST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    html = open(TPL, encoding="utf-8").read().replace("/*DATA*/null", json.dumps(H, ensure_ascii=False).replace("</", "<\\/"))
    open(OUT, "w", encoding="utf-8").write(html)
    print("\n".join(log) or "OK", "| 갱신:", H["updated"])
    return H

if __name__ == "__main__":
    main()

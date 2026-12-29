# EGX daily dashboard builder - stdlib only
import json, urllib.request, datetime, html, os
from collections import defaultdict

COLS = ["name","description","sector","close","change","volume","average_volume_10d_calc",
        "market_cap_basic","price_earnings_ttm","Perf.5D","Perf.1M","Perf.3M","Perf.Y",
        "RSI","EMA20","EMA50","EMA200","MACD.macd","MACD.signal","Volatility.D",
        "price_52_week_high","price_52_week_low","Recommend.All"]
WATCH = ["ACAMD","PRCL","RREI","CCRS"]
UA = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

def scanner():
    body = json.dumps({"symbols":{"tickers":[],"query":{"types":[]}},"columns":COLS,
                       "sort":{"sortBy":"market_cap_basic","sortOrder":"desc"},"range":[0,500]}).encode()
    req = urllib.request.Request("https://scanner.tradingview.com/egypt/scan", data=body,
                                 headers={**UA, "Content-Type":"application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=45))
    out = []
    for r in d["data"]:
        rec = dict(zip(COLS, r["d"])); rec["symbol"] = r["s"].split(":")[-1]; out.append(rec)
    return out

DEC = json.JSONDecoder()
def bars(sym):
    req = urllib.request.Request(f"https://stockanalysis.com/quote/egx/{sym}/history/", headers=UA)
    h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8","ignore")
    k = h.find('cols:[')
    if k < 0: return None
    cols, end = DEC.raw_decode(h, k+5)
    j = h.find('v:', end)
    v, _ = DEC.raw_decode(h, j+2)
    idx = {c:i for i,c in enumerate(cols)}
    rows = [{"t":v[idx["t"]][i],"h":v[idx["h"]][i],"l":v[idx["l"]][i],
             "c":v[idx["c"]][i],"v":v[idx["v"]][i]} for i in range(len(v[idx["t"]]))]
    rows.reverse()
    return rows if len(rows) >= 40 else None

def atr(rs, n=14):
    trs = [max(rs[i]["h"]-rs[i]["l"], abs(rs[i]["h"]-rs[i-1]["c"]), abs(rs[i]["l"]-rs[i-1]["c"]))
           for i in range(1, len(rs))]
    a = sum(trs[:n])/n
    for t in trs[n:]: a = (a*(n-1)+t)/n
    return a

def main():
    rows = scanner()
    n = len(rows)
    up = sum(1 for r in rows if (r["change"] or 0) > 0)
    dn = sum(1 for r in rows if (r["change"] or 0) < 0)
    fl = n - up - dn
    sec = defaultdict(list)
    for r in rows:
        if r["sector"] and r["Perf.1M"] is not None and r["market_cap_basic"]:
            sec[r["sector"]].append((r["Perf.1M"], r["market_cap_basic"]))
    sect = sorted(((s, sum(x[0]*x[1] for x in v)/sum(x[1] for x in v))
                   for s, v in sec.items() if len(v) >= 3), key=lambda kv: -kv[1])
    rank = {s:i for i,(s,_) in enumerate(sect)}; ns = max(1, len(sect))
    RISK = 250.0

    def prelim(r):
        c = r["close"]; p = {}
        e20, e50, e200 = r["EMA20"], r["EMA50"], r["EMA200"]
        t = 0
        if c and e20 and c > e20: t += 5
        if c and e50 and c > e50: t += 5
        if c and e200 and c > e200: t += 5
        if e20 and e50 and e200 and e20 > e50 > e200: t += 5
        p["trend"] = t
        liq = (c or 0)*(r["average_volume_10d_calc"] or 0)
        p["liq"] = 20 if liq > 50e6 else 16 if liq > 20e6 else 12 if liq > 10e6 else 8 if liq > 5e6 else 4 if liq > 2e6 else 0
        rsi = r["RSI"]
        p["rsi"] = (15 if 50 <= rsi <= 65 else 11 if 45 <= rsi < 50 else 10 if 65 < rsi <= 70
                    else 7 if 40 <= rsi < 45 else 5 if 70 < rsi <= 75 else 2 if rsi > 75 else 4) if rsi else 0
        m = 0
        if r["MACD.macd"] is not None and r["MACD.signal"] is not None:
            if r["MACD.macd"] > r["MACD.signal"]: m += 6
            if r["MACD.macd"] > 0: m += 4
        p["macd"] = m
        b = 0
        if (r["Perf.5D"] or 0) > 0: b += 5
        if (r["Perf.1M"] or 0) > 0: b += 5
        if r["price_52_week_high"] and c and c/r["price_52_week_high"] > 0.92: b += 5
        if (r["volume"] or 0) > (r["average_volume_10d_calc"] or 1e18): b += 5
        p["brk"] = min(b, 20)
        q = rank.get(r["sector"], ns-1)/max(1, ns-1)
        p["sector"] = 10 if q < 0.2 else 7 if q < 0.45 else 4 if q < 0.7 else 2
        return sum(p.values()), p, liq

    cands = []
    for r in rows:
        tot, p, liq = prelim(r)
        if liq < 5e6 or (r["Volatility.D"] or 0) > 6 or not r["close"] or not r["RSI"]:
            continue
        cands.append((tot, r, p, liq))
    cands.sort(key=lambda x: -x[0])
    top = cands[:12]

    details = []
    for tot, r, p, liq in top:
        s = r["symbol"]
        try:
            rs = bars(s)
        except Exception:
            rs = None
        if not rs:
            continue
        c = r["close"]; a = atr(rs)
        hi20 = max(x["h"] for x in rs[-21:-1]); lo20 = min(x["l"] for x in rs[-21:-1])
        hi50 = max(x["h"] for x in rs[-50:]); sup1 = min(x["l"] for x in rs[-10:])
        res1 = max(x["h"] for x in rs[-10:])
        av20 = sum(x["v"] for x in rs[-20:])/20
        brk = c > hi20
        if brk:
            el = round(hi20, 2); eh = round(max(c, hi20*1.008), 2); stop = round(hi20-0.5*a, 2); setup = "اختراق"
        else:
            el = round(max(sup1*1.005, c-a*0.5), 2); eh = round(c+a*0.2, 2); stop = round(sup1-0.3*a, 2); setup = "تجمع"
        entry = round((el+eh)/2, 2); risk = round(entry-stop, 2)
        cand_r = sorted({round(res1,2), round(hi20,2), round(hi50,2),
                         round(r["price_52_week_high"],2) if r["price_52_week_high"] else None})
        cand_r = [x for x in cand_r if x and x > entry*1.012]
        r25 = round(entry+2.5*a, 2); r4 = round(entry+4*a, 2)
        t1 = cand_r[0] if cand_r and cand_r[0] < r25 else r25
        t2 = cand_r[1] if len(cand_r) > 1 and cand_r[1] > t1 else max(r4, round(t1+risk, 2))
        rr = round((t1-entry)/risk, 2) if risk > 0 else 0
        shares = int(RISK//risk) if risk > 0 else 0
        p = dict(p); p["rr"] = 5 if rr >= 2 else 4 if rr >= 1.5 else 3 if rr >= 1 else 0
        details.append(dict(sym=s, name=r["description"] or s, close=c, rsi=round(r["RSI"],1),
            sector=r["sector"], setup=setup, rr=rr, el=el, eh=eh, stop=stop, t1=t1, t2=t2,
            shares=shares, val=round(shares*entry), loss=round(risk*shares),
            gain=round((t1-entry)*shares), score=sum(p.values()), p=p, rvol=round(rs[-1]["v"]/av20,2),
            brk=brk, hi52=r["price_52_week_high"]))
    details.sort(key=lambda x: -x["score"])

    def reco(c, e20, e50, e200, rsi, macd, sig, sup, res):
        below200 = bool(e200 and c < e200)
        if below200 and rsi and rsi < 45:
            return "لا للدخول", f"تحت كل المتوسطات وRSI {rsi:.0f} — الدخول أو المتوسط هنا مضاعفة خسارة. لو عندك مركز، الخروج أولى، والدعم {sup:.2f} هو آخر خط دفاع"
        if below200:
            return "تجنب", f"تحت متوسط 200 — الاتجاه العام هابط. المقاومة الأولى {res:.2f} ومش هتتحسب إلا بإغلاق فوقها"
        if rsi and rsi > 75:
            return "لا تدخل الآن", "تشبع شراء — الدخول هنا مطاردة، انتظر تراجع لفوق EMA20"
        if e20 and e50 and e200 and c > e20 > e50 > e200 and macd is not None and sig is not None and macd > sig:
            return "دخول مشروط", f"اتجاه صاعد ومترتب — الدخول بعد إغلاق فوق {res:.2f} بفوليوم"
        if e20 and c < e20 and macd is not None and sig is not None and macd < sig:
            return "انتظار", f"فوق متوسط 200 بس تحت EMA20 والزخم سالب — المتوسط مشروع فقط لو رجع وأغلق فوق {e20:.2f}. الدعم {sup:.2f}"
        return "مراقبة", f"فوق EMA20 بس الزخم مش مؤكد — الدعم {sup:.2f} والمقاومة {res:.2f}"

    watch = []
    for sym in WATCH:
        r = next((x for x in rows if x["symbol"] == sym), None)
        if not r:
            continue
        c = r["close"]; e20 = r["EMA20"]; e50 = r["EMA50"]; e200 = r["EMA200"]
        macd = r["MACD.macd"]; sig = r["MACD.signal"]; rsi = r["RSI"]
        try:
            rs = bars(sym)
        except Exception:
            rs = None
        if rs:
            a = atr(rs)
            sup = min(x["l"] for x in rs[-10:]); res = max(x["h"] for x in rs[-10:])
            atrp = 100*a/c if c else 0
        else:
            atrp = 0; sup = res = 0
        act, note = reco(c, e20, e50, e200, rsi, macd, sig, sup, res)
        watch.append(dict(sym=sym, name=r["description"] or sym, close=c, chg=r["change"], rsi=rsi,
            e20=e20, e50=e50, e200=e200, atr_pct=atrp, sup=sup, res=res, act=act, note=note,
            hi52=r["price_52_week_high"]))

    e = lambda x: html.escape(str(x))
    cl = lambda v: "pos" if v > 0 else "neg" if v < 0 else "flat"
    def pct(v, d=1):
        return "—" if v is None else f'<span class="{cl(v)}">{v:+.{d}f}%</span>'
    now = datetime.datetime.utcnow()+datetime.timedelta(hours=2)
    top10 = details[:10]
    good = [d for d in details if d["rr"] >= 2]
    plans = (good or details)[:3]
    plan_head = "أفضل 3 فرص للدراسة" if good else "لا توجد فرصة تستوفي 2:1 اليوم — أقرب 3 للمراقبة"
    plan_note = ("الخطط مشروطة بتأكيد الاختراق على السهم نفسه. بدون تأكيد لا توجد صفقة." if good
                 else "الأرقام دي أقل من 2:1، يعني مراقبة مش دخول. القاعدة: مفيش صفقة تحت 2:1.")
    t10 = "".join(f'<tr><td>{i}</td><td class="sym">{e(x["sym"])}</td><td class="nm">{e(x["name"])}</td>'
                  f'<td>{x["close"]}</td><td>{x["rsi"]}</td><td>{e(x["setup"])}</td><td>{x["rr"]}</td>'
                  f'<td class="scorecell">{x["score"]}</td></tr>' for i, x in enumerate(top10, 1))
    cards = ""
    for i, x in enumerate(plans, 1):
        rr = x["rr"]
        cards += (f'<div class="card plan"><div class="phead"><span class="badge">{i}</span><div>'
                  f'<div class="pname">{e(x["name"])}</div><div class="psym">{e(x["sym"])} · {x["close"]} جنيه · {e(x["setup"])}</div>'
                  f'</div><div class="pscore">{x["score"]}</div></div><div class="pgrid">'
                  f'<div><span class="lab">منطقة الدخول</span><b>{x["el"]:.2f} – {x["eh"]:.2f}</b></div>'
                  f'<div><span class="lab">وقف الخسارة</span><b class="neg">{x["stop"]:.2f}</b></div>'
                  f'<div><span class="lab">الهدف الأول</span><b class="pos">{x["t1"]:.2f}</b></div>'
                  f'<div><span class="lab">الهدف الثاني</span><b class="pos">{x["t2"]:.2f}</b></div>'
                  f'<div><span class="lab">عدد الأسهم</span><b>{x["shares"]}</b></div>'
                  f'<div><span class="lab">قيمة الصفقة</span><b>{x["val"]:,} جنيه</b></div>'
                  f'<div><span class="lab">خسارة الوقف</span><b class="neg">{x["loss"]} جنيه</b></div>'
                  f'<div><span class="lab">ربح الهدف 1</span><b class="pos">{x["gain"]} جنيه</b></div>'
                  f'</div><div class="rr">العائد إلى المخاطرة {rr}:1</div></div>')
    def f2(v):
        return f"{v:.2f}" if isinstance(v,(int,float)) else "—"
    wrows = ""
    for w in watch:
        actcls = "pos" if w["act"].startswith("دخول") else "neg" if w["act"].startswith(("تجنب","لا")) else "flat"
        wrows += (f'<tr><td class="sym">{e(w["sym"])}</td><td class="nm">{e(w["name"])}</td>'
                  f'<td>{f2(w["close"])}</td><td>{pct(w["chg"],2)}</td><td>{round(w["rsi"],1) if w["rsi"] else "—"}</td>'
                  f'<td>{f2(w["e20"])}</td><td>{f2(w["e50"])}</td><td>{f2(w["e200"])}</td>'
                  f'<td>{round(w["atr_pct"],1)}%</td><td>{f2(w["sup"])}</td><td>{f2(w["res"])}</td>'
                  f'<td>{pct(100*(w["close"]/w["hi52"]-1),1) if w["hi52"] else "—"}</td>'
                  f'<td class="{actcls}"><b>{e(w["act"])}</b></td><td class="nm">{e(w["note"])}</td></tr>')
    secbars = "".join(f'<div class="sbar"><span class="sn">{e(s)}</span><div class="strack">'
                      f'<div class="sfill {cl(v)}" style="width:{min(100,abs(v)*6):.1f}%"></div></div>'
                      f'<span class="{cl(v)}">{v:+.1f}%</span></div>' for s, v in sect)
    allrows = sorted(rows, key=lambda r: -(r["market_cap_basic"] or 0))
    SC = {d["sym"]: d["score"] for d in details}
    trs = "".join(f'<tr><td class="sym">{e(r["symbol"])}</td><td class="nm">{e(r["description"] or "")}</td>'
                  f'<td>{r["close"] or "—"}</td><td>{pct(r["change"],2)}</td>'
                  f'<td>{round(r["RSI"],1) if r["RSI"] else "—"}</td><td>{pct(r["Perf.1M"])}</td>'
                  f'<td>{pct(r["Perf.3M"])}</td><td>{round(r["price_earnings_ttm"],1) if r["price_earnings_ttm"] else "—"}</td>'
                  f'<td>{SC.get(r["symbol"],"")}</td><td class="nm2">{e(r["sector"] or "")}</td></tr>' for r in allrows)

    CSS = """*{box-sizing:border-box}body{margin:0;background:#0b1220;color:#e8eef8;font-family:system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif;line-height:1.6}
.wrap{max-width:1100px;margin:0 auto;padding:18px}h1{margin:0 0 6px;font-size:23px}
h2{font-size:18px;margin:32px 0 12px;padding-right:10px;border-right:3px solid #4b8dff}
.meta,.note{color:#8fa3bf;font-size:12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{background:#141d2e;border:1px solid #22304a;border-radius:14px;padding:14px}
.kpi .k{color:#8fa3bf;font-size:12px}.kpi .v{font-size:20px;font-weight:700}
.breadth{height:12px;border-radius:8px;overflow:hidden;display:flex;margin:12px 0 6px;background:#1b2740}
.breadth i{display:block;height:100%}.legend{display:flex;gap:16px;font-size:12px;color:#8fa3bf;flex-wrap:wrap}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-inline-end:6px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:8px 6px;border-bottom:1px solid #22304a;text-align:right;white-space:nowrap}
th{color:#8fa3bf;font-size:12px;position:sticky;top:0;background:#101a2b}
td.nm,td.nm2{white-space:normal;color:#8fa3bf;font-size:12px}td.sym{font-weight:700;color:#4b8dff}
.pos{color:#2ecc8f}.neg{color:#ff5d6c}.flat{color:#8fa3bf}
.sbar{display:grid;grid-template-columns:170px 1fr 70px;gap:10px;align-items:center;font-size:13px;margin:5px 0}
.strack{background:#1b2740;border-radius:6px;height:9px;overflow:hidden}.sfill{height:100%;background:#2ecc8f}.sfill.neg{background:#ff5d6c}
.plans{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}
.phead{display:flex;align-items:center;gap:10px;margin-bottom:12px}
.badge{background:#4b8dff;color:#fff;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:13px}
.pname{font-weight:700}.psym{color:#8fa3bf;font-size:12px}.pscore{margin-inline-start:auto;font-size:22px;font-weight:800;color:#4b8dff}
.pgrid{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;font-size:13px}.lab{display:block;color:#8fa3bf;font-size:11px}
.rr{margin-top:12px;padding-top:10px;border-top:1px solid #22304a;font-weight:700;color:#4b8dff}
.warn{background:#241a1a;border:1px solid #4a2530;border-radius:12px;padding:14px;margin:16px 0;font-size:13px}
input[type=search]{width:100%;padding:11px 14px;border-radius:10px;border:1px solid #22304a;background:#101a2b;color:#e8eef8;font-size:14px;margin-bottom:10px}
.scroll{max-height:560px;overflow:auto;border:1px solid #22304a;border-radius:12px}
.scorecell{font-weight:700;color:#4b8dff}
#gate{position:fixed;inset:0;background:#0b1220;display:none;place-items:center;z-index:99;padding:20px}
#gate .box{background:#141d2e;border:1px solid #22304a;border-radius:16px;padding:24px;max-width:340px;width:100%;text-align:center}
#gate h3{margin:0 0 6px;font-size:18px}#gate p{color:#8fa3bf;font-size:13px;margin:0 0 16px}
#gp{width:100%;padding:12px;border-radius:10px;border:1px solid #22304a;background:#101a2b;color:#e8eef8;font-size:15px;text-align:center;margin-bottom:10px}
#gb{width:100%;padding:12px;border-radius:10px;border:0;background:#4b8dff;color:#fff;font-size:15px;font-weight:700}
#gerr{color:#ff5d6c;font-size:12px;margin-top:10px;min-height:16px}footer{margin:40px 0 20px;color:#8fa3bf;font-size:12px;border-top:1px solid #22304a;padding-top:14px}"""

    HTML = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>مسح البورصة المصرية</title>
<style>{CSS}</style></head><body><div id="gate"><div class="box"><h3>الصفحة محمية</h3><p>اكتب كلمة السر عشان تفتح التحليل.</p><input id="gp" type="password" placeholder="كلمة السر" autocomplete="current-password"><button id="gb" type="button">فتح</button><div id="gerr"></div></div></div><div class="wrap" id="app">
<h1>مسح البورصة المصرية</h1>
<div class="meta">تم التحديث {now:%Y/%m/%d} الساعة {now:%H:%M} بتوقيت القاهرة · المصدر: TradingView · {n} سهم مدرج</div>
<h2>لحظي الآن</h2>
<div><iframe src="https://masaar24.com/w/ticker?items=usd+gold21+egx30" style="width:100%;height:118px;border:0;border-radius:12px" loading="lazy" title="أسعار لحظية"></iframe></div>
<div class="note">شريط لحظي بيتحدث كل 5 دقائق لوحده. باقي أرقام الصفحة آخر إغلاق.</div>
<h2>نبض السوق</h2>
<div class="grid">
<div class="card kpi"><div class="k">صاعد</div><div class="v pos">{up}</div><div class="meta">من {n}</div></div>
<div class="card kpi"><div class="k">هابط</div><div class="v neg">{dn}</div><div class="meta">ثابت {fl}</div></div>
<div class="card kpi"><div class="k">نسبة الصاعدين</div><div class="v">{100*up/n:.0f}%</div></div>
<div class="card kpi"><div class="k">أسهم مؤهلة</div><div class="v">{len(cands)}</div><div class="meta">بعد فلتر السيولة</div></div>
</div>
<div class="breadth"><i style="width:{100*up/n:.1f}%;background:#2ecc8f"></i><i style="width:{100*dn/n:.1f}%;background:#ff5d6c"></i><i style="width:{100*fl/n:.1f}%;background:#3a4a66"></i></div>
<div class="legend"><span><span class="dot" style="background:#2ecc8f"></span>صاعد {100*up/n:.0f}%</span><span><span class="dot" style="background:#ff5d6c"></span>هابط {100*dn/n:.0f}%</span><span><span class="dot" style="background:#3a4a66"></span>ثابت {100*fl/n:.0f}%</span></div>
<h2>أداء القطاعات (شهر)</h2>{secbars}
<h2>{plan_head}</h2><div class="plans">{cards}</div>
<div class="note">{plan_note}</div>
<h2>قائمة المتابعة — الأسهم اللي اتكلمنا عليها</h2>
<div class="scroll"><table><thead><tr><th>الكود</th><th>الاسم</th><th>السعر</th><th>التغير</th><th>RSI</th><th>EMA20</th><th>EMA50</th><th>EMA200</th><th>ATR</th><th>الدعم</th><th>المقاومة</th><th>من أعلى 52أ</th><th>التوصية</th><th>الملاحظة</th></tr></thead><tbody>{wrows}</tbody></table></div>
<div class="note">التوصية محسوبة بقواعد ثابتة من المتوسطات وRSI والماكد والزخم. مش نصيحة استثمارية، ومبنية على السعر مش على معرفة بمركزك الحالي.</div>
<h2>أفضل 10 بالدرجة</h2><div class="scroll"><table><thead><tr><th>#</th><th>الكود</th><th>الاسم</th><th>السعر</th><th>RSI</th><th>الإعداد</th><th>R:R</th><th>الدرجة</th></tr></thead><tbody>{t10}</tbody></table></div>
<h2>كل الأسهم ({n})</h2>
<input type="search" id="q" placeholder="ابحث بالكود أو الاسم أو القطاع…">
<div class="scroll"><table><thead><tr><th>الكود</th><th>الاسم</th><th>السعر</th><th>التغير</th><th>RSI</th><th>شهر</th><th>3 شهور</th><th>P/E</th><th>الدرجة</th><th>القطاع</th></tr></thead><tbody id="tb">{trs}</tbody></table></div>
<footer>المصدر: TradingView (أسعار ومؤشرات). العمولة تقديرية 0.4% ذهاب وعودة. تحليل معلوماتي وليس نصيحة استثمارية.</footer>
</div><script>__GATE_JS__const q=document.getElementById('q'),tb=document.getElementById('tb');
q.addEventListener('input',()=>{{const v=q.value.trim().toLowerCase();
for(const r of tb.rows){{r.style.display=(!v||r.innerText.toLowerCase().includes(v))?'':'none';}}}});</script></body></html>"""
    GATE_JS = """(function(){
  var HASH="c00130408952a2943607703485ac233546d223887a2e28d46559e153d34561c5";
  var app=document.getElementById('app'), gate=document.getElementById('gate');
  function open(){ try{localStorage.setItem('egx_ok','1');}catch(e){} gate.style.display='none'; app.style.display=''; }
  var ok=false; try{ ok=localStorage.getItem('egx_ok')==='1'; }catch(e){}
  if(ok){ open(); } else { gate.style.display='grid'; app.style.display='none'; }
  function check(){
    var v=document.getElementById('gp').value;
    crypto.subtle.digest('SHA-256', new TextEncoder().encode(v)).then(function(buf){
      var b=new Uint8Array(buf), hex='';
      for(var i=0;i<b.length;i++){ hex+=('0'+b[i].toString(16)).slice(-2); }
      if(hex===HASH){ open(); } else { document.getElementById('gerr').textContent='كلمة السر غلط'; }
    }).catch(function(){ document.getElementById('gerr').textContent='المتصفح مش داعم التشفير'; });
  }
  document.getElementById('gb').addEventListener('click',check);
  document.getElementById('gp').addEventListener('keydown',function(e){ if(e.key==='Enter'){ check(); } });
})();
"""
    HTML = HTML.replace("__GATE_JS__", GATE_JS)
    os.makedirs("public", exist_ok=True)
    open("public/index.html","w",encoding="utf-8").write(HTML)
    print("wrote index.html", len(HTML.encode()), "bytes; universe", n, "candidates", len(cands), "details", len(details))

if __name__ == "__main__":
    main()

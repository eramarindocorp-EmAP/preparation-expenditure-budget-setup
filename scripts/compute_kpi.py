import csv, json
from decimal import Decimal
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "public" / "data"
OUT.mkdir(parents=True, exist_ok=True)
CONFIG = json.load(open(DATA / "config.json"))
PLAFON = Decimal(str(CONFIG["plafon"]))
PPN_RATE = Decimal(str(CONFIG["ppn_rate"]))
TC_DIVISOR = Decimal(str(CONFIG["tc_divisor"]))
CURRENT_WEEK = int(CONFIG["current_week"])

def load_csv(name):
    with open(DATA / name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def load_items():
    rows = load_csv("budget_items.csv")
    out = []
    for r in rows:
        vol = Decimal(r["vol"] or 0)
        rate = Decimal(r["rate"] or 0)
        act = Decimal(r["actual"] or 0)
        out.append({
            "id": r["id"], "name": r["name"], "area": r["area"],
            "cls": r["cls"], "pri": r["pri"], "status": r["status"],
            "vol": float(vol), "unit": r["unit"], "rate": float(rate),
            "total": float(vol * rate), "start_w": int(r["start_w"]),
            "end_w": int(r["end_w"]), "div": r["div"], "actual": float(act),
            "variance": float(vol * rate - act),
        })
    return out

def compute_kpi(items):
    base = sum(Decimal(str(i["total"])) for i in items)
    tc = base / TC_DIVISOR if base else Decimal(0)
    kont = tc - base
    ppn = tc * PPN_RATE
    grand = tc + ppn
    capex = sum(Decimal(str(i["total"])) for i in items if i["cls"] == "CAPEX")
    opex = sum(Decimal(str(i["total"])) for i in items if i["cls"] == "OPEX")
    dp = sum(Decimal(str(i["total"])) for i in items if i["cls"] == "DP")
    dp_paid = sum(Decimal(str(i["actual"])) for i in items if i["cls"] == "DP")
    p1 = [i for i in items if i["pri"] == "P1"]
    p1_t = sum(Decimal(str(i["total"])) for i in p1) or Decimal(1)
    p1_a = sum(Decimal(str(i["actual"])) for i in p1)
    return {
        "plafon": float(PLAFON), "base_cost": float(base), "total_cost": float(tc),
        "kontingensi": float(kont), "ppn": float(ppn), "grand_total": float(grand),
        "penyerapan_pct": float(grand / PLAFON * 100),
        "capex": float(capex), "opex": float(opex),
        "dp_total": float(dp), "dp_paid": float(dp_paid),
        "dp_outstanding": float(dp - dp_paid),
        "p1_progress_pct": float(p1_a / p1_t * 100),
        "hse_compliance_pct": 100, "item_count": len(items),
    }

def write_json(name, obj):
    path = OUT / name
    json.dump(obj, open(path, "w", encoding="utf-8-sig"), indent=2, ensure_ascii=False)
    print(f"OK {name}")

def main():
    items = load_items()
    kpi = compute_kpi(items)
    write_json("kpi.json", {"data": kpi, "meta": {"generated_at": datetime.utcnow().isoformat()}})
    write_json("items.json", {"data": items, "meta": {"total": len(items)}})
    funding = []
    for area in ["JKT", "PDG", "KPG"]:
        sub = [i for i in items if i["area"] == area]
        funding.append({
            "area": area,
            "CAPEX": float(sum(Decimal(str(i["total"])) for i in sub if i["cls"] == "CAPEX")),
            "OPEX": float(sum(Decimal(str(i["total"])) for i in sub if i["cls"] == "OPEX")),
            "DP": float(sum(Decimal(str(i["total"])) for i in sub if i["cls"] == "DP")),
            "total": float(sum(Decimal(str(i["total"])) for i in sub)),
        })
    write_json("funding_by_area.json", {"data": funding})
    donut = [
        {"name": "CAPEX", "value": float(sum(Decimal(str(i["total"])) for i in items if i["cls"] == "CAPEX"))},
        {"name": "OPEX", "value": float(sum(Decimal(str(i["total"])) for i in items if i["cls"] == "OPEX"))},
        {"name": "Prepayment/DP", "value": float(sum(Decimal(str(i["total"])) for i in items if i["cls"] == "DP"))},
    ]
    write_json("donut.json", {"data": donut, "total": sum(d["value"] for d in donut)})
    wp = [Decimal(0)] * 14
    wa = [Decimal(0)] * 14
    for it in items:
        dur = max(1, it["end_w"] - it["start_w"] + 1)
        per = Decimal(str(it["total"])) / dur
        for w in range(it["start_w"], it["end_w"] + 1):
            if 1 <= w <= 13: wp[w] += per
        act = Decimal(str(it["actual"]))
        if act > 0:
            if it["cls"] == "DP": wa[1] += act
            else:
                ae = min(it["end_w"], CURRENT_WEEK)
                if ae >= it["start_w"]:
                    adur = ae - it["start_w"] + 1
                    aper = act / adur
                    for w in range(it["start_w"], ae + 1):
                        if 1 <= w <= 13: wa[w] += aper
    cp, ca = [Decimal(0)], [Decimal(0)]
    for w in range(1, 14):
        cp.append(cp[-1] + wp[w]); ca.append(ca[-1] + wa[w])
    write_json("scurve.json", {"data": {"weeks": [f"W{i}" for i in range(1, 14)], "plan": [float(x) for x in cp[1:]], "actual": [float(x) for x in ca[1:]]}})
    dp_rows = load_csv("dp_schedule.csv")
    dp_out, td, tp, to = [], Decimal(0), Decimal(0), Decimal(0)
    for r in dp_rows:
        total = Decimal(r["total"])
        b1, b2, b3 = Decimal(r["b1"]), Decimal(r["b2"]), Decimal(r["b3"])
        paid = (b1 if r["paid1"].lower() == "true" else 0) + (b2 if r["paid2"].lower() == "true" else 0) + (b3 if r["paid3"].lower() == "true" else 0)
        o = total - paid
        td += total; tp += paid; to += o
        dp_out.append({"vendor": r["vendor"], "area": r["area"], "total": float(total), "b1": float(b1), "b2": float(b2), "b3": float(b3), "paid1": r["paid1"].lower() == "true", "paid2": r["paid2"].lower() == "true", "paid3": r["paid3"].lower() == "true", "paid": float(paid), "outstanding": float(o), "status": "PAID" if o == 0 else "STANDBY"})
    write_json("dp_schedule.json", {"data": dp_out, "summary": {"total_dp": float(td), "paid": float(tp), "outstanding": float(to)}})
    batch_rows = load_csv("batch_progress.csv")
    batches = []
    for r in batch_rows:
        vol = int(r["vol"]); delivered = int(r["delivered"])
        batches.append({"area": r["area"], "item": r["item"], "batch": int(r["batch"]), "vol": vol, "delivered": delivered, "progress_pct": round(delivered / vol * 100, 2) if vol else 0, "start_w": int(r["start_w"]), "end_w": int(r["end_w"]), "status": r["status"], "delay": int(r["delay"])})
    write_json("batch_progress.json", {"data": batches})
    alerts = []
    if kpi["dp_outstanding"] > 50_000_000_000:
        alerts.append({"type": "DP_OUTSTANDING_HIGH", "severity": "AMBER", "message": f"DP outstanding Rp {kpi['dp_outstanding']:,.0f}"})
    if kpi["p1_progress_pct"] < 50:
        alerts.append({"type": "P1_PROGRESS_LOW", "severity": "RED", "message": f"P1 progress {kpi['p1_progress_pct']:.1f}% < 50%"})
    for b in batches:
        if b["delay"] > 7:
            alerts.append({"type": "BATCH_DELAYED", "severity": "AMBER", "message": f"{b['area']} Batch {b['batch']} delay {b['delay']} hari"})
    write_json("alerts.json", {"data": alerts, "count": len(alerts)})
    write_json("_meta.json", {"generated_at": datetime.utcnow().isoformat(), "version": "1.0.0", "items_count": len(items), "config": CONFIG})

if __name__ == "__main__":
    main()

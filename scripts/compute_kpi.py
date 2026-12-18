#!/usr/bin/env python3
"""CSV -> JSON API. Mode simulasi: actual, DP paid, batch delivered = 0."""
import csv, json
from decimal import Decimal
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "public" / "data"
OUT.mkdir(parents=True, exist_ok=True)

CONFIG = json.load(open(DATA / "config.json", encoding="utf-8-sig"))
PLAFON = Decimal(str(CONFIG["plafon"]))
PPN_RATE = Decimal(str(CONFIG["ppn_rate"]))
TC_DIVISOR = Decimal(str(CONFIG["tc_divisor"]))

def load_csv(name):
    with open(DATA / name, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def load_items():
    rows = load_csv("budget_items.csv")
    out = []
    for r in rows:
        vol = Decimal(r["vol"] or 0)
        rate = Decimal(r["rate"] or 0)
        # MODE SIMULASI: actual dipaksa 0
        act = Decimal(0)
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
    dp_paid = Decimal(0)
    return {
        "plafon": float(PLAFON),
        "base_cost": float(base),
        "total_cost": float(tc),
        "kontingensi": float(kont),
        "ppn": float(ppn),
        "grand_total": float(grand),
        "penyerapan_pct": float(grand / PLAFON * 100),
        "capex": float(capex),
        "opex": float(opex),
        "dp_total": float(dp),
        "dp_paid": float(dp_paid),
        "dp_outstanding": float(dp - dp_paid),
        "p1_progress_pct": 0.0,
        "hse_compliance_pct": 100,
        "item_count": len(items),
    }

def write_json(name, obj):
    path = OUT / name
    json.dump(obj, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"OK {name}")

def main():
    items = load_items()
    kpi = compute_kpi(items)
    write_json("kpi.json", {"data": kpi, "meta": {"generated_at": datetime.utcnow().isoformat(), "mode": "simulation"}})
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
    for it in items:
        dur = max(1, it["end_w"] - it["start_w"] + 1)
        per = Decimal(str(it["total"])) / dur
        for w in range(it["start_w"], it["end_w"] + 1):
            if 1 <= w <= 13:
                wp[w] += per
    cp = [Decimal(0)]
    for w in range(1, 14):
        cp.append(cp[-1] + wp[w])
    write_json("scurve.json", {
        "data": {
            "weeks": [f"W{i}" for i in range(1, 14)],
            "plan": [float(x) for x in cp[1:]],
            "actual": [0.0] * 13,
        }
    })

    dp_rows = load_csv("dp_schedule.csv")
    dp_out, td = [], Decimal(0)
    for r in dp_rows:
        total = Decimal(r["total"])
        b1, b2, b3 = Decimal(r["b1"]), Decimal(r["b2"]), Decimal(r["b3"])
        td += total
        dp_out.append({
            "vendor": r["vendor"], "area": r["area"],
            "total": float(total), "b1": float(b1), "b2": float(b2), "b3": float(b3),
            "paid1": False, "paid2": False, "paid3": False,
            "paid": 0.0, "outstanding": float(total), "status": "STANDBY",
        })
    write_json("dp_schedule.json", {
        "data": dp_out,
        "summary": {"total_dp": float(td), "paid": 0.0, "outstanding": float(td)},
    })

    batch_rows = load_csv("batch_progress.csv")
    batches = []
    for r in batch_rows:
        batches.append({
            "area": r["area"], "item": r["item"], "batch": int(r["batch"]),
            "vol": int(r["vol"]), "delivered": 0, "progress_pct": 0.0,
            "start_w": int(r["start_w"]), "end_w": int(r["end_w"]),
            "status": "PLANNED", "delay": 0,
        })
    write_json("batch_progress.json", {"data": batches})

    alerts = []
    if kpi["dp_outstanding"] > 50_000_000_000:
        alerts.append({
            "type": "DP_OUTSTANDING_HIGH", "severity": "AMBER",
            "message": f"DP outstanding Rp {kpi['dp_outstanding']:,.0f} (simulasi)",
        })
    alerts.append({
        "type": "P1_PROGRESS_LOW", "severity": "RED",
        "message": "P1 progress 0.0% — mode simulasi/planning",
    })
    write_json("alerts.json", {"data": alerts, "count": len(alerts)})

    write_json("_meta.json", {
        "generated_at": datetime.utcnow().isoformat(),
        "version": "1.1.0",
        "mode": "simulation",
        "items_count": len(items),
        "config": CONFIG,
    })

if __name__ == "__main__":
    main()

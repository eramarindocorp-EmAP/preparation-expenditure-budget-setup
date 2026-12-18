#!/usr/bin/env python3
import os, json, csv, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

def main():
    data = json.loads(os.environ.get("MUTATION", "{}"))
    item_id = (data.get("item_id") or "").strip()
    action = (data.get("action") or "").strip().lower()
    new_val = (data.get("new_value") or "").strip()
    author = os.environ.get("ISSUE_AUTHOR", "unknown")
    issue_n = os.environ.get("ISSUE_NUMBER", "?")
    if not item_id:
        sys.exit("item_id required")
    path = DATA / "budget_items.csv"
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys()) if rows else []
    found = False
    for r in rows:
        if r["id"] == item_id:
            found = True
            if action == "update_status":
                r["status"] = new_val.upper()
            elif action == "update_actual":
                r["actual"] = new_val
            elif action == "update_priority":
                r["pri"] = new_val.upper()
            else:
                sys.exit(f"Unknown action: {action}")
            break
    if not found:
        sys.exit(f"Item {item_id} not found")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    summary = f"{item_id}: {action} -> {new_val} (by @{author}, issue #{issue_n})"
    print(summary)
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f:
        f.write(f"summary={summary}\n")

if __name__ == "__main__":
    main()

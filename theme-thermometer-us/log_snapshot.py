"""Append the signals the page showed today (point-in-time) to the weekly-check log.

Usage: python log_snapshot.py <data.json> <log_dir>
Writes <log_dir>/signals.csv (one row per theme per price date; a date already logged is skipped).
data.json is rebuilt from scratch every day (past values can be restated), so this file is the only
record of what was actually published on each day. Used by weekly_check.py.
"""
import csv, json, os, sys

MODEL = "E-2026-12-05"  # change when the live scoring model changes (calibrated timing score + CNN-anchored F&G)
COLS = ["date", "logged_kst", "model", "theme", "score", "stage", "rank", "fg", "fg_stage", "r1", "r5", "sent", "macro"]


def main():
    src, logdir = sys.argv[1], sys.argv[2]
    d = json.load(open(src, encoding="utf-8"))
    path = os.path.join(logdir, "signals.csv")
    seen = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            seen = {(r["date"], r["theme"]) for r in csv.DictReader(fh)}
    m, o = d["meta"], d["overall"]
    rows = [{"date": m["priceDate"], "logged_kst": m["updatedKST"], "model": MODEL, "theme": "ALL",
             "score": o["score"], "stage": o["stage"], "rank": o["rank"], "fg": o["fg"], "fg_stage": o["fgStage"],
             "r1": o["spy"]["r1"], "r5": o["spy"]["r5"], "sent": o["sent"], "macro": o["macro"]}]
    for b in d["baskets"]:
        rows.append({"date": m["priceDate"], "logged_kst": m["updatedKST"], "model": MODEL, "theme": b["id"],
                     "score": b["score"], "stage": b["stage"], "rank": b["rank"], "fg": b["fg"], "fg_stage": b["fgStage"],
                     "r1": b["r1"], "r5": b["r5"], "sent": "", "macro": ""})
    new = [r for r in rows if (r["date"], r["theme"]) not in seen]
    os.makedirs(logdir, exist_ok=True)
    first = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if first:
            w.writeheader()
        w.writerows(new)
    print(f"logged {len(new)} rows for {m['priceDate']}")
    log_shadow(d, logdir)


SHADOW_COLS = ["date", "logged_kst", "model", "theme", "p", "stage"]


def log_shadow(d, logdir):
    """Shadow model (not shown on the page) -> signals_shadow.csv, same skip rule."""
    sh = d.get("shadow")
    if not sh:
        print("no shadow block"); return
    path = os.path.join(logdir, "signals_shadow.csv")
    seen = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            seen = {(r["date"], r["theme"]) for r in csv.DictReader(fh)}
    rows = [{"date": sh["date"], "logged_kst": d["meta"]["updatedKST"], "model": sh["model"], "theme": t,
             "p": v["p"], "stage": v["stage"]} for t, v in sh["themes"].items() if (sh["date"], t) not in seen]
    first = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SHADOW_COLS)
        if first:
            w.writeheader()
        w.writerows(rows)
    print(f"logged {len(rows)} shadow rows for {sh['date']}")


if __name__ == "__main__":
    main()

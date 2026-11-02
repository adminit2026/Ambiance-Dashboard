"""Independent expected-value computation for iteration 22 comparison tables. Prints JSON."""
import json
import sys
sys.path.insert(0, "/app/backend/tests")
from seed_iter22 import ROWS


def agg(year, mks=None):
    out = {}
    for d, mk, sku, q, a in ROWS:
        if not d.startswith(f"{year}-10"):
            continue
        if mks and mk not in mks:
            continue
        o = out.setdefault(sku, {"units": 0, "rev": 0.0})
        o["units"] += q
        o["rev"] += a
    return out


def build(key, mks=None):
    cur, prev = agg(2026, mks), agg(2025, mks)
    rk = lambda m: {s: i + 1 for i, s in enumerate(sorted(m, key=lambda s: -m[s][key]))}
    cr, pr = rk(cur), rk(prev)
    ct = sorted([s for s in cr if cr[s] <= 20], key=lambda s: cr[s])
    pt = sorted([s for s in pr if pr[s] <= 20], key=lambda s: pr[s])
    rows = []
    for s in ct + [x for x in pt if x not in ct]:
        cv = cur.get(s, {}).get(key, 0)
        pv = prev.get(s, {}).get(key, 0)
        st = "RETAINED" if s in ct and s in pt else "NEW" if s in ct else "DROPPED"
        rows.append({"sku": s, "prev_rank": pr.get(s), "prev": pv if s in prev else None,
                     "cur_rank": cr.get(s), "cur": cv if s in cur else None,
                     "yoy": round((cv - pv) / pv * 100, 1) if pv else None, "status": st})
    return rows


if __name__ == "__main__":
    mks = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    print(json.dumps({"revenue": build("rev", mks), "units": build("units", mks)}))

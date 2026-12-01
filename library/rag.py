#!/usr/bin/env python3
"""Khao recipe library: retrieval over catalog.json (no model, no server, no cost).

The library is catalog.json itself; this file indexes it and answers three questions:

  select   which dishes may this user see, best first?   (hard safety filter, then ranking)
  gaps     which settings combinations have the fewest dishes?  (what the daily Claude run should write next)
  near     is a proposed dish already in the library?   (stops the daily run adding repeats)

Safety comes first and is never ranked away: a dish that fails a setting is removed before any
scoring, exactly like Engine.standingHardPass in the iOS app and DietCheck.kt on Android.
"if" values (needs a swap, e.g. gluten-free hing) are shown only when the user allows swaps.

  python3 library/rag.py select --diet veg --jain --allergens nuts,peanut --like "dal,comfort" -k 10
  python3 library/rag.py gaps [--min 25]
  python3 library/rag.py near "Jain Paneer Tikka" --ingredients "paneer,capsicum,curd"
"""
import os, argparse, json, math, os, re, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(HERE, "..", "catalog.json")
DRANK = {"veg": 0, "egg": 1, "nonveg": 2}
STOP = set("and or the a of with in to for on fresh chopped sliced diced cup cups tsp tbsp g ml".split())


def load(path=CAT):
    return json.load(open(path, encoding="utf-8"))["recipes"]


def words(s):
    return [w for w in re.findall(r"[a-z]+", s.lower()) if w not in STOP and len(w) > 2]


def doc_text(r):
    ing = " ".join(i.get("key", "") + " " + i["name"] for i in r["ingredients"])
    return " ".join([r["name"], r["name"], r.get("cuisine", ""), r.get("rcat", ""), " ".join(r.get("tags", [])), ing])


class Index:
    """BM25 over name, cuisine, tags and ingredients."""

    def __init__(self, recipes):
        self.R = recipes
        self.docs = [Counter(words(doc_text(r))) for r in recipes]
        self.len = [sum(d.values()) for d in self.docs]
        self.avg = sum(self.len) / max(1, len(self.len))
        df = Counter(w for d in self.docs for w in d)
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def score(self, i, q, k1=1.4, b=0.75):
        d, L = self.docs[i], self.len[i]
        s = 0.0
        for w in q:
            f = d.get(w)
            if f:
                s += self.idf.get(w, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * L / self.avg))
        return s


def passes(r, s):
    """Hard filter. s = user settings dict. Returns False the moment any rule fails."""
    if DRANK[r["diet"]] > DRANK[s.get("diet", "nonveg")]:
        return False
    if s.get("vegan") and not r.get("vegan"):
        return False
    if s.get("jain") and not r.get("jain"):
        return False
    if s.get("noOG") and not r.get("noOG"):
        return False
    if set(s.get("allergens", [])) & set(r.get("allergens", [])):
        return False
    ok = ("yes", "if") if s.get("allowSwaps", True) else ("yes",)
    for flag, need in (("gf", "glutenFree"), ("halal", "halal"), ("kosher", "kosher"), ("lactoseFree", "lactoseFree")):
        if s.get(need) and r.get(flag, "no") not in ok:
            return False
    text = doc_text(r).lower()
    if any(w.lower() in text for w in s.get("avoid", [])):
        return False
    if s.get("fasting") and "sattvik" not in r.get("tags", []):
        return False
    if s.get("meal") and s["meal"] not in r.get("meals", []):
        return False
    return True


def select(recipes, settings, like="", k=10, index=None):
    idx = index or Index(recipes)
    q = words(like)
    cand = [i for i, r in enumerate(recipes) if passes(r, settings)]
    ranked = sorted(cand, key=lambda i: (-(idx.score(i, q) if q else 0), -recipes[i].get("pop", 0)))
    out, seen_c = [], Counter()
    for i in ranked:  # light variety: at most 3 from one cuisine in a page
        c = recipes[i].get("rcat")
        if seen_c[c] >= 3 and len(ranked) > k * 2:
            continue
        seen_c[c] += 1
        out.append(recipes[i])
        if len(out) >= k:
            break
    return out, len(cand)


PROFILES = {  # settings people actually pick; the daily run fills the thinnest first
    "jain": {"diet": "veg", "jain": True, "noOG": True},
    "vegan": {"diet": "veg", "vegan": True},
    "vegan+gf": {"diet": "veg", "vegan": True, "glutenFree": True, "allowSwaps": False},
    "veg+gf": {"diet": "veg", "glutenFree": True, "allowSwaps": False},
    "noOG": {"diet": "veg", "noOG": True},
    "fasting": {"diet": "veg", "fasting": True},
    "nut-free veg": {"diet": "veg", "allergens": ["nuts", "peanut"]},
    "dairy-free veg": {"diet": "veg", "allergens": ["dairy"]},
    "halal": {"diet": "nonveg", "halal": True, "allowSwaps": False},
    "egg (no meat)": {"diet": "egg"},
    "gluten+dairy-free": {"diet": "nonveg", "glutenFree": True, "allergens": ["dairy"], "allowSwaps": False},
}


def gaps(recipes, minimum=25):
    rows = []
    for name, s in PROFILES.items():
        for meal in ("b", "l", "d", "s"):
            n = sum(1 for r in recipes if passes(r, dict(s, meal=meal)))
            rows.append((n, name, meal))
    rows.sort()
    return [(n, p, m) for n, p, m in rows if n < minimum] or rows[:10]


def near(recipes, name, ingredients=""):
    key = re.sub(r"[^a-z]", "", name.lower())
    q = set(words(name + " " + ingredients))
    hits = []
    for r in recipes:
        if re.sub(r"[^a-z]", "", r["name"].lower()) == key:
            return [(1.0, r["id"], r["name"])]
        d = set(words(r["name"] + " " + " ".join(i.get("key", "") + " " + i["name"] for i in r["ingredients"])))
        j = len(q & d) / max(1, len(q))  # share of the proposed dish already covered by this one
        if j >= 0.6:
            hits.append((round(j, 2), r["id"], r["name"]))
    return sorted(hits, reverse=True)[:5]


def liked(R, path, min_votes=3):
    """What users swipe yes on (1 Dec 2026): reads library/signals.json, the anonymous
    per-dish yes/no totals the apps send (synced from GET /signals/summary). Prints the
    best-liked dishes and the cuisines, kinds and tags they share, so the daily extender
    can add more dishes like them. Nothing here identifies anyone."""
    if not os.path.exists(path):
        print("no signals yet (%s missing): aim at the gaps only" % path); return
    sig = json.load(open(path))
    by = {r["id"]: r for r in R}
    rows = []
    for d in sig.get("dishes", []):
        y, n = int(d.get("yes") or 0), int(d.get("no") or 0)
        if d.get("id") in by and y + n >= min_votes:
            rows.append(((y + 1) / (y + n + 2), y, n, by[d["id"]]))
    rows.sort(key=lambda t: (-t[0], -t[1]))
    print("signals since %s: %d dishes with at least %d swipes" % (sig.get("since", "?"), len(rows), min_votes))
    if not rows:
        print("not enough swipes yet: aim at the gaps only"); return
    top = [t for t in rows if t[0] >= 0.6][:30]
    from collections import Counter
    cu, kinds, tags = Counter(), Counter(), Counter()
    for _, y, n, r in top:
        cu[r.get("cuisine")] += 1; kinds[r.get("rcat")] += 1; tags.update(r.get("tags", []))
    print("most liked:")
    for sc, y, n, r in top[:15]:
        print("  %.2f  yes %d / no %d  %s | %s | %s" % (sc, y, n, r["name"], r.get("cuisine"), r.get("rcat")))
    print("liked cuisines:", ", ".join("%s (%d)" % kv for kv in cu.most_common(6)))
    print("liked kinds:", ", ".join("%s (%d)" % kv for kv in kinds.most_common(6)))
    print("liked tags:", ", ".join("%s (%d)" % kv for kv in tags.most_common(10)))
    worst = [t for t in sorted(rows, key=lambda t: (t[0], -t[2])) if t[0] < 0.5][:5]
    if worst: print("least liked (add fewer like these):", "; ".join("%s (yes %d / no %d)" % (r["name"], y, n) for _, y, n, r in worst))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--diet", default="nonveg", choices=list(DRANK))
    for f in ("vegan", "jain", "noOG", "glutenFree", "halal", "kosher", "lactoseFree", "fasting", "noSwaps"):
        s.add_argument("--" + f, action="store_true")
    s.add_argument("--allergens", default="")
    s.add_argument("--avoid", default="")
    s.add_argument("--meal", default="")
    s.add_argument("--like", default="")
    s.add_argument("-k", type=int, default=10)
    g = sub.add_parser("gaps")
    g.add_argument("--min", type=int, default=25)
    lk = sub.add_parser("liked")
    lk.add_argument("--signals", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "signals.json"))
    lk.add_argument("--min", type=int, default=3)
    n = sub.add_parser("near")
    n.add_argument("name")
    n.add_argument("--ingredients", default="")
    a = ap.parse_args()
    R = load()
    if a.cmd == "select":
        st = {"diet": a.diet, "allergens": [x for x in a.allergens.split(",") if x], "avoid": [x for x in a.avoid.split(",") if x],
              "allowSwaps": not a.noSwaps, "meal": a.meal}
        for f in ("vegan", "jain", "noOG", "glutenFree", "halal", "kosher", "lactoseFree", "fasting"):
            st[f] = getattr(a, f)
        out, total = select(R, st, a.like, a.k)
        print("%d dishes pass these settings; top %d:" % (total, len(out)))
        for r in out:
            print(" ", r["id"], "|", r["name"], "|", r.get("cuisine"), "|", ",".join(r["allergens"]) or "no listed allergens")
    elif a.cmd == "liked":
        liked(R, a.signals, a.min)
    elif a.cmd == "gaps":
        for cnt, prof, meal in gaps(R, a.min):
            print("%4d  %-18s %s" % (cnt, prof, {"b": "breakfast", "l": "lunch", "d": "dinner", "s": "snack"}[meal]))
    else:
        for h in near(R, a.name, a.ingredients):
            print(h)


if __name__ == "__main__":
    main()

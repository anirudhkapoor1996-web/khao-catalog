#!/usr/bin/env python3
"""Add Claude-written recipes to the Khao library safely, or re-check the whole library.

  python3 library/add_recipes.py library/sources/claude-YYYY-MM-DD.txt [more files]   # add + check + write
  python3 library/add_recipes.py --check                                               # check only
  python3 library/add_recipes.py --apply-fixes                                         # write claude_fixes.txt changes only

Every dish passes four checks in this order and the strictest answer wins:
  1. Claude's own labels in the source line          (allergens, veg/egg/meat, vegan, Jain, no onion/garlic)
  2. harvest.py ingredient rules                     (derive_allergens / derive_flags / infer_diet)
  3. diet_check.py + recipe_gate.py                  (gluten-free, halal, kosher, lactose-free, Jain, allergens)
  4. claude_apply.py                                 (steps words, compound ingredients, Claude's per-dish fixes)
Then it refuses to write unless: diet_check --verify passes, harvest --selftest passes, the apps' own feed
rules pass (harvest.feed_failures), every gf/halal/kosher "if" carries a note the apps can show, ids and names are unique, and NO existing dish got a weaker label.
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "library")
sys.path.insert(0, ROOT); sys.path.insert(0, LIB)
import harvest as H, build_new as B
DR = {"veg": 0, "egg": 1, "nonveg": 2}; RK = {"yes": 0, "if": 1, "no": 2}

def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode: sys.exit("FAILED: %s\n%s\n%s" % (" ".join(cmd), p.stdout[-2000:], p.stderr[-2000:]))
    return p.stdout

def weaker(old, new):
    bad = []
    o = {x["id"]: x for x in old}
    for x in new:
        y = o.get(x["id"])
        if not y: continue
        if set(y["allergens"]) - set(x["allergens"]): bad.append(x["id"] + " allergen removed")
        if DR[x["diet"]] < DR[y["diet"]]: bad.append(x["id"] + " diet loosened")
        for f in ("vegan", "jain", "noOG"):
            if x.get(f) and not y.get(f): bad.append(x["id"] + " " + f + " loosened")
        for f in ("gf", "lactoseFree", "halal", "kosher"):
            if RK[x.get(f, "no")] < RK[y.get(f, "no")]: bad.append(x["id"] + " " + f + " loosened")
    missing = set(o) - {x["id"] for x in new}
    return bad + [m + " dish disappeared" for m in missing]

def main():
    flags = [a for a in sys.argv[1:] if a.startswith("-")]
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if set(flags) - {"--check", "--apply-fixes"} or ("--check" in flags and "--apply-fixes" in flags) or (flags and args):
        sys.exit(__doc__ + "\nUSAGE ERROR: unknown or mixed options %s (nothing written)" % flags)
    if not flags and not args:
        sys.exit(__doc__ + "\nUSAGE ERROR: give recipe files, --check or --apply-fixes (nothing written)")
    for a in args:
        if not glob.glob(a): sys.exit("FAILED no file matches %s (nothing written)" % a)
    live_path = os.path.join(ROOT, "catalog.json")
    live = json.load(open(live_path, encoding="utf-8"))
    work = tempfile.mkdtemp(prefix="khao-lib-")
    for f in ("diet_check.py", "recipe_gate.py", "harvest.py"):
        shutil.copy(os.path.join(ROOT, f), work)
    cat = json.loads(json.dumps(live))
    if args:
        names = [re.sub(r"[^a-z]", "", x["name"].lower()) for x in cat["recipes"]]
        start = sum(1 for x in cat["recipes"] if x["id"].startswith("CLD-"))
        new = B.build([p for a in args for p in sorted(glob.glob(a))], names, start)
        cat["recipes"] += new
        print("adding", len(new))
        if not new: sys.exit("FAILED every recipe in those files is a duplicate or empty (nothing written)")
    json.dump(cat, open(os.path.join(work, "catalog.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    run([sys.executable, "diet_check.py", "--apply"], work)
    run([sys.executable, "recipe_gate.py", "catalog.json", "--apply"], work)
    run([sys.executable, os.path.join(LIB, "claude_apply.py"), os.path.join(work, "catalog.json"),
         os.path.join(LIB, "claude_fixes.txt"), os.path.join(work, "out.json"), os.path.join(work, "claude_report.json")], work)
    shutil.copy(os.path.join(work, "out.json"), os.path.join(work, "catalog.json"))
    print(run([sys.executable, "diet_check.py", "--verify"], work).strip().splitlines()[-1])
    print(run([sys.executable, "harvest.py", "--selftest"], work).strip().splitlines()[-1][:80])
    out = json.load(open(os.path.join(work, "catalog.json"), encoding="utf-8"))
    R = out["recipes"]
    for x in R: x["allergens"] = sorted(set(x["allergens"]))   # same set, stable order: a re-run is a true no-op
    ff = H.feed_failures(R)
    import claude_apply as CA
    si = CA.silent_ifs(R)
    if si: sys.exit("FAILED an if with no note the apps can show: %s" % si[:10])
    if ff: sys.exit("FAILED app feed rules: %s" % ff[:5])
    if len({x["id"] for x in R}) != len(R): sys.exit("FAILED duplicate ids")
    key = lambda L: sum(1 for _ in L) - len({re.sub(r"[^a-z]", "", x["name"].lower()) for x in L})
    if key(R) > key(live["recipes"]): sys.exit("FAILED a new dish repeats an existing name")
    bad = weaker(live["recipes"], R)
    if bad: sys.exit("FAILED weaker labels: %s" % bad[:10])
    if "--check" in flags:
        print("CHECK OK: %d dishes, nothing written" % len(R)); return
    norm = lambda L: [dict(x, allergens=sorted(set(x["allergens"]))) for x in L]
    if R == norm(live["recipes"]):
        print("NO CHANGE: %d dishes, version %d kept, nothing written" % (len(R), live["version"])); return
    out["version"] = live["version"] + 1
    json.dump(out, open(live_path + ".new", "w"), ensure_ascii=False, separators=(",", ":"))
    os.replace(live_path + ".new", live_path)
    print("WROTE catalog.json: %d dishes, version %d" % (len(R), out["version"]))

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Khao Claude safety pass, step 2: make dishes STRICTER, never looser.
 (a) consistency rules between fields, (b) risky words that appear only in the steps,
 (c) Claude's per-dish fixes from fixes.txt ("ID op op ... # why"; ops: +allergen V0 J0 O0
     D=egg|nonveg G=if|no L=if|no H=if|no K=if|no).
Asserts monotone: no allergen removed, no flag loosened. Writes catalog + report.
Usage: claude_apply.py catalog.json fixes.txt out_catalog.json report.json"""
import json, os, re, sys
RANK = {'yes': 0, 'if': 1, 'no': 2}
DRANK = {'veg': 0, 'egg': 1, 'nonveg': 2}
SAFE_FLOUR = r"(rice|corn|gram|chickpea|besan|tapioca|almond|coconut|buckwheat|kuttu|singhara|rajgira|millet|jowar|bajra|ragi|potato|arrowroot|oat)\s*(flour|atta)|cornflour|cornstarch"
NOT_FOOD = r"coconut (milk|cream)|(almond|oat|soy|soya|rice|cashew) milk|(peanut|nut|almond|cocoa|apple|cashew|vegan|plant) butter|butter ?beans?|butternut|butter lettuce|cream of tartar|fish slice|fish (it )?out|meat (grinder|mincer|thermometer|mallet)|wine glass(es)?|(long|thin|fat) sausages?|sausage[- ]shape[d]?|into (\w+ )?sausages|sausages about|(red|white|rice|sherry|wine) (wine )?vinegar|ginger ale|egg ?plant|in turkey|love naan bread and tandoori chicken|(no|without|not|instead of|job|work of|where)( the)? (onions?|garlic)(,? (or|and|no) (no )?(onions?|garlic))?|(like|pourable|into a|silky) cream|stands in for (the )?potato(es)?|(without|no|instead of) (the |any )?(cream|butter|milk|ghee|eggs?|cheese|meat)"
STEP = [  # (regex on steps, effect)
 (r"\b(eggs?|yolks?|mayo|mayonnaise)\b", '+egg'),
 (r"\b(butter|ghee|cream|cheese|paneer|milk|curd|yog[h]?urt|dahi|malai|khoya|khoa)\b", '+dairy'),
 (r"\bhoney\b", 'V0 J0'),
 (r"\b(fish|anchov\w*|bonito|dashi|worcestershire|fish sauce)\b", '+fish'),
 (r"\bfurikake\b", '+fish +sesame'),
 (r"\b(prawns?|shrimps?|crabs?|lobsters?|oysters?|oyster sauce|clams?|mussels?|squid|scallops?)\b", '+shellfish'),
 (r"\b(almonds?|cashews?|pistachios?|walnuts?|pecans?|hazelnuts?|pine nuts?)\b", '+nuts'),
 (r"\b(peanuts?|groundnuts?)\b", '+peanut'),
 (r"\b(sesame|til|tahini)\b", '+sesame'),
 (r"\b(soy|soya|tofu|miso|tempeh)\b", '+soy'),
 (r"\bmustard\b", '+mustard'),
 (r"\b(wheat|maida|atta|semolina|sooji|suji|rava|breadcrumbs?|crumbs|noodles|pasta|beer|seitan|couscous|bulgur)\b", '+gluten'),
 (r"\b(onions?|garlic|shallots?|leeks?|chives?|spring onions?|scallions?)\b", 'O0 J0'),
 (r"\b(potato(es)?|carrots?|beetroots?|radish(es)?|ginger|turnips?|yam|arbi|sweet potato(es)?)\b", 'J0'),
 (r"\b(lard|bacon|ham|pork|chicken|mutton|lamb|beef|meat|sausages?|chorizo|pancetta|prosciutto|veal|duck|turkey)\b", 'D=nonveg'),
 (r"\b(pork|lard|bacon|ham|pancetta|prosciutto|chorizo)\b", 'H=no'),
 (r"\b(wine|beer|sherry|mirin|sake|rum|brandy|vodka|whisky|whiskey|cognac)\b", 'H=no J0'),
 (r"\bgelatin[e]?\b", 'D=nonveg'),
 (r"\b(hing|asafoetida)\b", 'G=if'),
]
INGR = [  # compound ingredients whose usual shop version hides gluten (hing) - stricter only
 (r"sambar|rasam|bisi bele|asafoetida|\bhing\b|pav bhaji masala|jain masala|kitchen king", 'G=if'),
 (r"gelatin|isinglass|\blard\b|\bsuet\b|dripping|goose fat|duck fat|beef fat|chicken fat|bone broth", 'D=nonveg H=if K=if'),
]
INGR_NV = [
 (r"(?<!vegetarian )(?<!vegan )\b(red|green|yellow|massaman|panang|thai|kroeung|laksa|khao soi|rempah|sambal|curry) (curry )?paste", '+shellfish'),
 (r"(?<!vegan )\bkimchi\b", '+fish +shellfish'),
]
# Veg and egg dishes: name the vegetarian version of ingredients whose usual shop version is not vegetarian.
VEG_RENAME = [
 (r"^(parmesan|parmigiano[- ]reggiano|pecorino( romano)?|grana padano|gruy[e\u00e8]re|gorgonzola|manchego)\b", lambda n: 'Vegetarian ' + n.lower()),
 (r"^(stock|broth|stock cube|veg stock / broth)$", lambda n: 'Vegetable stock'),
 (r"^(red|green|yellow|thai|massaman|panang|thai red|thai green)( curry)? (curry )?paste$", lambda n: 'Vegetarian ' + n.lower()),
 (r"^kimchi$", lambda n: 'Vegan kimchi'),
 (r"^(noodles|hakka noodles|chow mein noodles)$", lambda n: 'Eggless ' + n.lower()),
 (r"^(potato )?gnocchi$|^potato gnocchi$", lambda n: 'Eggless potato gnocchi'),
 (r"marshmallows?|^(jelly|jello|jelly crystals|gummy bears|gummies|jelly babies)$", lambda n: 'Vegetarian ' + n.lower()),
 (r"^(wheat noodles|egg-free noodles|thin noodles|fried noodles)$", lambda n: 'Eggless ' + n.lower()),
 (r"^(lasagn[ae] sheets|fettuccine|tagliatelle|fresh pasta|ravioli|tortellini|pappardelle)$", lambda n: 'Eggless ' + n.lower()),
]
VEGAN_RENAME = r"^(bread|white bread|sliced bread|burger buns?|buns?|pav|paratha|parotta|naan|tortillas?|flour tortillas?|granola|instant noodles|curry roux|puff pastry|shortcrust pastry|dark chocolate|chocolate|chocolate chips|biscuits?|digestive biscuits|wonton wrappers|dumpling wrappers)$"
def veg_names(x, log):
    if x['diet'] == 'nonveg': return
    if x['vegan']:  # shop versions of these often carry milk, butter, egg, lard or honey
        for i in x['ingredients']:
            if re.search(VEGAN_RENAME, i['name'].strip(), re.I):
                old = i['name']; i['name'] = 'Vegan ' + old.lower(); log.append(('RENAME ' + i['name'], 'vegan version of "%s"' % old))
    for i in x['ingredients']:
        n = i['name']
        if re.search(r'vegetarian|vegan|eggless|vegetable', n, re.I): continue
        for rx, f in VEG_RENAME:
            if x['diet'] == 'egg' and f(n).startswith('Eggless'): continue  # egg pasta is fine in an egg dish
            if re.search(rx, n, re.I):
                i['name'] = f(n); log.append(('RENAME ' + i['name'], 'veg version of "%s"' % n)); break
    st = ' '.join(x.get('steps', [])).lower(); ingt = ' '.join(i['name'] for i in x['ingredients']).lower()
    if not ({"stock", "broth"} & IGN.get(x["id"], set())) and re.search(r"\b(stock|broth|bouillon)\b", re.sub(r"(veg|vegetable|mushroom|kombu|veggie)\s+(stock|broth|bouillon)", " ", st)) and not re.search(r"stock|broth|bouillon", ingt):
        x['ingredients'].append({'name': 'Vegetable stock', 'qty': 'as needed', 'key': 'vegetable stock'})
        log.append(('ADD Vegetable stock', 'steps use stock; this names the vegetarian one'))
def ops_apply(x, ops, why, log):
    for op in ops.split():
        before = None
        if op.startswith('+'):
            a = op[1:]
            if a not in x['allergens']:
                x['allergens'].append(a); before = '+' + a
        elif op in ('V0', 'J0', 'O0'):
            k = {'V0': 'vegan', 'J0': 'jain', 'O0': 'noOG'}[op]
            if x[k]: x[k] = False; before = op
        elif op.startswith('D='):
            v = op[2:]
            if DRANK[v] > DRANK[x['diet']]: before = 'D %s->%s' % (x['diet'], v); x['diet'] = v
        else:
            k = {'G': 'gf', 'L': 'lactoseFree', 'H': 'halal', 'K': 'kosher'}[op[0]]; v = op[2:]
            if RANK[v] > RANK[x.get(k, 'yes')]: before = '%s %s->%s' % (op[0], x.get(k), v); x[k] = v
        if before: log.append((before, why))
def derive(x, log):
    A = set(x['allergens'])
    if A & {'dairy', 'egg', 'fish', 'shellfish'} or x['diet'] != 'veg':
        if x['vegan']: x['vegan'] = False; log.append(('V0', 'animal allergen or not veg'))
    if A & {'egg', 'fish', 'shellfish'} or x['diet'] != 'veg':
        if x['jain']: x['jain'] = False; log.append(('J0', 'egg, fish or meat'))
    if A & {'fish', 'shellfish'} and x['diet'] != 'nonveg':
        log.append(('D %s->nonveg' % x['diet'], 'fish or shellfish')); x['diet'] = 'nonveg'
    if 'egg' in A and x['diet'] == 'veg':
        log.append(('D veg->egg', 'egg')); x['diet'] = 'egg'
    if 'gluten' in A and x.get('gf') == 'yes':
        x['gf'] = 'no'; log.append(('G yes->no', 'gluten listed'))
    if 'dairy' in A and x.get('lactoseFree') == 'yes':
        x['lactoseFree'] = 'if'; log.append(('L yes->if', 'dairy listed'))
# An "if" the app cannot explain is a silent if: the card shows no "Use X" / "Check: X" note (1 Dec 2026: 8 dishes
# went gf yes->if here with no reason, and the Android test of the live feed failed). Every if this pass leaves
# behind must carry a reason the apps read: dietWhy (diet_check's swap) or a checkAlerts line "rule:label:what".
ALERT_KEY = {'gf': 'gluten', 'halal': 'halal', 'kosher': 'kosher'}
def has_reason(x, k):
    if (x.get('dietWhy') or {}).get(k): return True
    for a in x.get('checkAlerts') or []:
        p = a.split(':', 2)
        if len(p) == 3 and p[0] == ALERT_KEY[k] and p[1] in ('maybe', 'label') and p[2].strip(): return True
    return False
def silent_ifs(R):
    return ['%s %s' % (x['id'], k) for x in R for k in ALERT_KEY if x.get(k) == 'if' and not has_reason(x, k)]
def trigger(x, k):
    """The ingredient or steps word that made rule k an if, or None."""
    tag = {'gf': 'G=if', 'halal': 'H=if', 'kosher': 'K=if'}[k]
    ingt = ' '.join(i['name'] for i in x['ingredients']).lower()
    for rx, eff in INGR:
        if tag in eff.split():
            m = re.search(rx, ingt)
            if m: return m.group(0)
    st = re.sub(NOT_FOOD, ' ', re.sub(SAFE_FLOUR, ' ', ' '.join(x.get('steps', [])).lower()))
    for rx, eff in STEP:
        if tag in eff.split():
            m = re.search(rx, st)
            if m: return m.group(0)
    return None
def explain_ifs(x, log):
    for k in ALERT_KEY:
        if x.get(k) != 'if' or has_reason(x, k): continue
        t = trigger(x, k)
        if k == 'gf':
            item = {'sambar': 'sambar powder', 'rasam': 'rasam powder', 'bisi bele': 'bisi bele bath powder',
                    'hing': 'hing', 'asafoetida': 'hing'}.get(t, t) or 'packaged spices'
            line = 'gluten:label:%s (can carry wheat, read the pack)' % item
        elif k == 'halal':
            line = 'halal:maybe:%s (must come from a halal source)' % (t or 'animal ingredients')
        else:
            line = 'kosher:maybe:%s (must be kosher-certified)' % (t or 'animal ingredients')
        x['checkAlerts'] = (x.get('checkAlerts') or []) + [line]
        log.append(('ALERT ' + line, 'an if needs a note the apps can show'))
def snap(x):
    return (frozenset(x['allergens']), x['diet'], x['vegan'], x['jain'], x['noOG'], x.get('gf'), x.get('lactoseFree'), x.get('halal'), x.get('kosher'))
def stricter_or_same(a, b):
    return (a[0] <= b[0] and DRANK[a[1]] <= DRANK[b[1]] and (a[2] or not b[2]) and (a[3] or not b[3]) and (a[4] or not b[4])
            and all(RANK[p or 'yes'] <= RANK[q or 'yes'] for p, q in zip(a[5:], b[5:])))
IGN = {}
REN = {}
def main(cat, fixes, out, rep):
    c = json.load(open(cat)); R = c['recipes']; by = {x['id']: x for x in R}
    # Only a dish Claude actually read (listed in claude_reviewed.txt) or wrote (CLD- ids) is stamped claude-v1.
    # Every other dish still gets these stricter-only rules, stamped claude-rules-v1, until Claude reads it.
    rv = os.path.join(os.path.dirname(os.path.abspath(fixes)), 'claude_reviewed.txt')
    READ = set(open(rv).read().split()) if os.path.exists(rv) else set()
    F = {}
    for line in open(fixes):
        line = line.strip()
        if not line or line.startswith('#'): continue
        body, _, why = line.partition('#'); p = body.split()
        if re.fullmatch(r'n\d+', p[0]): p[0] = R[int(p[0][1:])]['id']
        if len(p) > 1 and p[1] == 'RENAME':  # Claude: name the safe version of a compound ingredient
            old, _, new = ' '.join(p[2:]).partition('>>'); old, new = old.strip(), new.strip()
            hit = [i for i in by[p[0]]['ingredients'] if i['name'] == old]
            if not hit and any(i['name'] == new for i in by[p[0]]['ingredients']): continue  # already renamed (re-run)
            if len(hit) != 1: sys.exit('rename miss %s %r' % (p[0], old))
            REN.setdefault(p[0], []).append((hit[0], new, why.strip())); continue
        if len(p) > 1 and p[1].startswith('!'):  # Claude: this steps word is not an ingredient of the dish
            IGN.setdefault(p[0], set()).update(w.lower() for w in p[1][1:].split(',')); continue
        if p[0] not in by: sys.exit('unknown id ' + p[0])
        F.setdefault(p[0], []).append((' '.join(p[1:]), why.strip() or 'claude read'))
    report = {}
    for x in R:
        b = snap(x); log = []
        st = ' '.join(x.get('steps', [])).lower()
        st_nosafe = re.sub(NOT_FOOD, ' ', re.sub(SAFE_FLOUR, ' ', st))
        ign = IGN.get(x['id'], set())
        ingt = ' '.join(i['name'] for i in x['ingredients']).lower()
        for ing, new, why in REN.get(x['id'], []):
            ing['name'] = new; log.append(('RENAME ' + new, 'claude: ' + why))
        if x['diet'] == 'nonveg':  # meat dishes: shop pastes that carry shrimp or fish
            nv_names = ' ; '.join(i['name'].lower() for i in x['ingredients'] if not re.search(r'vegetarian|vegan', i['name'], re.I))
            for rx, eff in INGR_NV:
                m = re.search(rx, nv_names)
                if m: ops_apply(x, eff, 'ingredient "%s" usually contains shrimp paste or fish sauce' % m.group(0), log)
        for rx, eff in INGR:
            m = re.search(rx, ingt)
            if m: ops_apply(x, eff, 'ingredient "%s" (shop versions often contain wheat)' % m.group(0), log)
        for rx, eff in STEP:
            m = next((m for m in re.finditer(rx, st_nosafe) if m.group(0) not in ign), None)
            if m and not re.search(rx, ingt):
                ops_apply(x, eff, 'steps mention "%s"' % m.group(0), log)
        for ops, why in F.get(x['id'], []):
            ops_apply(x, ops, 'claude: ' + why, log)
        derive(x, log)
        veg_names(x, log)
        explain_ifs(x, log)
        x['checkedBy'] = 'gate-v1+claude-v1' if (x['id'] in READ or x['id'].startswith('CLD-')) else 'gate-v1+claude-rules-v1'
        assert stricter_or_same(b, snap(x)), x['id']
        if log: report[x['id']] = {'name': x['name'], 'changes': log}
    left = silent_ifs(R)
    if left: sys.exit('silent if left (no note the apps can show): %s' % left[:10])
    c['version'] = c['version'] + 1
    json.dump(c, open(out, 'w'), ensure_ascii=False, separators=(',', ':'))
    json.dump(report, open(rep, 'w'), ensure_ascii=False, indent=1)
    from collections import Counter
    print('dishes changed', len(report), 'version', c['version'])
    print(Counter(ch[0].split()[0] if ch[0][0] != '+' else ch[0] for v in report.values() for ch in v['changes']).most_common(30))
if __name__ == '__main__':
    main(*sys.argv[1:5])

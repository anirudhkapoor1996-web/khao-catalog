#!/usr/bin/env python3
"""Turn Claude-written recipe lines (new_*.txt) into Khao dishes, using harvest.py's own
ingredient keys and allergen rules so the rule checker and Claude both decide (stricter wins)."""
import json, re, sys, glob, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # repo root, for harvest.py
import harvest as H
DR = {'veg': 0, 'egg': 1, 'nonveg': 2}
PAL = {'northindian': ['#FF9D5C', '#E8431A'], 'southindian': ['#F7C548', '#D9822B'], 'gujarati': ['#FFD166', '#EF8354'],
       'sweets': ['#F4A6C1', '#C9557A'], 'healthy': ['#8BD3A0', '#2E8B57'], 'seafood': ['#7FC8F8', '#1E6091']}
def fp_for(spice, tags):
    t = set(tags)
    return {'spicy': min(spice, 5), 'sweet': 3 if 'sweet' in t else 0, 'sour': 2 if 'tangy' in t else 0, 'salty': 1,
            'umami': 2, 'bitter': 0, 'creamy': 3 if t & {'creamy', 'rich'} else 1, 'smoky': 2 if 'smoky' in t else 0,
            'tangy': 2 if 'tangy' in t else 0, 'herby': 2 if 'herby' in t or 'fresh' in t else 0}
def build(paths, existing_names, start=0):
    out, seen, n = [], set(existing_names), start
    for p in paths:
        for line in open(p, encoding='utf-8'):
            line = line.rstrip('\n')
            if not line.strip(): continue
            f = line.split('|')
            assert len(f) == 20, (p, len(f), line[:60])
            name, hindi, cuisine, rcat, diet, v, j, o, alg, spice, mins, rich, price, kcal, prot, tags, meals, emoji, ings, steps = f
            key = re.sub(r'[^a-z]', '', name.lower())
            if key in seen:
                print('SKIP duplicate name:', name); continue
            seen.add(key)
            ingl = []
            for part in ings.split(';'):
                nm, _, qty = part.partition('=')
                ingl.append({'name': nm.strip(), 'qty': qty.strip() or 'to taste', 'key': H.ing_key(nm.strip()) or nm.strip().lower()})
            # rule checker's view, unioned with Claude's: stricter wins
            d2 = H.infer_diet(ingl)
            diet = max(diet, d2, key=lambda d: DR[d])
            A = set(a for a in alg.split(',') if a) | set(H.derive_allergens(ingl))
            hv, hj, ho = H.derive_flags(ingl, diet)
            vegan = v == '1' and hv and diet == 'veg'
            jain = j == '1' and hj and diet == 'veg'
            noog = o == '1' and ho
            tagl = [t for t in tags.split(',') if t]
            if vegan and 'vegan' not in tagl: tagl.append('vegan')
            if 'fasting' in tagl and 'sattvik' not in tagl: tagl.append('sattvik')
            n += 1
            code = {'veg': 'V', 'egg': 'E', 'nonveg': 'NV'}[diet]
            out.append({'id': 'CLD-%s-%03d' % (code, n), 'name': name, 'hindi': hindi, 'cuisine': cuisine, 'diet': diet,
                        'vegan': vegan, 'jain': jain, 'noOG': noog, 'allergens': sorted(A),
                        'spice': int(spice), 'mins': int(mins), 'rich': int(rich), 'price': int(price), 'kcal': int(kcal),
                        'protein': int(prot), 'tags': tagl, 'meals': meals.split(','), 'emoji': emoji,
                        'rcat': rcat if rcat in H.KNOWN_RCATS else H.rcat_for(cuisine), 'pop': 0.5,
                        'colors': PAL.get(rcat, ['#FFB347', '#D2691E']), 'imageKeywords': ','.join(name.lower().split()[:2]),
                        'ingredients': ingl, 'steps': [s.strip() for s in steps.split(' / ')],
                        'fp': fp_for(int(spice), tagl), 'checkedBy': 'gate-v1+claude-v1'})
    return out
if __name__ == '__main__':
    cat = json.load(open(sys.argv[1]))
    names = [re.sub(r'[^a-z]', '', x['name'].lower()) for x in cat['recipes']]
    new = build(sorted(glob.glob(sys.argv[2])), names)
    json.dump(new, open(sys.argv[3], 'w'), ensure_ascii=False, indent=1)
    from collections import Counter
    print('new', len(new), Counter(x['diet'] for x in new), 'jain', sum(x['jain'] for x in new), 'vegan', sum(x['vegan'] for x in new))
    lost = [x['name'] for x in new if not x['jain'] and 'jain' in x['tags']]
    print('jain-tagged but jain off:', lost)

#!/usr/bin/env python3
"""Khao Claude safety pass, step 1: one compact line per dish for a human-grade (Claude) read.
Line: n|id|name|D=diet V=vegan J=jain O=noOG G=gf L=lactoseFree H=halal K=kosher|A=allergens|ingredients|S=risky words seen only in the steps
Usage: claude_lines.py catalog.json START END"""
import json, re, sys
RISK = r"\b(egg|eggs|yolk|mayo|mayonnaise|butter|ghee|cream|cheese|paneer|milk|curd|yogurt|yoghurt|dahi|malai|khoya|honey|gelatin|fish|anchov\w*|prawn\w*|shrimp|crab|lobster|oyster\w*|clam\w*|mussel\w*|squid|bonito|dashi|nuts?|almond\w*|cashew\w*|pistachio\w*|walnut\w*|peanut\w*|groundnut\w*|sesame|til|tahini|soy|soya|tofu|miso|mustard|wheat|flour|maida|atta|semolina|sooji|rava|bread\w*|crumbs|noodle\w*|pasta|beer|wine|sherry|mirin|sake|stock|broth|onion\w*|garlic|shallot\w*|leek\w*|chive\w*|hing|asafoetida|potato\w*|carrot\w*|ginger|beetroot|radish|lard|bacon|ham|pork|chicken|mutton|lamb|beef|meat|sausage|worcestershire|gochujang|doenjang|furikake|ketchup|vinegar|stuffing|batter|crust|pastry|garnish)\b"
c = json.load(open(sys.argv[1])); r = c['recipes']
a, b = int(sys.argv[2]), int(sys.argv[3])
for n, x in enumerate(r[a:b], a):
    ing = [i['name'] for i in x['ingredients']]
    low = ' '.join(ing).lower()
    steps = ' '.join(x.get('steps', [])).lower()
    extra = sorted({w for w in re.findall(RISK, steps) if w not in low})
    f = 'D=%s V=%d J=%d O=%d G=%s L=%s H=%s K=%s' % (x['diet'], x['vegan'], x['jain'], x['noOG'], x.get('gf'), x.get('lactoseFree'), x.get('halal'), x.get('kosher'))
    print('%d|%s|%s|%s|A=%s|%s|S=%s' % (n, x['id'], x['name'], f, ','.join(x['allergens']), '; '.join(ing), ','.join(extra)))

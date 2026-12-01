# Khao dish catalogue

The dish list the Khao iOS app reads. `catalog.json` is data only — no code.

Shape: `{"format": 1, "version": N, "recipes": [...]}`

The app installs a file only when `version` is higher than the one it already has, so bump `version` on every change or nothing happens. It also refuses any file that is smaller than the list built into the app, or that has duplicate ids, blank names, or no fasting / vegetarian / breakfast dishes. Any failure leaves the app on the dishes it already had.

## Recipe gate (18 Nov 2026)
recipe_gate.py reads every ingredient of every dish and writes gf, lactoseFree, halal, kosher (yes / if / no), dietWhy (reasons) and checkAlerts. It only ever makes a dish stricter. harvest.py runs it on every harvest and fails the step if the feed would be refused. Manual run: python3 recipe_gate.py catalog.json --apply --report DIR

## Recipe library and Claude safety pass (30 Nov 2026)

`catalog.json` is the recipe library (2,500 dishes, version 53). The apps pull it and choose dishes on the phone from the user's settings: the hard safety filter (diet, vegan, Jain, no onion/garlic, allergens, gluten-free, halal, kosher) runs first, then ranking by taste.

- `library/rag.py`: retrieval over the library. `select` (hard filter from settings, then BM25 ranking), `gaps` (settings with the fewest dishes), `near` (is a proposed dish already here?).
- `library/claude_apply.py` + `library/claude_fixes.txt`: Claude's per-dish safety read of every dish (stricter only, never looser), plus rules for words that appear only in the steps and compound shop ingredients (curry paste, kimchi, parmesan, stock, gelatin, suet, pav, bread).
- `library/add_recipes.py`: the only way new dishes go in. Four checks (Claude's labels, harvest rules, diet_check + recipe_gate, claude_apply), strictest answer wins. It refuses to write if any existing dish would get a weaker label, a check fails, or the apps' feed rules fail. `--check` re-checks the whole library without writing.
- `library/sources/`: the Claude-written recipe lines, one file per run.

No checker is perfect, so every dish with a diet or allergen label also shows the "check with the chef or recipe" note in the apps (dl_verify).

### Swipe signals (1 Dec 2026)
The apps send anonymous daily yes/no counts per dish code (no account, no device id, off switch in the app)
to the Khao server (`POST /signals`). `library/signals.json` is the last 30 days of totals
(`GET /signals/summary`), synced into this repo by a job on the Mac. `python3 library/rag.py liked`
prints what people swipe yes on; the daily Claude extender adds dishes like those plus the thinnest settings.

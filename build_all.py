"""Rebuild every derived data layer and the dashboard, from the base uwar.db.

Run order matters:
  - phase5 inserts the narration sources that phase5b/phase4 link to.
  - phase8 / phase2 / phase6 / phase7 each fetch from the open internet; the full
    run takes a few to several minutes and needs a connection. Each phase is
    idempotent — re-running replaces its own rows.

uwar.db (the base scene/place skeleton) must already exist — `phase1_schema.py`
creates it and is intentionally NOT in this list, because it wipes the DB.

Usage:
  python build_all.py          # run every phase, then rebuild index.html
  python build_all.py dash     # only rebuild index.html from current DB
"""
import subprocess, sys, os, time

HERE = os.path.dirname(os.path.abspath(__file__))
PHASES = [
    ('phase5_narration.py',         'base narration cards + sources'),
    ('phase5b_narration_extras.py', 'narration depth pass + duration normalisation'),
    ('phase4_events.py',            'conflict events (scattered map dots)'),
    ('phase3_frontline.py',         'frontline polygons + offensive/defence arrows'),
    ('phase8_unosat.py',            'UNOSAT building-damage points'),
    ('phase2_imagery.py',           'Esri Wayback historical satellite (slow)'),
    ('phase6_incidents.py',         'per-scene incidents + before/after (slow)'),
    ('phase7_osm.py',               '"places of daily life" POIs (Overpass)'),
    ('phase9_ucdp.py',              'UCDP GED conflict events (Uppsala)'),
    ('dashboard.py',                'render index.html'),
]

if not os.path.exists(os.path.join(HERE, 'uwar.db')):
    sys.exit('ERROR: uwar.db not found — run `python phase1_schema.py` first.')

steps = [PHASES[-1]] if (len(sys.argv) > 1 and sys.argv[1] == 'dash') else PHASES
start = time.time()
for i, (script, desc) in enumerate(steps, 1):
    print(f'\n=== [{i}/{len(steps)}] {script} — {desc} ===', flush=True)
    t = time.time()
    result = subprocess.run([sys.executable, os.path.join(HERE, script)], cwd=HERE)
    if result.returncode != 0:
        sys.exit(f'ERROR: {script} failed (exit code {result.returncode}).')
    print(f'--- {script} done in {time.time() - t:.0f}s ---', flush=True)

print(f'\nAll done in {time.time() - start:.0f}s. Open index.html in a browser.')

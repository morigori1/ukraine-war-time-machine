"""Phase 8: UNOSAT building-damage assessment points.

The before/after satellite swipe only reads clearly where a city was
comprehensively flattened. For everywhere else we use authoritative data: UNOSAT
(UNITAR) building-damage assessments — analysts classify individual structures
from high-resolution imagery as destroyed / severe / moderate / possible damage.

Source: the compiled UNOSAT damage labels published with the open-source
"ukraine-damage-mapping-tool" (ETH Zurich PRS) — 18,686 assessed points,
2022-03 to 2022-10. Original analysis: UNOSAT / UNITAR.

Filtered to the settlements covered by the Kyiv-2022 and South-2022 chapters and
stored in damage_point. Run after phase1_schema.py. Network required.
"""
import sqlite3, urllib.request, json, os, sys, collections, math

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
GEOJSON_URL = ('https://raw.githubusercontent.com/prs-eth/'
               'ukraine-damage-mapping-tool/main/data/unosat_labels.geojson')
UA = 'uwar-unosat/0.1'

# UNOSAT damage classification (standard UNITAR scheme, most severe first).
DAMAGE = {
    1: ('破壊',            '#d6332e'),   # Destroyed
    2: ('甚大な損傷',       '#e8732a'),   # Severe Damage
    3: ('中程度の損傷',     '#e8b13a'),   # Moderate Damage
    4: ('損傷の可能性',     '#9ac06a'),   # Possible Damage
    5: ('その他被害',       '#8aa0b8'),   # other classifications
    6: ('その他被害',       '#8aa0b8'),
    7: ('クレーター等',     '#8aa0b8'),   # impact craters / other artefacts
}

# UNOSAT city name -> story it belongs to in this project.
# Expanded so previously-unmapped UNOSAT cities (Chernihiv, Sumy, etc) are kept.
CITY_STORY = {
    # --- Kyiv-direction war (north + northeast spring 2022) ---
    'Irpin': 'kyiv2022', 'Hostomel': 'kyiv2022', 'Bucha': 'kyiv2022',
    'Borodyanka': 'kyiv2022', 'Makariv': 'kyiv2022', 'Vorzel': 'kyiv2022',
    'Moschun': 'kyiv2022', 'Antonov Airport': 'kyiv2022',
    'Chernihiv': 'kyiv2022', 'Sumy': 'kyiv2022',
    'Trostianets': 'kyiv2022', 'Okhtyrka': 'kyiv2022',
    # --- south chapter ---
    'Mariupol': 'south2022', 'Kherson': 'south2022',
    'Melitopol': 'south2022', 'Volnovakha': 'south2022',
    'Antonivka': 'south2022',
    # --- east / donbas chapter ---
    'Kharkiv': 'donbas2022', 'Sievierodonetsk': 'donbas2022',
    'Lysychansk': 'donbas2022', 'Rubizhne': 'donbas2022',
    'Avdiivka': 'donbas2022', 'Kramatorsk': 'donbas2022',
    'Shchastia': 'donbas2022',
    # --- black sea chapter ---
    'Mykolaiv': 'blacksea2022',
    # --- infrastructure chapter (civilian targets distant from front) ---
    'Kremenchuk': 'infra2022',
}

# How far an unlabelled point can be from a known city centroid and still be
# assigned that city's story (degrees ≈ 0.3° ≈ ~33 km at Ukrainian latitudes).
SPATIAL_FALLBACK_DEG = 0.30


def http(url, timeout=90):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def main():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS damage_point")
    cur.execute("""CREATE TABLE damage_point (
        id INTEGER PRIMARY KEY,
        story_code TEXT,
        city TEXT,
        lat REAL, lon REAL,
        damage_code INTEGER,
        damage_label TEXT,
        assess_date TEXT,
        source_id INTEGER)""")

    try:
        print('[phase8] downloading UNOSAT damage labels ...')
        data = json.loads(http(GEOJSON_URL))
    except Exception as e:
        print(f'[phase8][ERR] cannot fetch UNOSAT data: {e}', file=sys.stderr)
        con.close()
        return
    feats = data.get('features', [])
    print(f'[phase8] {len(feats)} assessed points downloaded.')

    cur.execute("""INSERT INTO source(kind, title, publisher, url, confidence_tier)
                   VALUES('dataset',
                          'ウクライナ建物被害評価（2022）',
                          'UNOSAT / UNITAR（ETH Zurich PRS 編集の公開版）',
                          ?, 'verified')""", (GEOJSON_URL,))
    src_id = cur.lastrowid

    # --- first pass: build centroids of every city in CITY_STORY, so untagged
    #     points can be assigned by proximity later ---
    centroid_acc = collections.defaultdict(lambda: [0.0, 0.0, 0])
    for ft in feats:
        p = ft.get('properties', {})
        c = p.get('city')
        if c not in CITY_STORY:
            continue
        g = ft.get('geometry') or {}
        if g.get('type') != 'Point':
            continue
        lon, lat = g['coordinates'][:2]
        centroid_acc[c][0] += lat
        centroid_acc[c][1] += lon
        centroid_acc[c][2] += 1
    centroids = {c: (la / n, lo / n) for c, (la, lo, n) in centroid_acc.items() if n}

    def assign_by_proximity(lat, lon):
        """Nearest CITY_STORY city centroid within SPATIAL_FALLBACK_DEG → (city, story).
        None if no centroid close enough."""
        best, best_d = None, SPATIAL_FALLBACK_DEG
        for c, (cla, clo) in centroids.items():
            d = math.hypot(lat - cla, lon - clo)
            if d < best_d:
                best_d, best = d, c
        if best:
            return best, CITY_STORY[best]
        return None, None

    kept = 0
    per_city = collections.Counter()
    per_story_dmg = collections.defaultdict(collections.Counter)
    spatial_assigned = 0
    for ft in feats:
        p = ft.get('properties', {})
        code = p.get('damage')
        if code not in DAMAGE:
            continue
        geom = ft.get('geometry') or {}
        if geom.get('type') != 'Point':
            continue
        lon, lat = geom['coordinates'][:2]
        city = p.get('city')
        story = CITY_STORY.get(city)
        if not story:
            # No usable city tag — try spatial fallback to nearest mapped city.
            city2, story = assign_by_proximity(lat, lon)
            if not story:
                continue
            city = city2 + '*'   # mark spatially-assigned with an asterisk
            spatial_assigned += 1
        label = DAMAGE[code][0]
        date = (p.get('date') or '')[:10]
        cur.execute("""INSERT INTO damage_point
            (story_code, city, lat, lon, damage_code, damage_label, assess_date, source_id)
            VALUES(?,?,?,?,?,?,?,?)""",
            (story, city, lat, lon, code, label, date, src_id))
        kept += 1
        per_city[city] += 1
        per_story_dmg[story][code] += 1

    con.commit()
    print(f'[phase8] damage points stored: {kept} '
          f'(of which {spatial_assigned} spatially assigned from city=NULL)')
    print('[phase8] per city (* = spatially assigned):')
    for c, n in per_city.most_common():
        print(f'  {c:22s} {n}')
    print('[phase8] per story / damage class:')
    for story in sorted(per_story_dmg):
        d = per_story_dmg[story]
        parts = ', '.join(f'{DAMAGE[k][0]}{d[k]}' for k in sorted(d))
        print(f'  {story:12s}: {parts}')
    con.close()


if __name__ == '__main__':
    main()

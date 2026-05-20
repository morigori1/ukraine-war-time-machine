"""Phase 7: the "places of daily life" layer (OSM POIs).

Behind the war damage there was an ordinary city — cafes, markets, parks,
theatres, schools, beaches. This phase queries OpenStreetMap (Overpass API) for
named, real, publicly-attested places of daily life around each settlement, so
the dashboard can show "people lived here" alongside the destruction.

Only OSM-attested, named features — no fabricated shops or reviews.

Run after phase1_schema.py. Network required. Re-runnable (clears poi).
"""
import sqlite3, urllib.request, urllib.parse, json, os, sys, time, collections

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
OVERPASS_ENDPOINTS = [
    'https://overpass-api.de/api/interpreter',
    'https://overpass.kumi.systems/api/interpreter',
    'https://overpass.openstreetmap.ru/api/interpreter',
]
UA = 'uwar-osm/0.2'

# (city, lat, lon, story_code)
CITIES = [
    ('Simferopol',  44.9521, 34.1024, 'crimea2014'),
    ('Sevastopol',  44.6054, 33.5220, 'crimea2014'),
    ('Yalta',       44.4952, 34.1663, 'crimea2014'),
    ('Kyiv',        50.4501, 30.5234, 'kyiv2022'),
    ('Bucha',       50.5447, 30.2147, 'kyiv2022'),
    ('Irpin',       50.5216, 30.2506, 'kyiv2022'),
    ('Hostomel',    50.5670, 30.2010, 'kyiv2022'),
    ('Borodyanka',  50.6420, 29.9344, 'kyiv2022'),
    ('Mariupol',    47.0958, 37.5430, 'south2022'),
    ('Kherson',     46.6425, 32.6155, 'south2022'),
    ('Melitopol',   46.8489, 35.3654, 'south2022'),
    ('Berdiansk',   46.7561, 36.7880, 'south2022'),
    ('Kharkiv',     49.9923, 36.2310, 'donbas2022'),
    ('Severodonetsk',48.9479,38.4936, 'donbas2022'),
    ('Lysychansk',  48.9173, 38.4286, 'donbas2022'),
    ('Bakhmut',     48.5894, 38.0021, 'donbas2022'),
    ('Izyum',       49.1913, 37.2784, 'donbas2022'),
    ('Avdiivka',    48.1339, 37.7467, 'donbas2022'),
    ('Lviv',        49.8420, 24.0316, 'infra2022'),
    ('Odesa',       46.4843, 30.7323, 'infra2022'),
    ('Pokrovsk',    48.2771, 37.1772, 'line2024'),
    ('Chasiv Yar',  48.5874, 37.8373, 'line2024'),
    ('Kupyansk',    49.7133, 37.6142, 'line2024'),
    ('Toretsk',     48.3970, 37.8501, 'line2024'),
    ('Mykolaiv',    46.9750, 31.9950, 'blacksea2022'),
    ('Vinnytsia',   49.2320, 28.4680, 'west2022'),
    ('Ivano-Frankivsk', 48.9226, 24.7111, 'west2022'),
    ('Przemysl',    49.7845, 22.7699, 'refugees2022'),
]
DELTA = 0.060   # ~6-7 km half-box (wider — was 0.045)

# OSM tag -> (category key, Japanese label)
def categorize(tags):
    a = tags.get('amenity'); le = tags.get('leisure')
    to = tags.get('tourism'); sh = tags.get('shop'); na = tags.get('natural')
    if a == 'cafe':                              return 'cafe', 'カフェ'
    if a in ('restaurant', 'fast_food'):         return 'food', '食事処'
    if a in ('bar', 'pub'):                      return 'bar', 'バー・パブ'
    if a == 'marketplace':                       return 'market', '市場'
    if a == 'theatre':                           return 'culture', '劇場'
    if a == 'cinema':                            return 'culture', '映画館'
    if a == 'library':                           return 'culture', '図書館'
    if a in ('school',):                         return 'school', '学校'
    if a in ('university', 'college'):           return 'school', '大学'
    if a == 'place_of_worship':                  return 'worship', '礼拝所'
    if a in ('hospital', 'clinic'):              return 'civic', '医療'
    if to == 'museum':                           return 'culture', '博物館'
    if to in ('attraction', 'viewpoint', 'artwork'): return 'sight', '名所'
    if to == 'hotel':                            return 'civic', 'ホテル'
    if le == 'park':                             return 'park', '公園'
    if le in ('stadium', 'sports_centre'):       return 'park', 'スポーツ'
    if na == 'beach':                            return 'beach', '浜辺'
    if sh in ('supermarket', 'mall', 'department_store'): return 'shop', '商業施設'
    if sh == 'bakery':                           return 'cafe', 'パン屋'
    return None, None


def overpass(lat, lon):
    s, w, n, e = lat - DELTA, lon - DELTA, lat + DELTA, lon + DELTA
    box = f'{s},{w},{n},{e}'
    q = ('[out:json][timeout:40];('
         f'nwr[amenity~"^(cafe|restaurant|fast_food|bar|pub|marketplace|theatre|'
         f'cinema|library|school|university|college|place_of_worship|hospital|clinic)$"][name]({box});'
         f'nwr[leisure~"^(park|stadium|sports_centre)$"][name]({box});'
         f'nwr[tourism~"^(hotel|museum|attraction|viewpoint|artwork)$"][name]({box});'
         f'nwr[shop~"^(supermarket|mall|department_store|bakery)$"][name]({box});'
         f'nwr[natural=beach][name]({box});'
         ');out tags center 1500;')   # raised from 320 — large cities have far more
    data = urllib.parse.urlencode({'data': q}).encode()
    last = None
    # try each mirror; retry the rotation so a transient 504 doesn't lose a city
    for attempt in range(2):
        for ep in OVERPASS_ENDPOINTS:
            try:
                req = urllib.request.Request(
                    ep, data=data,
                    headers={'User-Agent': UA, 'Accept': 'application/json'})
                return json.loads(urllib.request.urlopen(req, timeout=120).read())
            except Exception as ex:
                last = ex
                time.sleep(3)
    raise last


def main():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS poi")
    cur.execute("""CREATE TABLE poi (
        id INTEGER PRIMARY KEY,
        story_code TEXT, city TEXT,
        category TEXT, cat_ja TEXT,
        name TEXT, name_en TEXT,
        lat REAL, lon REAL,
        osm_id INTEGER)""")

    cur.execute("""INSERT INTO source(kind, title, publisher, url, confidence_tier)
                   VALUES('dataset','暮らしの場所（POI）','OpenStreetMap contributors',
                          'https://www.openstreetmap.org/','corroborated')""")
    src_id = cur.lastrowid

    total = 0
    per_city = collections.Counter()
    cat_tally = collections.Counter()
    for city, lat, lon, story in CITIES:
        try:
            data = overpass(lat, lon)
        except Exception as ex:
            print(f'[phase7][ERR] {city}: {ex}', file=sys.stderr)
            time.sleep(4)
            continue
        seen = set()
        kept = 0
        for el in data.get('elements', []):
            tags = el.get('tags', {})
            cat, cat_ja = categorize(tags)
            if not cat:
                continue
            name = tags.get('name')
            if not name:
                continue
            c = el.get('center') or {}
            elat = c.get('lat') or el.get('lat')
            elon = c.get('lon') or el.get('lon')
            if elat is None or elon is None:
                continue
            key = (name, round(elat, 4), round(elon, 4))
            if key in seen:
                continue
            seen.add(key)
            cur.execute("""INSERT INTO poi
                (story_code, city, category, cat_ja, name, name_en, lat, lon, osm_id)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (story, city, cat, cat_ja, name,
                 tags.get('name:en'), elat, elon, el.get('id')))
            kept += 1
            cat_tally[cat_ja] += 1
        con.commit()
        per_city[city] = kept
        total += kept
        print(f'  [OSM] {city:14s}: {kept} POIs')
        time.sleep(2)

    print(f'[phase7] POIs stored: {total}')
    print('[phase7] by category:')
    for c, n in cat_tally.most_common():
        print(f'  {c:10s} {n}')
    con.close()


if __name__ == '__main__':
    main()

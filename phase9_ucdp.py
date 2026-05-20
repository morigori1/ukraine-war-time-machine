"""Phase 9: UCDP GED — geocoded conflict events for Ukraine 1989–2024.

UCDP (Uppsala Conflict Data Program, Uppsala University) GED is the world's
standard event-level conflict dataset. Each row is one reported deadly
encounter, with date, lat/lon, the actors involved, fatality estimates
(best/high/low) and the news source UCDP cross-checked.

For Ukraine v25.1 contains ~31,500 events — adds a sub-incident scale of detail
that no other public source matches. Combined with the curated event_beats
(narrative) and the UNOSAT building-damage layer (structures), it answers a
third question: "every reported deadly encounter, where and when."

Free re-use with attribution. Source: https://ucdp.uu.se/

Run after phase1_schema.py. Re-runnable; downloads once into .cache/.
"""
import sqlite3, urllib.request, csv, os, zipfile, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
UCDP_URL = 'https://ucdp.uu.se/downloads/ged/ged251-csv.zip'
CACHE_DIR = os.path.join(HERE, '.cache')
CSV_PATH = os.path.join(CACHE_DIR, 'GEDEvent_v25_1.csv')

# UCDP fatality estimates may be very high for big battles; CSV has no upper
# bound. We don't filter — every Ukraine row is kept.

# UCDP type_of_violence:
#   1 = state-based armed conflict
#   2 = non-state conflict
#   3 = one-sided violence (against civilians)
TYPE_JA = {1: '戦闘（国家間）', 2: '戦闘（非国家）', 3: '一方的暴力'}


def ensure_csv():
    if os.path.exists(CSV_PATH):
        return
    os.makedirs(CACHE_DIR, exist_ok=True)
    zpath = CSV_PATH + '.zip'
    print(f'[phase9] downloading UCDP GED v25.1 (~30MB) ...', flush=True)
    urllib.request.urlretrieve(UCDP_URL, zpath)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(CACHE_DIR)
    os.remove(zpath)
    print(f'[phase9] extracted to {CSV_PATH}', flush=True)


def shorten_side(s):
    """UCDP side names are long ('Government of Russia (Soviet Union)' etc).
    Collapse to a stable short tag for compact tooltips."""
    if not s:
        return '?'
    sl = s.lower()
    if 'russia' in sl and 'governm' in sl:                   return 'RU'
    if 'ukraine' in sl and 'governm' in sl:                  return 'UA'
    if 'civilian' in sl:                                     return 'civilians'
    if 'dpr' in sl or 'donetsk people' in sl:                return 'DPR'
    if 'lpr' in sl or 'luhansk' in sl:                       return 'LPR'
    if 'wagner' in sl:                                       return 'Wagner'
    return s[:24]


def main():
    ensure_csv()
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS ucdp_event")
    cur.execute("""CREATE TABLE ucdp_event (
        id INTEGER PRIMARY KEY,
        ucdp_id INTEGER,
        date_start TEXT,
        year INTEGER,
        type_of_violence INTEGER,
        side_a TEXT, side_b TEXT,
        side_a_short TEXT, side_b_short TEXT,
        lat REAL, lon REAL,
        place_name TEXT,
        best_fatal INTEGER, high_fatal INTEGER, low_fatal INTEGER,
        source_office TEXT,
        source_id INTEGER
    )""")

    cur.execute("""INSERT INTO source(kind, title, publisher, url, confidence_tier)
                   VALUES('dataset',
                          'UCDP Georeferenced Event Dataset (Ukraine 1989–2024)',
                          'Uppsala Conflict Data Program / Uppsala University',
                          ?, 'verified')""", (UCDP_URL,))
    src_id = cur.lastrowid

    n, by_year, by_type, fatal_total = 0, collections.Counter(), collections.Counter(), 0
    with open(CSV_PATH, encoding='utf-8') as f:
        r = csv.DictReader(f)
        for row in r:
            if row.get('country') != 'Ukraine':
                continue
            try:
                lat = float(row['latitude']); lon = float(row['longitude'])
                year = int(row['year'])
                tov = int(row['type_of_violence'])
                best = int(row.get('best') or 0)
                high = int(row.get('high') or 0)
                low = int(row.get('low') or 0)
            except (ValueError, TypeError):
                continue
            side_a, side_b = row.get('side_a', ''), row.get('side_b', '')
            cur.execute("""INSERT INTO ucdp_event
                (ucdp_id, date_start, year, type_of_violence,
                 side_a, side_b, side_a_short, side_b_short,
                 lat, lon, place_name,
                 best_fatal, high_fatal, low_fatal,
                 source_office, source_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                int(row.get('id') or 0),
                (row.get('date_start') or '')[:10],
                year, tov,
                side_a, side_b,
                shorten_side(side_a), shorten_side(side_b),
                lat, lon, (row.get('where_coordinates') or '')[:80],
                best, high, low,
                (row.get('source_office') or '')[:60],
                src_id,
            ))
            n += 1
            by_year[year] += 1
            by_type[tov] += 1
            fatal_total += best

    con.commit()
    print(f'[phase9] UCDP events stored: {n} '
          f'(best-estimate fatalities sum: {fatal_total:,})')
    print('[phase9] by year:')
    for y in sorted(by_year):
        print(f'  {y}: {by_year[y]:6d}')
    print('[phase9] by violence type:')
    for t in sorted(by_type):
        print(f'  {t} ({TYPE_JA.get(t,"?")}): {by_type[t]:6d}')
    con.close()


if __name__ == '__main__':
    main()

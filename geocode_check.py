"""One-off helper: geocode the scene/place locations via OSM Nominatim so phase1
can carry verified coordinates instead of hand-typed approximations.

Prints each query's resolved lat/lon/name/type. Not part of the build pipeline —
run it, then copy good values into phase1_schema.py.
"""
import urllib.request, urllib.parse, json, time, sys

UA = 'uwar-geocode/0.1 (coordinate verification)'
ENDPOINT = 'https://nominatim.openstreetmap.org/search'

# key -> query string
QUERIES = {
    # --- Crimea ---
    'simferopol':       'Simferopol, Crimea',
    'simferopol_rada':  'Verkhovna Rada of Crimea, Simferopol',
    'simferopol_apt':   'Simferopol International Airport',
    'belbek':           'Belbek Airport',
    'perevalne':        'Perevalne, Simferopol Raion',
    'perekop':          'Perekop, Crimea',
    'novoozerne':       'Novoozerne, Crimea',
    'kerch_bridge':     'Crimean Bridge',
    'sevastopol':       'Sevastopol',
    'yalta':            'Yalta, Crimea',
    # --- Kyiv ---
    'kyiv_maidan':      'Maidan Nezalezhnosti, Kyiv',
    'hostomel_apt':     'Antonov Airport, Hostomel',
    'ivankiv':          'Ivankiv, Kyiv Oblast',
    'bucha':            'Bucha, Kyiv Oblast',
    'irpin':            'Irpin, Kyiv Oblast',
    'irpin_bridge':     'Romanivka, Irpin',
    'borodyanka':       'Borodianka, Kyiv Oblast',
    'hostomel':         'Hostomel, Kyiv Oblast',
    # --- South ---
    'kherson':          'Kherson',
    'melitopol':        'Melitopol',
    'zaporizhzhia_npp': 'Zaporizhzhia Nuclear Power Plant',
    'enerhodar':        'Enerhodar',
    'mariupol':         'Mariupol',
    'mariupol_theatre': 'Donetsk Academic Regional Drama Theatre, Mariupol',
    'azovstal':         'Azovstal Iron and Steel Works',
    'kakhovka_dam':     'Kakhovka Hydroelectric Power Plant',
}


def geocode(q):
    params = urllib.parse.urlencode({'q': q, 'format': 'json', 'limit': 1})
    req = urllib.request.Request(ENDPOINT + '?' + params, headers={'User-Agent': UA})
    data = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if not data:
        return None
    r = data[0]
    return (float(r['lat']), float(r['lon']), r.get('type', ''),
            r.get('display_name', '')[:70])


def main():
    print(f"{'key':18s} {'lat':>10s} {'lon':>10s}  type / name")
    for key, q in QUERIES.items():
        try:
            res = geocode(q)
        except Exception as e:
            print(f"{key:18s}  ERR {e}", file=sys.stderr)
            time.sleep(1.2)
            continue
        if res:
            lat, lon, typ, name = res
            print(f"{key:18s} {lat:10.5f} {lon:10.5f}  {typ} | {name}")
        else:
            print(f"{key:18s}  (no result)  q={q}")
        time.sleep(1.2)   # Nominatim: <= 1 req/sec


if __name__ == '__main__':
    main()

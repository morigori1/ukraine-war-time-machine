"""Phase 2: Esri Wayback historical satellite — per-scene imagery timeline.

Adapted from SS/phase4_wayback.py. For every scene whose media_kind needs imagery
(time_machine / before_after), walk the curated Wayback release list, fetch the
center tile at each release, hash it, and keep releases where the imagery actually
changed. That yields a "time machine" track per scene: empty land -> built-out, or
intact -> destroyed.

Network-dependent. Failures are non-fatal: a scene with no fetched frames simply
falls back (in the dashboard) to current Esri imagery with no time slider.

Run after phase1_schema.py. Re-runnable (clears imagery_release).
"""
import sqlite3, urllib.request, json, hashlib, time, sys, os, math, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
CONFIG_URL = 'https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json'
UA = 'uwar-timemachine/0.2'
MIN_GAP_DAYS = 30          # ~monthly granularity (was 75; more frames per scene)
TILE_TIMEOUT = 20


def deg2tile(lat, lon, z):
    n = 1 << z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def http(url, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def tile_z_for(focus_zoom):
    """Sample change-detection at a tile zoom matched to the scene's framing."""
    return max(14, min(17, int(round(focus_zoom))))


def main():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("DELETE FROM imagery_release")
    con.commit()

    # 1) fetch + curate releases
    try:
        print('[phase2] fetching Wayback config ...')
        cfg = json.loads(http(CONFIG_URL, timeout=40))
    except Exception as e:
        print(f'[phase2][ERR] cannot fetch Wayback config: {e}', file=sys.stderr)
        print('[phase2] no imagery ingested. dashboard will use current Esri imagery.')
        con.close()
        return

    rels_all = sorted(
        ((int(k), v['itemTitle'][-11:-1], v['itemURL']) for k, v in cfg.items()),
        key=lambda r: r[1])
    curated, last_dt = [], None
    for num, date, tmpl in rels_all:
        try:
            dt = datetime.date.fromisoformat(date)
        except ValueError:
            continue
        if last_dt is None or (dt - last_dt).days >= MIN_GAP_DAYS or num == rels_all[-1][0]:
            curated.append((num, date, tmpl))
            last_dt = dt
    print(f'[phase2] {len(rels_all)} releases -> {len(curated)} curated '
          f'(>= {MIN_GAP_DAYS}d gap), {curated[0][1]} .. {curated[-1][1]}')

    # 2) scenes that need an imagery timeline
    scenes = cur.execute("""SELECT sc.id, st.code, sc.ord, sc.title,
                                   sc.focus_lat, sc.focus_lon, sc.focus_zoom,
                                   sc.place_id, sc.media_kind
                            FROM scene sc JOIN story st ON st.id=sc.story_id
                            WHERE sc.media_kind IN ('time_machine','before_after')
                            ORDER BY st.ord, sc.ord""").fetchall()

    grand = 0
    ok_scenes = 0
    for sid, code, ordn, title, lat, lon, fz, pid, media in scenes:
        z = tile_z_for(fz)
        tx, ty = deg2tile(lat, lon, z)
        last_hash, distinct, fetched = None, 0, 0
        for num, date, tmpl in curated:
            url = (tmpl.replace('{level}', str(z))
                       .replace('{row}', str(ty))
                       .replace('{col}', str(tx)))
            try:
                body = http(url, timeout=TILE_TIMEOUT)
            except Exception as e:
                print(f'  [ERR] {code}#{ordn} {date}: {e}', file=sys.stderr)
                time.sleep(0.4)
                continue
            fetched += 1
            sha = hashlib.sha256(body).hexdigest()
            is_distinct = 1 if sha != last_hash else 0
            if is_distinct:
                distinct += 1
                last_hash = sha
            cur.execute("""INSERT INTO imagery_release
                (scene_id, place_id, release_num, release_date,
                 tile_z, tile_x, tile_y, tile_url, tile_sha256, is_distinct)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (sid, pid, num, date, z, tx, ty, tmpl, sha, is_distinct))
            time.sleep(0.1)
        con.commit()
        grand += distinct
        if distinct:
            ok_scenes += 1
        flag = '' if fetched else '  <- no tiles fetched'
        print(f'  [{media:13s}] {code}#{ordn:<2d} {title[:20]:20s} '
              f'z{z} {fetched:2d}/{len(curated)} fetched -> {distinct:2d} distinct frames{flag}')
        time.sleep(0.3)

    print(f'[phase2] done. {grand} distinct frames across {ok_scenes}/{len(scenes)} scenes.')
    con.close()


if __name__ == '__main__':
    main()

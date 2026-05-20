"""Dashboard generator — chapter-select + cinematic scene auto-player.

Reads uwar.db (phase1 schema/scenes, phase5 narration, phase2 imagery) and writes
a single self-contained dashboard.html:

  - start screen: 3 chapter cards (章選択メニュー)
  - scene auto-player: camera fly + satellite time machine + before/after crossfade
    + event pulse + narration subtitle cards, all driven off one scene clock
  - controls: play/pause, prev/next scene, scrub bar, speed
  - sources panel

Run after phase1 / phase5 (and phase2 if imagery is available).
"""
import sqlite3, json, os, datetime, math

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
OUT = os.path.join(HERE, 'index.html')


def leaflet_url(tmpl):
    return tmpl.replace('{level}', '{z}').replace('{row}', '{y}').replace('{col}', '{x}')


def esri_tile(lat, lon, z):
    """A single Esri World Imagery tile URL — used as a chapter cover image."""
    n = 1 << z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat)))
             / math.pi) / 2 * n)
    return ('https://server.arcgisonline.com/ArcGIS/rest/services/'
            'World_Imagery/MapServer/tile/{}/{}/{}'.format(z, y, x))


# representative (lat, lon, zoom) for each chapter's cover image
COVER_SPOTS = {
    'crimea2014': (44.620, 33.520, 11),   # セヴァストポリ軍港
    'kyiv2022':   (50.450, 30.523, 11),   # キーウとドニプロ川
    'south2022':  (47.096, 37.543, 12),   # マリウポリとアゾフ海
    'donbas2022': (49.992, 36.231, 11),   # ハルキウ
    'infra2022':  (47.868, 35.089, 13),   # ドニプロ水力発電所
    'line2024':   (48.589, 38.002, 11),   # バフムート方面
    'blacksea2022': (46.485, 30.732, 11), # オデーサ港
    'west2022':     (49.842, 24.032, 11), # リヴィウ
    'refugees2022': (49.800, 23.100, 10), # ポーランド国境地帯
}


con = sqlite3.connect(DB)
cur = con.cursor()

sources = {r[0]: {'kind': r[1], 'title': r[2], 'publisher': r[3], 'url': r[4],
                  'tier': r[5]}
           for r in cur.execute("SELECT id,kind,title,publisher,url,confidence_tier FROM source")}

has_mil = cur.execute("""SELECT name FROM sqlite_master
                         WHERE type='table' AND name='mil_feature'""").fetchone() is not None
has_incident = cur.execute("""SELECT name FROM sqlite_master
                              WHERE type='table' AND name='incident'""").fetchone() is not None
has_damage = cur.execute("""SELECT name FROM sqlite_master
                            WHERE type='table' AND name='damage_point'""").fetchone() is not None
has_poi = cur.execute("""SELECT name FROM sqlite_master
                         WHERE type='table' AND name='poi'""").fetchone() is not None
has_ucdp = cur.execute("""SELECT name FROM sqlite_master
                          WHERE type='table' AND name='ucdp_event'""").fetchone() is not None

stories = []
for st in cur.execute("""SELECT id, code, ord, title, subtitle,
                                period_start, period_end, intro_text
                         FROM story ORDER BY ord""").fetchall():
    sid, code, ordn, title, subtitle, pstart, pend, intro = st
    scenes = []
    for sc in cur.execute("""SELECT id, ord, scene_type, title, date_label,
                                    focus_lat, focus_lon, focus_zoom,
                                    duration_ms, media_kind, place_id
                             FROM scene WHERE story_id=? ORDER BY ord""", (sid,)).fetchall():
        scid, scord, stype, sctitle, datelbl, lat, lon, zoom, dur, media, pid = sc
        place = None
        if pid:
            pr = cur.execute("SELECT name_ja, name_en, oblast FROM place WHERE id=?",
                             (pid,)).fetchone()
            if pr:
                place = {'ja': pr[0], 'en': pr[1], 'oblast': pr[2]}
        narr = []
        for n in cur.execute("""SELECT title, body, source_id FROM narration
                                WHERE scene_id=? ORDER BY ord""", (scid,)).fetchall():
            src = sources.get(n[2])
            narr.append({'title': n[0], 'body': n[1],
                         'source': (src['publisher'] if src else None)})
        imagery = [{'date': r[0], 'url': leaflet_url(r[1])}
                   for r in cur.execute("""SELECT release_date, tile_url FROM imagery_release
                                           WHERE scene_id=? AND is_distinct=1
                                           ORDER BY release_date""", (scid,)).fetchall()]
        frontline = []
        for fr in cur.execute("""SELECT snapshot_date, control, geojson FROM frontline_snapshot
                                 WHERE scene_id=? ORDER BY snapshot_date""", (scid,)).fetchall():
            try:
                geo = json.loads(fr[2])
                ring = [[pt[1], pt[0]] for pt in geo['coordinates'][0]]
            except Exception:
                ring = []
            frontline.append({'date': fr[0], 'control': fr[1], 'ring': ring})
        mil = []
        if has_mil:
            for mf in cur.execute("""SELECT side, ftype, label, geojson FROM mil_feature
                                     WHERE scene_id=? ORDER BY ord""", (scid,)).fetchall():
                try:
                    geo = json.loads(mf[3])
                    line = [[pt[1], pt[0]] for pt in geo['coordinates']]
                except Exception:
                    line = []
                mil.append({'side': mf[0], 'ftype': mf[1], 'label': mf[2], 'line': line})
        incidents = []
        if has_incident:
            for ic in cur.execute("""SELECT title, kind, lat, lon, zoom, blurb, focus_note,
                                            before_tmpl, before_date, after_tmpl, after_date,
                                            changed, diff_score
                                     FROM incident WHERE scene_id=? ORDER BY ord""",
                                  (scid,)).fetchall():
                incidents.append({'title': ic[0], 'kind': ic[1], 'lat': ic[2], 'lon': ic[3],
                                  'zoom': ic[4], 'blurb': ic[5], 'focus_note': ic[6],
                                  'changed': ic[11], 'score': ic[12],
                                  'before': ({'tmpl': ic[7], 'date': ic[8]} if ic[7] else None),
                                  'after': ({'tmpl': ic[9], 'date': ic[10]} if ic[9] else None)})
        scenes.append({'id': scid, 'ord': scord, 'type': stype, 'title': sctitle,
                       'date_label': datelbl, 'lat': lat, 'lon': lon, 'zoom': zoom,
                       'duration': dur, 'media': media, 'place': place,
                       'narration': narr, 'imagery': imagery,
                       'frontline': frontline, 'mil': mil, 'incidents': incidents})
    events = []
    for e in cur.execute("""SELECT ce.happened_on, ce.kind, ce.lat, ce.lon, ce.summary,
                                   sc.ord, ce.source_id
                            FROM conflict_event ce JOIN scene sc ON sc.id=ce.scene_id
                            WHERE sc.story_id=? ORDER BY ce.happened_on, sc.ord""", (sid,)).fetchall():
        esrc = sources.get(e[6])
        events.append({'date': e[0], 'kind': e[1], 'lat': e[2], 'lon': e[3],
                       'summary': e[4], 'anchor': e[5],
                       'source': (esrc['publisher'] if esrc else None)})
    stories.append({'code': code, 'title': title, 'subtitle': subtitle,
                    'period': f'{pstart} 〜 {pend}',
                    'period_start': pstart, 'period_end': pend,
                    'intro': intro,
                    'cover': esri_tile(*COVER_SPOTS.get(code, (49.0, 31.5, 6))),
                    'scenes': scenes, 'events': events})

meta = {
    'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat()[:19] + 'Z',
    'stories': len(stories),
    'scenes': cur.execute("SELECT COUNT(*) FROM scene").fetchone()[0],
    'narration': cur.execute("SELECT COUNT(*) FROM narration").fetchone()[0],
    'imagery_frames': cur.execute("SELECT COUNT(*) FROM imagery_release WHERE is_distinct=1").fetchone()[0],
    'events': cur.execute("SELECT COUNT(*) FROM conflict_event").fetchone()[0],
    'incidents': (cur.execute("SELECT COUNT(*) FROM incident").fetchone()[0]
                  if has_incident else 0),
    'damage_points': (cur.execute("SELECT COUNT(*) FROM damage_point").fetchone()[0]
                      if has_damage else 0),
    'pois': (cur.execute("SELECT COUNT(*) FROM poi").fetchone()[0] if has_poi else 0),
    'ucdp_events': (cur.execute("SELECT COUNT(*) FROM ucdp_event").fetchone()[0]
                    if has_ucdp else 0),
}

# UNOSAT building-damage points: [lat, lon, damage_code, story_code]
damage_points = []
if has_damage:
    damage_points = [[r[0], r[1], r[2], r[3]] for r in
                     cur.execute("SELECT lat, lon, damage_code, story_code "
                                 "FROM damage_point").fetchall()]
# OSM places of daily life: [lat, lon, category, cat_ja, name, story_code]
pois = []
if has_poi:
    pois = [[r[0], r[1], r[2], r[3], r[4], r[5]] for r in
            cur.execute("SELECT lat, lon, category, cat_ja, name, story_code "
                        "FROM poi").fetchall()]
# UCDP geocoded conflict events: [lat, lon, date, type, best_fatal, sideA, sideB, place]
ucdp_events = []
if has_ucdp:
    ucdp_events = [[r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]] for r in
                   cur.execute("""SELECT lat, lon, date_start, type_of_violence,
                                         best_fatal,
                                         COALESCE(side_a_short,'?'),
                                         COALESCE(side_b_short,'?'),
                                         COALESCE(place_name,'')
                                  FROM ucdp_event""").fetchall()]
src_list = [{'title': s['title'], 'publisher': s['publisher'], 'url': s['url'],
             'tier': s['tier']}
            for s in sources.values() if s['kind'] != 'seed_note']
con.close()

HTML = r"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ウクライナ戦災タイムマシン</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
*{box-sizing:border-box}
html,body{margin:0;height:100%;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
  background:#06080c;color:#e8ecf2;overflow:hidden}
#map{position:fixed;inset:0;background:#06080c}
.leaflet-container{background:#06080c}

/* ---------- start screen ---------- */
#menu{position:fixed;inset:0;z-index:2000;background:radial-gradient(ellipse at 50% 30%,#11161f,#06080c);
  display:flex;flex-direction:column;align-items:center;padding:32px 20px 40px;
  overflow-y:auto;-webkit-overflow-scrolling:touch}
#menu>.menu-pad{margin:auto 0;display:flex;flex-direction:column;align-items:center;width:100%}
#menu h1{font-size:25px;font-weight:700;margin:0 0 4px;letter-spacing:.02em}
#menu .sub{color:#8b97a8;font-size:12.5px;margin-bottom:26px;text-align:center;line-height:1.7}
.cards{display:flex;gap:16px;flex-wrap:wrap;justify-content:center;max-width:980px}
.chapter{width:288px;max-width:100%;background:linear-gradient(160deg,#161d28,#0d1119);border:1px solid #28323f;
  border-radius:12px;padding:0;overflow:hidden;cursor:pointer;transition:.18s;text-align:left}
@media(max-width:680px){.chapter{width:100%;max-width:360px}}
.chapter:hover{border-color:#3f6f9e;transform:translateY(-3px);box-shadow:0 12px 34px rgba(0,0,0,.55)}
.chapter .cover{height:116px;background:#11161f center/cover no-repeat;position:relative}
.chapter .cover:after{content:'';position:absolute;inset:0;
  background:linear-gradient(180deg,rgba(13,17,25,.1),rgba(13,17,25,.96))}
.chapter .ch{position:absolute;left:13px;top:10px;z-index:2;
  font-size:10px;letter-spacing:.16em;color:#dce6f2;text-shadow:0 1px 5px #000}
.chapter .body{padding:10px 16px 16px}
.chapter .ttl{font-size:17px;font-weight:700;margin:0 0 2px}
.chapter .stl{font-size:13px;color:#9cc4e6;margin-bottom:9px}
.chapter .per{font-size:10.5px;color:#67748a;font-family:ui-monospace,monospace}
.chapter .intro{font-size:11.5px;color:#9aa6b6;line-height:1.7;margin-top:9px}
.chapter .meta{font-size:10.5px;color:#67748a;margin-top:10px;border-top:1px solid #232c38;padding-top:7px}
#menu .foot{color:#5a6678;font-size:10.5px;margin-top:26px;text-align:center;line-height:1.7;max-width:680px}
#menu .foot a{color:#7d93ad}

/* ---------- player chrome ---------- */
.hidden{display:none !important}
#hud-top{position:fixed;top:0;left:0;right:0;z-index:1200;display:flex;align-items:flex-start;
  justify-content:space-between;padding:14px 16px;pointer-events:none;
  background:linear-gradient(#06080ccc,#06080c00)}
#hud-top>div{pointer-events:auto}
.chip{background:#0d1119d9;border:1px solid #2a3340;border-radius:7px;padding:6px 11px;font-size:11.5px}
.chip b{color:#cfe0f2}
#scene-counter{color:#7f8 da0}
#date-badge{font-family:ui-monospace,monospace;font-size:16px;color:#7fc8ff;font-weight:700}
#date-badge small{font-size:10px;color:#7f8da0;font-family:system-ui}
#btn-menu{cursor:pointer}

/* narration */
#narr{position:fixed;left:50%;bottom:104px;transform:translateX(-50%);z-index:1200;
  width:min(620px,90vw);background:#0a0e15ee;border:1px solid #283242;border-radius:11px;
  padding:15px 19px;box-shadow:0 10px 40px rgba(0,0,0,.6)}
#narr .ntitle{font-size:12.5px;color:#7fc8ff;font-weight:700;letter-spacing:.03em;margin-bottom:5px}
#narr .nbody{font-size:14px;line-height:1.85;color:#e6ebf2}
#narr .nsrc{font-size:10px;color:#5f6c80;margin-top:8px}
#narr .ndots{display:flex;gap:5px;margin-top:9px}
#narr .ndots i{width:5px;height:5px;border-radius:50%;background:#2f3a4a}
#narr .ndots i.on{background:#7fc8ff}
#narr.fade{opacity:0;transition:opacity .25s}
#narr.show{opacity:1;transition:opacity .35s}

/* controls */
#ctl{position:fixed;left:0;right:0;bottom:0;z-index:1200;padding:10px 16px 13px;
  background:linear-gradient(#06080c00,#06080ce8 40%)}
#bar{position:relative;height:6px;background:#1a212c;border-radius:3px;cursor:pointer;margin-bottom:9px}
#bar-fill{position:absolute;left:0;top:0;bottom:0;background:linear-gradient(90deg,#3a6f9e,#7fc8ff);
  border-radius:3px;width:0}
#bar .tick{position:absolute;top:-2px;width:2px;height:10px;background:#06080c}
#bar-head{position:absolute;top:50%;width:12px;height:12px;border-radius:50%;background:#fff;
  transform:translate(-50%,-50%);box-shadow:0 0 6px #000}
#ctl-row{display:flex;align-items:center;gap:9px}
#ctl button{background:#141b25;color:#dbe6f2;border:1px solid #2c3744;border-radius:7px;
  height:34px;min-width:38px;font-size:14px;cursor:pointer;padding:0 9px}
#ctl button:hover{background:#1d2735;border-color:#3f6f9e}
#play{min-width:46px;font-size:16px}
#ctl .sp{flex:1}
#ctl .lbl{font-size:11.5px;color:#8b97a8}
#speed{background:#141b25;color:#dbe6f2;border:1px solid #2c3744;border-radius:7px;height:34px;
  font-size:11.5px;cursor:pointer}

/* sources panel */
#src-panel{position:fixed;top:0;right:0;bottom:0;width:min(380px,88vw);z-index:1500;
  background:#0a0e15f5;border-left:1px solid #283242;padding:18px;overflow-y:auto;
  transform:translateX(100%);transition:transform .25s}
#src-panel.open{transform:translateX(0)}
#src-panel h3{font-size:13px;margin:0 0 4px;color:#cfe0f2}
#src-panel .x{position:absolute;top:12px;right:14px;cursor:pointer;color:#8b97a8;font-size:18px}
#src-panel .s{font-size:11.5px;border-left:2px solid #2f4a63;padding:5px 9px;margin:9px 0;line-height:1.6}
#src-panel .s b{color:#cfe0f2}
#src-panel .s .tier{font-size:9.5px;color:#7f8da0;font-family:ui-monospace,monospace}
#src-panel .cav{font-size:11px;color:#8b97a8;line-height:1.8;margin-top:14px;
  border-top:1px solid #232c38;padding-top:12px}
#src-panel a{color:#7d93ad;word-break:break-all}

/* end overlay */
#endcard{position:fixed;inset:0;z-index:1700;background:#06080cf2;display:flex;
  flex-direction:column;align-items:center;justify-content:center;gap:14px;overflow:hidden}
#endcard .ehero{position:absolute;inset:0;background:#06080c center/cover no-repeat;
  opacity:.16;filter:grayscale(.4)}
#endcard .et,#endcard .es,#endcard .eb{position:relative;z-index:2}
#endcard .et{font-size:20px;font-weight:700}
#endcard .es{font-size:12.5px;color:#8b97a8}
#endcard .eb{display:flex;gap:12px;margin-top:6px}
#endcard button{background:#141b25;color:#dbe6f2;border:1px solid #2c3744;border-radius:8px;
  padding:11px 18px;font-size:13px;cursor:pointer}
#endcard button:hover{border-color:#3f6f9e}
.pulse-ico{border-radius:50%}
.attribution-mini{position:fixed;bottom:84px;right:10px;z-index:1100;font-size:9px;color:#4a5568}

/* full-Ukraine inset minimap — "you are here" */
#mini{position:fixed;left:14px;top:56px;z-index:1150;width:190px;height:142px;
  border:1px solid #2c3744;border-radius:9px;overflow:hidden;
  box-shadow:0 6px 22px rgba(0,0,0,.6)}
#mini-map{position:absolute;inset:0;background:#06080c}
#mini .cap{position:absolute;left:0;right:0;bottom:0;z-index:5;
  background:#0a0e15dd;font-size:9.5px;color:#8b97a8;padding:2px 0;
  text-align:center;letter-spacing:.05em;pointer-events:none}
@media(max-width:560px){#mini{width:128px;height:100px}}

/* cinematic vignette */
#vignette{position:fixed;inset:0;z-index:1100;pointer-events:none;
  box-shadow:inset 0 0 230px 74px rgba(0,0,0,.62)}

/* current-scene incident list (left column, under minimap) */
#inc-list{position:fixed;left:14px;top:208px;z-index:1150;width:190px;
  background:#0a0e15ee;border:1px solid #2c3744;border-radius:9px;padding:8px 9px;
  max-height:34vh;overflow-y:auto;box-shadow:0 6px 20px rgba(0,0,0,.55)}
#inc-list .il-h{font-size:9.5px;color:#8b97a8;letter-spacing:.06em;margin-bottom:5px}
#inc-list .il-row{font-size:11px;color:#ffd9a8;padding:4px 6px;border-radius:5px;
  cursor:pointer;line-height:1.5}
#inc-list .il-row:hover{background:#1d2735}
@media(max-width:560px){#inc-list{display:none}}

/* offensive arrows + frontline legend */
.arrowhead{width:0;height:0;border-top:6px solid transparent;border-bottom:6px solid transparent;
  border-left:14px solid #e0533a;filter:drop-shadow(0 0 2px rgba(0,0,0,.8))}
#fl-legend{position:fixed;right:14px;top:92px;z-index:1150;
  background:#0a0e15ee;border:1px solid #2c3744;border-radius:9px;padding:9px 12px;
  font-size:11px;color:#c4cdda;line-height:2;box-shadow:0 6px 20px rgba(0,0,0,.6)}
#fl-legend .lt{font-size:9.5px;color:#8b97a8;letter-spacing:.07em;margin-bottom:3px}
#fl-legend .row b{display:inline-block;width:18px;text-align:center}

/* layer toggles + UNOSAT damage tally */
.chip.toggle{cursor:pointer;user-select:none}
.chip.toggle.off{opacity:.4}
#inc-panel .ip-damage{background:#1e1513;border-left:3px solid #d6332e;border-radius:0 6px 6px 0;
  padding:8px 11px;font-size:11.5px;color:#f0c6bc;line-height:1.9;margin-bottom:11px}
#inc-panel .ip-damage .dl{font-size:9.5px;color:#c08a80;letter-spacing:.08em;
  display:block;margin-bottom:2px}
#inc-panel .ip-damage b{font-family:ui-monospace,monospace}

/* incident diamond markers + detail panel with before/after swipe-compare */
.inc-mk{width:13px;height:13px;background:#ffc24a;border:1.7px solid #06080c;
  transform:rotate(45deg);box-shadow:0 0 6px rgba(0,0,0,.85)}
.inc-mk:hover{background:#ffd87a}
#inc-panel{position:fixed;top:0;right:0;bottom:0;width:min(424px,94vw);z-index:1600;
  background:#0a0e15f8;border-left:1px solid #283242;overflow-y:auto;
  transform:translateX(100%);transition:transform .26s;box-shadow:-8px 0 30px rgba(0,0,0,.6)}
#inc-panel.open{transform:translateX(0)}
#inc-panel .ip-hd{display:flex;align-items:flex-start;gap:8px;padding:15px 16px 11px}
#inc-panel .ip-t{font-size:14.5px;font-weight:700;color:#ffd9a8;line-height:1.5}
#inc-panel .ip-x{cursor:pointer;color:#8b97a8;font-size:19px;line-height:1}
#inc-panel .ip-tag{display:inline-block;font-size:9.5px;padding:1px 7px;border-radius:3px;
  background:#2a2218;color:#ffc24a;margin-bottom:5px;letter-spacing:.06em}
#cmp{position:relative;width:100%;height:266px;background:#06080c;
  border-top:1px solid #283242;border-bottom:1px solid #283242;
  overflow:hidden;user-select:none;touch-action:none}
#cmp-map{position:absolute;inset:0}
#cmp-divider{position:absolute;top:0;bottom:0;left:50%;width:2px;background:#fff;
  z-index:600;cursor:ew-resize;box-shadow:0 0 6px rgba(0,0,0,.95)}
#cmp-divider .knob{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);
  width:32px;height:32px;border-radius:50%;background:#fff;border:2px solid #06080c;
  display:flex;align-items:center;justify-content:center;font-size:13px;color:#06080c;
  box-shadow:0 2px 9px rgba(0,0,0,.8);cursor:ew-resize}
#cmp .cl{position:absolute;top:8px;z-index:610;font-size:10px;font-family:ui-monospace,monospace;
  background:#06080cd8;color:#cfe0f2;padding:3px 8px;border-radius:4px;pointer-events:none}
#cmp .cl.b{left:8px}
#cmp .cl.a{right:8px}
#cmp .cl b{color:#7fc8ff}
#inc-panel .ip-body{padding:13px 16px 22px}
#inc-panel .ip-hint{font-size:10.5px;color:#7f8da0;margin-bottom:11px}
#inc-panel .ip-warn{background:#2a1c14;border-left:3px solid #e0843a;border-radius:0 6px 6px 0;
  padding:8px 11px;font-size:11px;color:#f1c79a;line-height:1.75;margin-bottom:11px}
#inc-panel .ip-note{background:#161d28;border-left:3px solid #ffc24a;border-radius:0 6px 6px 0;
  padding:8px 11px;font-size:12.5px;color:#ffe6c4;line-height:1.75;margin-bottom:11px}
#inc-panel .ip-note .nl{font-size:9.5px;color:#b89a6a;letter-spacing:.09em;
  display:block;margin-bottom:2px}
#inc-panel .ip-blurb{font-size:12.5px;line-height:1.9;color:#dfe5ee}
#inc-panel .ip-src{font-size:10px;color:#5f6c80;margin-top:13px;
  border-top:1px solid #232c38;padding-top:9px}

/* event dots — hover tooltip + tap popup */
.leaflet-tooltip.evt-tip{background:#0a0e15f5;border:1px solid #3a4656;
  color:#e6ebf2;font-size:11.5px;border-radius:7px;padding:7px 10px;max-width:240px;
  white-space:normal;line-height:1.65;box-shadow:0 5px 20px rgba(0,0,0,.65)}
.leaflet-tooltip.evt-tip:before{display:none}
.leaflet-tooltip.evt-tip .et-d{font-family:ui-monospace,monospace;color:#7fc8ff}
.leaflet-tooltip.evt-tip .et-k{font-weight:700}
.leaflet-popup-content-wrapper{background:#0a0e15f7;color:#e6ebf2;border:1px solid #3a4656;
  border-radius:9px;box-shadow:0 8px 30px rgba(0,0,0,.7)}
.leaflet-popup-tip{background:#0a0e15f7;border:1px solid #3a4656}
.leaflet-popup-content{font-size:12.5px;line-height:1.75;margin:12px 14px}
.leaflet-popup-content .ev-d{font-family:ui-monospace,monospace;color:#7fc8ff;font-size:11.5px}
.leaflet-popup-content .ev-k{font-size:10px;padding:1px 7px;border-radius:3px;margin-left:6px}
.leaflet-popup-content .ev-s{margin-top:7px;font-size:10px;color:#6a7689}
.leaflet-popup-close-button{color:#8b97a8 !important}
</style></head>
<body>
<div id="map"></div>
<div id="vignette" class="hidden"></div>

<!-- ============ start screen ============ -->
<div id="menu">
 <div class="menu-pad">
  <h1>ウクライナ戦災タイムマシン</h1>
  <div class="sub">クリミア併合から現在まで——公開情報のみで戦火の傷跡を時系列にたどる。<br>
    巡りたい章を選んでください。</div>
  <div class="cards" id="cards"></div>
  <div class="foot">
    衛星画像は Esri Wayback / Maxar Open Data のアーカイブ。座標は公開情報に基づく近似で、
    測量精度ではありません。ナレーションは公開報道・国際機関資料に基づく編集テキストです。
    死傷者は集計値として扱い、占領地は国際的に認知された境界を基準に中立的に記述します。<br>
    再生中、色つきの丸は「事件」、黄色いひし形◆は「現場」（クリックで before/after 比較）。<br>
    赤系の細かな点は UNOSAT による建物被害評価、紫赤の小ドットは UCDP の戦闘イベント（章期間内）、<br>
    その他の色の点は OSM の「暮らしの場所」（カフェ・市場・公園・劇場など）。<br>
    右上の「▦ 被害」「✕ 戦闘」「☕ 暮らし」で表示を切り替えられます。
  </div>
 </div>
</div>

<!-- ============ player chrome ============ -->
<div id="hud-top" class="hidden">
  <div>
    <span class="chip" id="chapter-chip"><b id="chapter-name">—</b></span>
    <span class="chip" id="scene-counter">—</span>
  </div>
  <div>
    <span class="chip toggle" id="tg-damage" title="UNOSAT 建物被害">▦ 被害</span>
    <span class="chip toggle" id="tg-combat" title="UCDP 戦闘イベント（章期間のみ）">✕ 戦闘</span>
    <span class="chip toggle" id="tg-life" title="暮らしの場所（OSM）">☕ 暮らし</span>
    <span class="chip hidden" id="damage-stat">—</span>
    <span class="chip" id="date-badge">—</span>
    <span class="chip" id="btn-src">出典 ⓘ</span>
    <span class="chip" id="btn-menu">☰ 章選択</span>
  </div>
</div>

<div id="mini" class="hidden">
  <div id="mini-map"></div>
  <div class="cap">ウクライナ全土 ・ 現在地</div>
</div>

<div id="inc-list" class="hidden"></div>

<div id="fl-legend" class="hidden">
  <div class="lt">戦線レイヤー（概略）</div>
  <div class="row"><b style="color:#e0533a;font-size:15px">➜</b> ロシア軍 進軍</div>
  <div class="row"><b style="color:#e0533a;font-size:14px">⇢</b> ロシア軍 撤退</div>
  <div class="row"><b style="color:#5a9ee0;font-size:15px">━</b> ウクライナ軍 防衛線</div>
  <div class="row"><b style="color:#5a9ee0;font-size:15px">➜</b> ウクライナ軍 反攻</div>
  <div class="row"><b style="color:#e0533a">■</b> 支配地域（概略）</div>
</div>

<div id="narr" class="hidden">
  <div class="ntitle" id="narr-title">—</div>
  <div class="nbody" id="narr-body">—</div>
  <div class="nsrc" id="narr-src"></div>
  <div class="ndots" id="narr-dots"></div>
</div>

<div id="ctl" class="hidden">
  <div id="bar"><div id="bar-fill"></div><div id="bar-head"></div></div>
  <div id="ctl-row">
    <button id="prev" title="前のシーン">⏮</button>
    <button id="play" title="再生 / 一時停止">▶</button>
    <button id="next" title="次のシーン">⏭</button>
    <span class="lbl" id="scene-title">—</span>
    <span class="sp"></span>
    <span class="lbl">速度</span>
    <select id="speed">
      <option value="0.75">0.75×</option>
      <option value="1" selected>1×</option>
      <option value="1.5">1.5×</option>
      <option value="2">2×</option>
      <option value="3">3×</option>
      <option value="5">5×</option>
    </select>
  </div>
</div>

<div id="src-panel">
  <span class="x" id="src-close">✕</span>
  <h3>出典</h3>
  <div id="src-list"></div>
  <div class="cav">
    <b style="color:#9aa6b6">精度について</b><br>
    ・衛星フレームはタイル画像のハッシュ差分で抽出。雲・季節差・撮影条件の違いを含み得ます。<br>
    ・座標は施設・集落の代表点で、被害範囲の確定ではありません。<br>
    ・衛星フレームが取得できないシーンは、現在のEsri衛星画像で代替表示します。<br>
    ・戦線（支配地域）ポリゴンは公開地図に基づく<b>概略図</b>で、精密な前線ではありません。<br>
    ・ナレーションは公開情報の範囲の編集テキストで、現地確認ではありません。<br>
    ・建物被害は UNOSAT/UNITAR の2022年評価（衛星判読）。暮らしの場所は OpenStreetMap。
  </div>
</div>

<div id="inc-panel">
  <div class="ip-hd">
    <div style="flex:1">
      <span class="ip-tag" id="ip-tag">現場</span>
      <div class="ip-t" id="ip-title">—</div>
    </div>
    <span class="ip-x" id="ip-close">✕</span>
  </div>
  <div id="cmp">
    <div id="cmp-map"></div>
    <div class="cl b">before <b id="cmp-bd">—</b></div>
    <div class="cl a">after <b id="cmp-ad">—</b></div>
    <div id="cmp-divider"><div class="knob">⇄</div></div>
  </div>
  <div class="ip-body">
    <div class="ip-hint">白いハンドルを左右にドラッグして before / after を比較。地図はスクロール／ピンチでズームできます。</div>
    <div class="ip-warn hidden" id="ip-warn">この区域は衛星基盤に侵攻後の更新画像が見当たらず、before / after の違いが確認できません（両方とも同時期の画像の可能性があります）。</div>
    <div class="ip-damage hidden" id="ip-damage"></div>
    <div class="ip-note"><span class="nl">注目点</span><span id="ip-note">—</span></div>
    <div class="ip-blurb" id="ip-blurb">—</div>
    <div class="ip-src" id="ip-src"></div>
  </div>
</div>

<div id="endcard" class="hidden">
  <div class="ehero" id="end-hero"></div>
  <div class="et" id="end-title">—</div>
  <div class="es">章の終わりです。</div>
  <div class="eb">
    <button id="end-replay">⟳ もう一度</button>
    <button id="end-menu">☰ 章選択へ</button>
  </div>
</div>

<div class="attribution-mini">Tiles © Esri / OpenStreetMap / CARTO</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const STORIES=__STORIES__, META=__META__, SOURCES=__SOURCES__;
const DAMAGE=__DAMAGE__, POIS=__POIS__, UCDP=__UCDP__;

/* ---------- map + layers ---------- */
const map=L.map('map',{zoomControl:false,attributionControl:false,
  fadeAnimation:true}).setView([48.4,32],6);
const cartoDark=L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
  {maxZoom:19,subdomains:'abcd'}).addTo(map);
const esriSat=L.tileLayer(
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  {maxZoom:19});
const wbA=L.tileLayer('',{maxZoom:19,maxNativeZoom:18});
const wbB=L.tileLayer('',{maxZoom:19,maxNativeZoom:18,opacity:0});
const fx=L.layerGroup().addTo(map);
const evLayer=L.layerGroup().addTo(map);
const damageLayer=L.layerGroup().addTo(map);
const lifeLayer=L.layerGroup().addTo(map);
const combatLayer=L.layerGroup().addTo(map);
const DMG_COL={1:'#d6332e',2:'#e8732a',3:'#e8b13a',4:'#9ac06a',
  5:'#8aa0b8',6:'#8aa0b8',7:'#8aa0b8'};
const DMG_JA={1:'破壊',2:'甚大な損傷',3:'中程度の損傷',4:'損傷の可能性',
  5:'その他',6:'その他',7:'クレーター等'};
const POI_COL={cafe:'#e0a35a',food:'#e8704a',bar:'#b98ad6',market:'#e8b13a',
  culture:'#5aa6e0',school:'#7cc97c',worship:'#b0a6d0',civic:'#8fa0b4',
  park:'#5cc08a',beach:'#4fc8d6',sight:'#e8c24a',shop:'#c9b86a'};
let showDamage=true,showLife=true,showCombat=true;
const COMBAT_COL={1:'#e0533a',2:'#e88a3a',3:'#c47aff'};
const COMBAT_JA={1:'戦闘（国家間）',2:'戦闘（非国家）',3:'一方的暴力'};

const KIND={
  seizure:['占拠','#ff9d4a'], blockade:['封鎖','#ffc14a'], referendum:['住民投票','#c79cff'],
  treaty:['条約','#9cb0ff'], airstrike:['空爆','#ff5a5a'], battle:['戦闘','#ff7a4a'],
  siege:['包囲','#ff6a8a'], liberation:['解放','#5ad08a'], infrastructure:['インフラ','#56c8d0']};
function kindInfo(k){return KIND[k]||['事件','#9aa6b8'];}
const FL_COL={occupied:'#e0533a',advance:'#e0533a',blockade:'#ffb24a',liberated:'#45c07a'};
const FL_JA={occupied:'支配地域',advance:'進軍',blockade:'封鎖',liberated:'解放地域'};

/* ---------- full-Ukraine inset minimap ---------- */
const mini=L.map('mini-map',{zoomControl:false,attributionControl:false,
  dragging:false,scrollWheelZoom:false,doubleClickZoom:false,boxZoom:false,
  keyboard:false,touchZoom:false,tap:false}).setView([48.7,32.0],4);
L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
  {maxZoom:10,subdomains:'abcd'}).addTo(mini);
const miniDots=L.layerGroup().addTo(mini);
let miniHere=null,miniRoute=null;
function miniSetup(story){
  miniDots.clearLayers();
  if(miniRoute){mini.removeLayer(miniRoute);miniRoute=null;}
  const pts=story.scenes.map(s=>[s.lat,s.lon]);
  miniRoute=L.polyline(pts,{color:'#3a4656',weight:1,dashArray:'3 3'}).addTo(mini);
  story.scenes.forEach(s=>{
    L.circleMarker([s.lat,s.lon],{radius:2.6,weight:0,
      fillColor:'#6b7888',fillOpacity:.85}).addTo(miniDots);
  });
}
function miniGoto(sc){
  if(miniHere){mini.removeLayer(miniHere);miniHere=null;}
  miniHere=L.circleMarker([sc.lat,sc.lon],{radius:6,weight:2,color:'#ffffff',
    fillColor:'#7fc8ff',fillOpacity:.95}).addTo(mini);
}

/* ---------- offensive arrows + defense lines ---------- */
const SIDE_COL={ru:'#e0533a',ua:'#5a9ee0'};
function drawArrow(line,color,dashed){
  if(line.length<2)return;
  L.polyline(line,{color:color,weight:3.8,opacity:.93,
    dashArray:dashed?'9 7':null,lineCap:'round',lineJoin:'round'}).addTo(fx);
  const a=line[line.length-2],b=line[line.length-1];
  const dy=-(b[0]-a[0]), dx=(b[1]-a[1])*Math.cos(b[0]*Math.PI/180);
  const deg=Math.atan2(dy,dx)*180/Math.PI;
  const ico=L.divIcon({className:'',iconSize:[20,16],iconAnchor:[8,8],
    html:`<div class="arrowhead" style="border-left-color:${color};`
        +`transform:rotate(${deg}deg)"></div>`});
  L.marker(b,{icon:ico,interactive:false,keyboard:false}).addTo(fx);
}
function drawMil(sc){
  (sc.mil||[]).forEach(mf=>{
    const col=SIDE_COL[mf.side]||'#cbd5e1';
    if(mf.ftype==='defense'){
      L.polyline(mf.line,{color:col,weight:5.5,opacity:.92,lineCap:'round'})
        .addTo(fx).bindTooltip(mf.label,{className:'evt-tip',sticky:true});
    }else{
      drawArrow(mf.line,col,mf.ftype==='withdraw');
      L.polyline(mf.line,{color:col,weight:14,opacity:0})   // wide hover target
        .addTo(fx).bindTooltip(mf.label,{className:'evt-tip',sticky:true});
    }
  });
}
function setLegend(on){
  document.getElementById('fl-legend').classList.toggle('hidden',!on);
}

/* ---------- per-scene incidents — diamond markers + swipe-compare panel ---------- */
const KIND_INC={building:'建物',facility:'施設',street:'街区',infrastructure:'インフラ'};
let cmpMap=null,cmpBefore=null,cmpAfter=null,cmpSplit=50,incWasPlaying=false,cmpRing=null;

function buildIncList(sc){
  const box=document.getElementById('inc-list');
  const list=(sc&&sc.incidents)||[];
  if(!list.length){box.classList.add('hidden');box.innerHTML='';return;}
  box.classList.remove('hidden');
  box.innerHTML='<div class="il-h">◆ この場面の現場 '+list.length+'件</div>'
    +list.map((ic,i)=>`<div class="il-row" data-i="${i}">◆ ${ic.title}`
      +(ic.changed===0?' <span style="color:#7f6a4a">(更新画像なし)</span>':'')
      +`</div>`).join('');
  box.querySelectorAll('.il-row').forEach(r=>{
    r.onclick=()=>openIncident(list[+r.dataset.i]);
  });
}

/* ---------- UNOSAT damage layer + OSM "places of daily life" layer ----------
   Staggered reveal: POIs (the place as it was) appear immediately, then damage
   fades in after a beat — the city reads as a city first, then bears its scars. */
let _localToken=0;
function _setDamageChip(cnt){
  const el=document.getElementById('damage-stat');
  if(!cnt||cnt[1]+cnt[2]+cnt[3]+cnt[4]===0){el.classList.add('hidden');return;}
  el.classList.remove('hidden');
  el.innerHTML=`<span style="color:#d6332e">破壊${cnt[1]}</span>`
    +` <span style="color:#e8732a">甚大${cnt[2]}</span>`
    +` <span style="color:#e8b13a">中${cnt[3]}</span>`
    +` <span style="color:#9ac06a">可能性${cnt[4]}</span>`;
}
function _drawDamage(sc){
  // Wide-view scenes (low zoom) show every damage point of the current story,
  // not just those near the focus, so the spread of damage across the chapter
  // is visible. Close-zoom dives stay scoped by proximity.
  const wide=(sc.zoom<=9);
  const d=0.085,la=sc.lat,lo=sc.lon,cnt={1:0,2:0,3:0,4:0};
  const sCode=(story()||{}).code;
  for(let i=0;i<DAMAGE.length;i++){
    const p=DAMAGE[i];
    const near=Math.abs(p[0]-la)<d&&Math.abs(p[1]-lo)<d;
    const inStory=wide&&p[3]===sCode;
    if(!(near||inStory))continue;
    L.circleMarker([p[0],p[1]],{radius:2.6,weight:0,
      fillColor:DMG_COL[p[2]]||'#888',fillOpacity:.72}).addTo(damageLayer);
    if(p[2]>=1&&p[2]<=4)cnt[p[2]]++;
  }
  _setDamageChip(cnt);
}
function _drawPois(sc){
  const d=0.085,la=sc.lat,lo=sc.lon;
  for(let i=0;i<POIS.length;i++){
    const q=POIS[i];
    if(Math.abs(q[0]-la)<d&&Math.abs(q[1]-lo)<d)
      L.circleMarker([q[0],q[1]],{radius:3.4,weight:1,color:'#06080c',
        fillColor:POI_COL[q[2]]||'#9ab',fillOpacity:.92})
        .addTo(lifeLayer)
        .bindTooltip(`${q[4]}<br><span style="color:#8b97a8">${q[3]}</span>`,
          {className:'evt-tip',direction:'top',sticky:true});
  }
}
function _drawCombat(sc){
  combatLayer.clearLayers();
  if(!showCombat)return;
  const st=story();if(!st)return;
  const wide=(sc.zoom<=9),d=0.085,la=sc.lat,lo=sc.lon;
  const pS=st.period_start,pE=st.period_end;
  let cand=[];
  for(let i=0;i<UCDP.length;i++){
    const e=UCDP[i];
    if(e[2]<pS||e[2]>pE)continue;
    const near=Math.abs(e[0]-la)<d&&Math.abs(e[1]-lo)<d;
    if(!wide&&!near)continue;
    cand.push(e);
  }
  // sample if too many — keep visual density manageable
  if(cand.length>2500){
    const step=Math.ceil(cand.length/2500);
    cand=cand.filter((_,i)=>i%step===0);
  }
  cand.forEach(e=>{
    const col=COMBAT_COL[e[3]]||'#e0533a';
    const r=Math.min(7,1.4+Math.sqrt(Math.max(0,e[4]))*0.45);
    L.circleMarker([e[0],e[1]],{radius:r,weight:0,
      fillColor:col,fillOpacity:.55}).addTo(combatLayer)
      .bindTooltip(`<span class="et-d">${e[2]}</span> ・ `
        +`<b style="color:${col}">${COMBAT_JA[e[3]]||'戦闘'}</b><br>`
        +`${e[5]} ⇄ ${e[6]}<br>`
        +`犠牲（推計）${e[4]} 人 ${e[7]?'・ '+e[7]:''}`,
        {className:'evt-tip',direction:'top',sticky:true});
  });
}
function renderLocalLayers(sc,instant){
  damageLayer.clearLayers();lifeLayer.clearLayers();
  _setDamageChip(null);
  const my=++_localToken;
  if(!sc)return;
  if(showLife)_drawPois(sc);
  _drawCombat(sc);
  if(showDamage){
    if(instant){_drawDamage(sc);}
    else{setTimeout(()=>{if(my===_localToken)_drawDamage(sc);},1500);}
  }
}
function syncToggles(){
  document.getElementById('tg-damage').classList.toggle('off',!showDamage);
  document.getElementById('tg-life').classList.toggle('off',!showLife);
  document.getElementById('tg-combat').classList.toggle('off',!showCombat);
}

function ensureCmpMap(){
  if(cmpMap)return;
  cmpMap=L.map('cmp-map',{zoomControl:false,attributionControl:false}).setView([48,32],15);
  cmpBefore=L.tileLayer('',{maxZoom:19,maxNativeZoom:18}).addTo(cmpMap);
  cmpAfter =L.tileLayer('',{maxZoom:19,maxNativeZoom:18}).addTo(cmpMap);
  cmpAfter.setZIndex(400);
  cmpMap.on('move zoom moveend zoomend load',applyCmpClip);
}
function applyCmpClip(){
  if(cmpAfter&&cmpAfter._container)
    cmpAfter._container.style.clipPath='inset(0 0 0 '+cmpSplit+'%)';
}
function openIncident(ic){
  incWasPlaying=P.playing;pause();
  document.getElementById('src-panel').classList.remove('open');
  ensureCmpMap();
  document.getElementById('ip-title').textContent=ic.title;
  document.getElementById('ip-tag').textContent=KIND_INC[ic.kind]||'現場';
  document.getElementById('ip-note').textContent=ic.focus_note||'—';
  document.getElementById('ip-blurb').textContent=ic.blurb||'';
  document.getElementById('ip-warn').classList.toggle('hidden',ic.changed!==0);
  const dn=[0,0,0,0,0];
  for(let i=0;i<DAMAGE.length;i++){
    const p=DAMAGE[i];
    if(Math.abs(p[0]-ic.lat)<0.006&&Math.abs(p[1]-ic.lon)<0.006&&p[2]>=1&&p[2]<=4)dn[p[2]]++;
  }
  const dEl=document.getElementById('ip-damage');
  if(dn[1]+dn[2]+dn[3]+dn[4]>0){
    dEl.classList.remove('hidden');
    dEl.innerHTML='<span class="dl">UNOSAT 建物被害評価（この一帯・2022年）</span>'
      +`<b style="color:#d6332e">破壊 ${dn[1]}</b> ・ `
      +`<b style="color:#e8732a">甚大 ${dn[2]}</b> ・ `
      +`<b style="color:#e8b13a">中程度 ${dn[3]}</b> ・ `
      +`<b style="color:#9ac06a">可能性 ${dn[4]}</b>`;
  }else{dEl.classList.add('hidden');}
  document.getElementById('cmp-bd').textContent=ic.before?ic.before.date:'—';
  document.getElementById('cmp-ad').textContent=ic.after?ic.after.date:'—';
  document.getElementById('ip-src').textContent='衛星画像: Esri Wayback リリース版 '
    +(ic.before?ic.before.date:'—')+' → '+(ic.after?ic.after.date:'—')
    +(ic.score!=null?' ・ 変化スコア '+ic.score:'')
    +'（日付は基盤の公開時期で、実撮影時期はこれより前のことがあります）';
  if(ic.before)cmpBefore.setUrl(ic.before.tmpl);
  if(ic.after)cmpAfter.setUrl(ic.after.tmpl);
  cmpSplit=50;document.getElementById('cmp-divider').style.left='50%';
  document.getElementById('inc-panel').classList.add('open');
  setTimeout(()=>{cmpMap.invalidateSize();
    cmpMap.setView([ic.lat,ic.lon],ic.zoom||16);applyCmpClip();
    if(cmpRing)cmpMap.removeLayer(cmpRing);
    cmpRing=L.circleMarker([ic.lat,ic.lon],{radius:30,color:'#ffd24a',weight:2.5,
      fill:false,dashArray:'5 5'}).addTo(cmpMap);
  },90);
}
function closeIncident(){
  document.getElementById('inc-panel').classList.remove('open');
  if(incWasPlaying){incWasPlaying=false;play();}
}
document.getElementById('ip-close').onclick=closeIncident;
(function(){
  const cmp=document.getElementById('cmp'),dv=document.getElementById('cmp-divider');
  function setSplit(cx){
    const r=cmp.getBoundingClientRect();
    cmpSplit=Math.max(3,Math.min(97,(cx-r.left)/r.width*100));
    dv.style.left=cmpSplit+'%';applyCmpClip();
  }
  dv.addEventListener('pointerdown',e=>{
    e.preventDefault();e.stopPropagation();
    try{dv.setPointerCapture(e.pointerId);}catch(_){}
    const mv=ev=>setSplit(ev.clientX);
    const up=()=>{dv.removeEventListener('pointermove',mv);
      dv.removeEventListener('pointerup',up);dv.removeEventListener('pointercancel',up);};
    dv.addEventListener('pointermove',mv);
    dv.addEventListener('pointerup',up);
    dv.addEventListener('pointercancel',up);
  });
})();

function drawIncidents(sc){
  (sc.incidents||[]).forEach(ic=>{
    const ico=L.divIcon({className:'',iconSize:[16,16],iconAnchor:[8,8],
      html:'<div class="inc-mk"></div>'});
    const m=L.marker([ic.lat,ic.lon],{icon:ico}).addTo(fx);
    m.bindTooltip(`◆ ${ic.title}<br>`
      +`<span style="color:#8b97a8">クリックで before / after スワイプ比較</span>`,
      {className:'evt-tip',direction:'top',sticky:true,offset:[0,-7]});
    m.on('click',()=>openIncident(ic));
  });
}

function showLayer(layer,on){
  if(on&&!map.hasLayer(layer))layer.addTo(map);
  if(!on&&map.hasLayer(layer))map.removeLayer(layer);
}

/* ---------- player state ---------- */
const P={si:-1,ci:0,elapsed:0,playing:false,speed:1,scenes:[],raf:null,last:0,cardIdx:-1};

function buildScenes(story){
  const first=story.scenes[0]||{lat:48.4,lon:32,zoom:6};
  const intro={type:'intro',title:story.title,date_label:'',
    lat:first.lat,lon:first.lon,zoom:Math.max(5,(first.zoom||6)-3),
    duration:13000,media:'wide',place:null,
    narration:[{title:story.subtitle,body:story.intro,source:null}],imagery:[]};
  return [intro].concat(story.scenes.map(s=>Object.assign({},s)));
}
function story(){return STORIES[P.si];}
function scene(){return P.scenes[P.ci];}
function totalDur(){return P.scenes.reduce((a,s)=>a+s.duration,0);}
function cumBefore(ci){let a=0;for(let i=0;i<ci;i++)a+=P.scenes[i].duration;return a;}

/* ---------- event dots (scattered, hover/tap) ---------- */
let evMarkers=[];
function buildEvents(story){
  evLayer.clearLayers();evMarkers=[];
  (story.events||[]).forEach(ev=>{
    const [kj,kc]=kindInfo(ev.kind);
    const m=L.circleMarker([ev.lat,ev.lon],{radius:5,weight:1.6,color:'#06080c',
      fillColor:kc,fillOpacity:0,opacity:0});
    m.bindTooltip(
      `<span class="et-d">${ev.date}</span> ・ <span class="et-k" style="color:${kc}">${kj}</span>`
      +`<br>${ev.summary}`,
      {className:'evt-tip',direction:'top',sticky:true,offset:[0,-4]});
    m.bindPopup(
      `<span class="ev-d">${ev.date}</span>`
      +`<span class="ev-k" style="background:${kc}2e;color:${kc}">${kj}</span><br>`
      +`${ev.summary}`
      +(ev.source?`<div class="ev-s">出典: ${ev.source}</div>`:''));
    evMarkers.push({ev:ev,m:m,kc:kc});
  });
}
function refreshEvents(){
  const cur=P.ci;            // real scene ord == player index; intro=0
  evMarkers.forEach(o=>{
    const on=o.ev.anchor<=cur;
    if(on&&!evLayer.hasLayer(o.m)){
      o.m.addTo(evLayer);
      o.m.setStyle({opacity:0,fillOpacity:0});
      let t=0;const iv=setInterval(()=>{
        t+=0.14;const v=Math.min(1,t);
        o.m.setStyle({opacity:0.95*v,fillOpacity:0.82*v});
        if(v>=1)clearInterval(iv);
      },26);
    }else if(!on&&evLayer.hasLayer(o.m)){
      evLayer.removeLayer(o.m);
    }
    if(evLayer.hasLayer(o.m))
      o.m.setRadius(o.ev.anchor===cur?8:5);
  });
}

/* ---------- chapter menu ---------- */
const cardsEl=document.getElementById('cards');
STORIES.forEach((st,i)=>{
  const sceneCount=st.scenes.length;
  const frames=st.scenes.reduce((a,s)=>a+s.imagery.length,0);
  const evCount=(st.events||[]).length;
  const incCount=st.scenes.reduce((a,s)=>a+((s.incidents||[]).length),0);
  const d=document.createElement('div');
  d.className='chapter';
  d.innerHTML=`<div class="cover" style="background-image:url('${st.cover}')">
      <span class="ch">CHAPTER ${i+1}</span></div>
    <div class="body">
      <div class="ttl">${st.title}</div>
      <div class="stl">「${st.subtitle}」</div>
      <div class="per">${st.period}</div>
      <div class="intro">${st.intro}</div>
      <div class="meta">${sceneCount} シーン ・ 衛星 ${frames}枚 ・ 事件 ${evCount} ・ 現場 ${incCount}</div>
    </div>`;
  d.onclick=()=>startStory(i);
  cardsEl.appendChild(d);
});

/* ---------- transitions ---------- */
function openMenu(){
  stopClock();
  P.si=-1;
  document.getElementById('menu').classList.remove('hidden');
  ['hud-top','narr','ctl','mini','fl-legend','vignette','inc-list','damage-stat']
    .forEach(id=>document.getElementById(id).classList.add('hidden'));
  document.getElementById('endcard').classList.add('hidden');
  document.getElementById('src-panel').classList.remove('open');
  document.getElementById('inc-panel').classList.remove('open');
  incWasPlaying=false;
  evLayer.clearLayers();evMarkers=[];
  damageLayer.clearLayers();lifeLayer.clearLayers();combatLayer.clearLayers();
}
function startStory(i){
  P.si=i;P.scenes=buildScenes(STORIES[i]);
  document.getElementById('menu').classList.add('hidden');
  document.getElementById('endcard').classList.add('hidden');
  ['hud-top','narr','ctl','mini','vignette']
    .forEach(id=>document.getElementById(id).classList.remove('hidden'));
  document.getElementById('chapter-name').textContent=STORIES[i].title;
  buildEvents(STORIES[i]);
  miniSetup(STORIES[i]);
  setTimeout(()=>mini.invalidateSize(),60);
  buildTicks();
  gotoScene(0,0,true);
  play();
}

/* ---------- scene setup ---------- */
function gotoScene(ci,elapsed,fly){
  ci=Math.max(0,Math.min(P.scenes.length-1,ci));
  P.ci=ci;P.elapsed=elapsed||0;P.cardIdx=-1;
  const sc=scene();
  renderLocalLayers(sc);
  setupScene(sc,fly!==false);
  update(true);
  refreshEvents();
  miniGoto(sc);
  buildIncList(sc);
}
function setupScene(sc,fly){
  fx.clearLayers();
  sc._fi=-1;
  const dive=(sc.media==='time_machine'||sc.media==='before_after'||sc.media==='event');
  showLayer(esriSat,dive);
  const hasFrames=sc.imagery&&sc.imagery.length;
  // wayback layers
  if(sc.media==='time_machine'&&hasFrames){
    wbA.setUrl(sc.imagery[0].url);wbA.setOpacity(1);showLayer(wbA,true);showLayer(wbB,false);
  }else if(sc.media==='before_after'&&hasFrames){
    wbA.setUrl(sc.imagery[0].url);wbA.setOpacity(1);showLayer(wbA,true);
    wbB.setUrl(sc.imagery[sc.imagery.length-1].url);wbB.setOpacity(0);showLayer(wbB,true);
  }else{
    showLayer(wbA,false);showLayer(wbB,false);
  }
  // fx markers
  if(sc.media==='event'){
    sc._pulse=L.circleMarker([sc.lat,sc.lon],{radius:12,color:'#ff7a7a',weight:2,
      fillColor:'#ff7a7a',fillOpacity:.25}).addTo(fx);
  }else if(sc.media==='frontline'){
    sc._fl=sc.frontline||[];sc._fli=-1;sc._flPoly=null;
    if(!sc._fl.length){
      sc._ring=L.circle([sc.lat,sc.lon],{radius:3000,color:'#ffb24a',weight:2,
        fillColor:'#ffb24a',fillOpacity:.07,dashArray:'5 6'}).addTo(fx);
    }
    drawMil(sc);
  }
  drawIncidents(sc);
  setLegend(sc.media==='frontline');
  if(fly){
    map.flyTo([sc.lat,sc.lon],sc.zoom,{duration:1.6});
  }else{
    map.setView([sc.lat,sc.lon],sc.zoom,{animate:false});
  }
  if(map.hasLayer(wbA))wbA.bringToFront();
  if(map.hasLayer(wbB))wbB.bringToFront();
  document.getElementById('scene-title').textContent=sc.title;
  const idx=P.ci, n=P.scenes.length-1;
  document.getElementById('scene-counter').textContent=
    P.ci===0?'はじめに':`シーン ${idx} / ${n}`;
}

/* ---------- per-frame update ---------- */
function update(forceCard){
  const sc=scene();
  const prog=Math.max(0,Math.min(1,P.elapsed/sc.duration));
  // media
  if(sc.media==='time_machine'&&sc.imagery.length){
    const n=sc.imagery.length;
    let fi=Math.min(n-1,Math.floor(prog*n));
    if(fi!==sc._fi){sc._fi=fi;wbA.setUrl(sc.imagery[fi].url);}
    setDate(sc.imagery[fi].date.slice(0,4),`衛星 ${sc.imagery[fi].date}`);
  }else if(sc.media==='before_after'&&sc.imagery.length){
    let o=(prog-0.30)/0.42;o=Math.max(0,Math.min(1,o));
    wbB.setOpacity(o);
    const f=sc.imagery,a=f[0].date.slice(0,4),b=f[f.length-1].date.slice(0,4);
    setDate(o<.5?a:b,`${a} → ${b}`);
  }else if(sc.media==='event'&&sc._pulse){
    const r=11+10*Math.abs(Math.sin(prog*Math.PI*3));
    sc._pulse.setRadius(r);
    setDate(sc.date_label,'');
  }else if(sc.media==='frontline'&&sc._fl&&sc._fl.length){
    const n=sc._fl.length;
    let fi=Math.min(n-1,Math.floor(prog*n));
    if(fi!==sc._fli){
      sc._fli=fi;
      if(sc._flPoly)fx.removeLayer(sc._flPoly);
      const snap=sc._fl[fi],col=FL_COL[snap.control]||'#e0533a';
      sc._flPoly=L.polygon(snap.ring,{color:col,weight:2,fillColor:col,
        fillOpacity:.24,dashArray:'5 5'}).addTo(fx);
      sc._flPoly.bringToBack();   // keep arrows / defense lines on top
      sc._flPoly.bindTooltip(`${FL_JA[snap.control]||'戦線'}（概略 ${snap.date}）`,
        {className:'evt-tip',sticky:true});
    }
    const s=sc._fl[sc._fli];
    setDate(s.date.slice(0,4),`戦線 ${s.date}（概略）`);
  }else if(sc.media==='frontline'&&sc._ring){
    sc._ring.setRadius(2500+prog*16000);
    setDate(sc.date_label,'');
  }else{
    setDate(sc.date_label||(sc.type==='intro'?'':'—'),'');
  }
  // narration cards
  const cards=sc.narration.length||1;
  let ci=Math.min(cards-1,Math.floor(prog*cards));
  if(ci!==P.cardIdx||forceCard){P.cardIdx=ci;renderCard(sc,ci);}
  // progress bar
  const g=cumBefore(P.ci)+P.elapsed, frac=g/totalDur();
  document.getElementById('bar-fill').style.width=(frac*100)+'%';
  document.getElementById('bar-head').style.left=(frac*100)+'%';
}
function setDate(big,small){
  document.getElementById('date-badge').innerHTML=
    big?`${big}${small?` <small>${small}</small>`:''}`:'<small>—</small>';
}
function renderCard(sc,ci){
  const c=sc.narration[ci]||{title:'',body:'',source:null};
  const box=document.getElementById('narr');
  box.classList.remove('show');box.classList.add('fade');
  setTimeout(()=>{
    document.getElementById('narr-title').textContent=c.title||'';
    document.getElementById('narr-body').textContent=c.body||'';
    document.getElementById('narr-src').textContent=c.source?('出典: '+c.source):'';
    const dots=document.getElementById('narr-dots');dots.innerHTML='';
    for(let i=0;i<sc.narration.length;i++){
      const e=document.createElement('i');if(i===ci)e.className='on';dots.appendChild(e);
    }
    box.classList.remove('fade');box.classList.add('show');
  },180);
}

/* ---------- clock ---------- */
function play(){
  if(P.playing)return;
  P.playing=true;document.getElementById('play').textContent='⏸';
  P.last=performance.now();
  P.raf=requestAnimationFrame(tick);
}
function pause(){
  P.playing=false;document.getElementById('play').textContent='▶';
  if(P.raf)cancelAnimationFrame(P.raf);P.raf=null;
}
function stopClock(){pause();}
function tick(ts){
  if(!P.playing)return;
  const dt=(ts-P.last)*P.speed;P.last=ts;
  P.elapsed+=dt;
  const sc=scene();
  if(P.elapsed>=sc.duration){
    if(P.ci>=P.scenes.length-1){endStory();return;}
    gotoScene(P.ci+1,0,true);
  }else{
    update(false);
  }
  P.raf=requestAnimationFrame(tick);
}

/* ---------- progress ticks ---------- */
function buildTicks(){
  const bar=document.getElementById('bar');
  bar.querySelectorAll('.tick').forEach(e=>e.remove());
  let acc=0;const tot=totalDur();
  P.scenes.forEach((s,i)=>{
    acc+=s.duration;
    if(i<P.scenes.length-1){
      const t=document.createElement('div');t.className='tick';
      t.style.left=(acc/tot*100)+'%';bar.appendChild(t);
    }
  });
}
document.getElementById('bar').addEventListener('click',e=>{
  const r=e.currentTarget.getBoundingClientRect();
  const frac=Math.max(0,Math.min(1,(e.clientX-r.left)/r.width));
  const g=frac*totalDur();
  let acc=0,target=0;
  for(let i=0;i<P.scenes.length;i++){
    if(g<acc+P.scenes[i].duration){target=i;break;}
    acc+=P.scenes[i].duration;target=i;
  }
  gotoScene(target,g-acc,true);
});

/* ---------- end ---------- */
function endStory(){
  pause();
  document.getElementById('end-title').textContent=STORIES[P.si].title+' — 完';
  document.getElementById('end-hero').style.backgroundImage=`url('${STORIES[P.si].cover}')`;
  document.getElementById('endcard').classList.remove('hidden');
}

/* ---------- controls ---------- */
document.getElementById('play').onclick=()=>{P.playing?pause():play();};
document.getElementById('prev').onclick=()=>{
  if(P.elapsed>2500){gotoScene(P.ci,0,false);}else{gotoScene(Math.max(0,P.ci-1),0,true);}
};
document.getElementById('next').onclick=()=>{
  if(P.ci>=P.scenes.length-1){endStory();}else{gotoScene(P.ci+1,0,true);}
};
document.getElementById('speed').onchange=e=>{P.speed=parseFloat(e.target.value);};
document.getElementById('btn-menu').onclick=openMenu;
document.getElementById('end-menu').onclick=openMenu;
document.getElementById('end-replay').onclick=()=>{
  document.getElementById('endcard').classList.add('hidden');
  gotoScene(0,0,true);play();
};
document.getElementById('btn-src').onclick=()=>
  document.getElementById('src-panel').classList.toggle('open');
document.getElementById('src-close').onclick=()=>
  document.getElementById('src-panel').classList.remove('open');
document.getElementById('tg-damage').onclick=()=>{
  showDamage=!showDamage;syncToggles();renderLocalLayers(scene(),true);};
document.getElementById('tg-life').onclick=()=>{
  showLife=!showLife;syncToggles();renderLocalLayers(scene(),true);};
document.getElementById('tg-combat').onclick=()=>{
  showCombat=!showCombat;syncToggles();renderLocalLayers(scene(),true);};
document.addEventListener('keydown',e=>{
  if(P.si<0)return;
  if(e.code==='Space'){e.preventDefault();P.playing?pause():play();}
  if(e.code==='ArrowRight')document.getElementById('next').click();
  if(e.code==='ArrowLeft')document.getElementById('prev').click();
});

/* ---------- sources panel ---------- */
const sl=document.getElementById('src-list');
SOURCES.forEach(s=>{
  const d=document.createElement('div');d.className='s';
  d.innerHTML=`<b>${s.title}</b><br>${s.publisher||''} `
    +`<span class="tier">[${s.tier||'-'}]</span>`
    +(s.url?`<br><a href="${s.url}" target="_blank" rel="noopener">${s.url}</a>`:'');
  sl.appendChild(d);
});
</script></body></html>"""

html = (HTML.replace('__STORIES__', json.dumps(stories, ensure_ascii=False))
            .replace('__META__', json.dumps(meta, ensure_ascii=False))
            .replace('__SOURCES__', json.dumps(src_list, ensure_ascii=False))
            .replace('__DAMAGE__', json.dumps(damage_points))
            .replace('__POIS__', json.dumps(pois, ensure_ascii=False))
            .replace('__UCDP__', json.dumps(ucdp_events, ensure_ascii=False)))

with open(OUT, 'w', encoding='utf-8') as f:
    f.write(html)
print(f"[dashboard] {OUT} ({os.path.getsize(OUT)//1024} KB)")
print(f"[dashboard] stories={meta['stories']} scenes={meta['scenes']} "
      f"narration={meta['narration']} imagery_frames={meta['imagery_frames']}")

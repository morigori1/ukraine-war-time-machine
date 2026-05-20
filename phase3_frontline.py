"""Phase 3: frontline snapshots — territorial-control polygons for frontline_move.

Each frontline_move scene gets a short sequence of dated control polygons; the
dashboard steps through them so the area of control visibly grows (advance),
seals (blockade), or shrinks (liberation) over the scene.

IMPORTANT: these polygons are SCHEMATIC approximations drawn from public reporting
(ISW / DeepStateMAP-style maps). They are NOT survey-grade frontlines — they convey
direction and rough extent only. The dashboard labels them 「概略」accordingly.

Adds a scene_id column to frontline_snapshot if missing (so phase1 need not re-run).
Run after phase1_schema.py. Re-runnable (clears frontline_snapshot).
"""
import sqlite3, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')

# polygon rings: lists of [lon, lat] (GeoJSON order), auto-closed on insert.
CRIMEA_FULL = [[33.6, 46.15], [34.6, 46.05], [35.8, 45.5], [36.65, 45.45],
               [36.45, 45.0], [35.3, 44.85], [34.6, 44.4], [33.8, 44.55],
               [33.0, 44.75], [32.5, 45.4]]
CRIMEA_SMALL = [[33.7, 45.25], [34.6, 45.2], [34.7, 44.7], [33.8, 44.62],
                [33.45, 44.95]]
CRIMEA_MID = [[33.0, 45.75], [34.9, 45.65], [35.5, 45.0], [34.9, 44.5],
              [33.6, 44.5], [32.9, 44.95]]

ADV1 = [[29.75, 51.55], [30.45, 51.55], [30.5, 51.05], [29.85, 51.05]]
ADV2 = [[29.6, 51.55], [30.5, 51.55], [30.6, 50.85], [29.8, 50.85]]
ADV3 = [[29.5, 51.55], [30.55, 51.55], [30.62, 50.5], [29.95, 50.45], [29.5, 51.0]]
ADV4 = [[29.45, 51.58], [30.62, 51.58], [30.68, 50.42], [29.85, 50.38], [29.45, 50.98]]
ADV4_SMALL = [[29.7, 51.58], [30.62, 51.58], [30.6, 50.85], [30.0, 50.75], [29.7, 51.1]]

COR1 = [[33.0, 46.5], [34.6, 46.5], [34.7, 46.05], [33.0, 46.05]]
COR2 = [[32.3, 46.9], [35.0, 46.85], [35.1, 46.05], [32.4, 46.05]]
COR3 = [[32.2, 46.98], [35.65, 46.98], [35.75, 46.05], [32.3, 46.05]]
KHERSON_WB = [[32.2, 47.05], [33.45, 47.0], [33.55, 46.4], [32.35, 46.5]]
KHERSON_WB_SM = [[32.55, 46.95], [33.35, 46.9], [33.4, 46.55], [32.6, 46.6]]
# Kharkiv-counteroffensive area (Sep 2022)
KHARKIV_RU_FULL = [[36.40, 49.85], [37.85, 49.85], [37.90, 49.10], [36.50, 49.05]]
KHARKIV_RU_MID  = [[36.80, 49.85], [37.85, 49.85], [37.90, 49.10], [36.90, 49.05]]
# Western Donetsk Oblast — Russian advance 2024-2025 (rough)
WDONETSK_2024MAR = [[37.75, 48.20], [37.95, 48.20], [37.95, 47.75], [37.75, 47.75]]
WDONETSK_2024SEP = [[37.30, 48.30], [37.95, 48.30], [37.95, 47.70], [37.30, 47.70]]
WDONETSK_2025MAR = [[37.15, 48.35], [37.95, 48.35], [37.95, 47.65], [37.20, 47.65]]

# FRONTLINE[(story_code, scene_ord)] = [ (date, control, ring), ... ]
#   control: occupied / advance / blockade / liberated
FRONTLINE = {
 ('crimea2014', 7): [
   ('2014-03-01', 'occupied', CRIMEA_SMALL),
   ('2014-03-05', 'occupied', CRIMEA_MID),
   ('2014-03-10', 'blockade', CRIMEA_FULL),
   ('2014-03-15', 'blockade', CRIMEA_FULL),
 ],
 ('kyiv2022', 5): [
   ('2022-02-25', 'advance', ADV1),
   ('2022-03-01', 'advance', ADV2),
   ('2022-03-05', 'advance', ADV3),
   ('2022-03-10', 'advance', ADV4),
 ],
 ('kyiv2022', 11): [
   ('2022-03-29', 'occupied',  ADV4),
   ('2022-04-01', 'occupied',  ADV4_SMALL),
   ('2022-04-03', 'liberated', ADV4),
 ],
 ('south2022', 2): [
   ('2022-02-24', 'advance',  COR1),
   ('2022-02-27', 'advance',  COR2),
   ('2022-03-02', 'occupied', COR3),
 ],
 ('south2022', 11): [
   ('2022-09-01', 'occupied',  KHERSON_WB),
   ('2022-10-15', 'occupied',  KHERSON_WB_SM),
   ('2022-11-11', 'liberated', KHERSON_WB),
 ],
 ('donbas2022', 7): [
   ('2022-09-05', 'occupied',  KHARKIV_RU_FULL),
   ('2022-09-10', 'occupied',  KHARKIV_RU_MID),
   ('2022-09-13', 'liberated', KHARKIV_RU_FULL),
 ],
 ('line2024', 10): [
   ('2024-03-01', 'occupied',  WDONETSK_2024MAR),
   ('2024-09-01', 'occupied',  WDONETSK_2024SEP),
   ('2025-03-01', 'occupied',  WDONETSK_2025MAR),
 ],
}

# Military features overlaid on frontline_move scenes — the legible "who pushed
# where" layer. side: ru / ua ; ftype: advance / withdraw / defense.
# Each line is a list of [lon, lat] waypoints; advance/withdraw get an arrowhead
# at the last point, defense renders as a bold line.
# MIL[(story_code, scene_ord)] = [ (side, ftype, label, line), ... ]
MIL = {
 ('crimea2014', 7): [
   ('ru', 'advance', 'セヴァストポリ方面からの展開',
    [[33.53, 44.62], [33.80, 44.78], [34.10, 44.95]]),
   ('ru', 'advance', '地峡（ペレコープ・チョンガル）の封鎖',
    [[34.10, 44.95], [33.95, 45.55], [33.72, 46.12]]),
   # 2014年クリミアでは、組織的なウクライナ軍の防衛線は形成されなかった。
 ],
 ('kyiv2022', 5): [
   ('ru', 'advance', 'ロシア軍 主軸：ベラルーシ→イヴァンキフ→ホストメル',
    [[30.00, 51.52], [29.89, 50.94], [30.04, 50.72], [30.19, 50.60]]),
   ('ru', 'advance', 'ロシア軍：ブチャ・イルピン方面への圧力',
    [[30.19, 50.60], [30.21, 50.545], [30.25, 50.52]]),
   ('ua', 'defense', 'ウクライナ軍 防衛線：イルピン川',
    [[30.36, 50.71], [30.30, 50.62], [30.25, 50.52], [30.16, 50.45]]),
 ],
 ('kyiv2022', 11): [
   ('ru', 'withdraw', 'ロシア軍：キーウ北方への撤退',
    [[30.19, 50.60], [30.04, 50.78], [29.89, 50.94], [30.00, 51.52]]),
   ('ua', 'defense', '保持されたウクライナ軍 防衛線',
    [[30.36, 50.71], [30.30, 50.62], [30.25, 50.52], [30.16, 50.45]]),
 ],
 ('south2022', 2): [
   ('ru', 'advance', 'ロシア軍：クリミア→ヘルソン→ミコライウ方面',
    [[34.30, 46.07], [33.40, 46.42], [32.62, 46.64], [32.05, 46.95]]),
   ('ru', 'advance', 'ロシア軍：アゾフ海沿岸→メリトポリ方面',
    [[34.20, 45.95], [34.80, 46.42], [35.37, 46.85], [36.10, 46.80]]),
   ('ua', 'defense', 'ウクライナ軍 防衛線：ミコライウ',
    [[31.85, 47.25], [31.92, 47.00], [31.96, 46.72]]),
 ],
 ('donbas2022', 4): [
   ('ru', 'advance', 'ロシア軍：ルハンシク州（双子都市）への南下圧力',
    [[38.40, 49.20], [38.49, 49.05], [38.43, 48.92]]),
   ('ru', 'advance', 'ロシア軍：ドネツク北方（アヴディーフカ方面）',
    [[37.74, 48.00], [37.74, 48.10], [37.75, 48.13]]),
 ],
 ('donbas2022', 7): [
   ('ua', 'advance', 'ウクライナ軍：バラクリヤ→イジューム軸',
    [[36.23, 49.99], [36.84, 49.45], [37.28, 49.19]]),
   ('ua', 'advance', 'ウクライナ軍：クピャンスク方面',
    [[36.23, 49.99], [37.00, 49.85], [37.61, 49.71]]),
   ('ru', 'withdraw', 'ロシア軍：オスキル川対岸への撤退',
    [[37.28, 49.19], [37.80, 49.10], [38.10, 49.00]]),
 ],
 ('line2024', 10): [
   ('ru', 'advance', 'ロシア軍：アヴディーフカ→セリドヴェ→ポクロウシク軸',
    [[37.75, 48.13], [37.40, 48.18], [37.20, 48.27]]),
   ('ru', 'advance', 'ロシア軍：南側（ヴフレダル・クラホヴェ方面）',
    [[37.30, 47.80], [37.20, 47.95], [37.15, 48.10]]),
   ('ua', 'defense', 'ウクライナ軍 防衛線：ポクロウシク西',
    [[37.00, 48.45], [37.05, 48.20], [37.10, 48.00]]),
 ],
 ('south2022', 11): [
   ('ua', 'advance', 'ウクライナ軍：ヘルソンへの反攻',
    [[32.45, 47.28], [32.55, 46.96], [32.62, 46.64]]),
   ('ru', 'withdraw', 'ロシア軍：ドニプロ川対岸への撤退',
    [[32.62, 46.64], [32.69, 46.55], [32.78, 46.44]]),
 ],
}


def ensure_scene_id_column(cur):
    cols = [r[1] for r in cur.execute("PRAGMA table_info(frontline_snapshot)")]
    if 'scene_id' not in cols:
        cur.execute("ALTER TABLE frontline_snapshot ADD COLUMN scene_id INTEGER")
        print("[phase3] added column frontline_snapshot.scene_id")


def ensure_mil_table(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS mil_feature (
        id INTEGER PRIMARY KEY,
        scene_id INTEGER,
        ord INTEGER,
        side TEXT,            -- ru / ua
        ftype TEXT,           -- advance / withdraw / defense
        label TEXT,
        geojson TEXT,
        source_id INTEGER)""")


def main():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    ensure_scene_id_column(cur)
    ensure_mil_table(cur)
    cur.execute("DELETE FROM frontline_snapshot")
    cur.execute("DELETE FROM mil_feature")

    # schematic-frontline source
    cur.execute("""INSERT INTO source(kind, title, publisher, confidence_tier)
                   VALUES('reference','戦線概略図（公開情報に基づく概略・非精密）',
                          'ISW / DeepStateMAP 等の公開地図に基づく概略','circumstantial')""")
    src_id = cur.lastrowid

    inserted, unmatched = 0, []
    for (code, scene_ord), snaps in FRONTLINE.items():
        row = cur.execute("""SELECT sc.id, sc.story_id FROM scene sc
                             JOIN story st ON st.id=sc.story_id
                             WHERE st.code=? AND sc.ord=?""", (code, scene_ord)).fetchone()
        if not row:
            unmatched.append(f"{code}#{scene_ord}")
            continue
        scene_id, story_id = row
        for date, control, ring in snaps:
            closed = ring + [ring[0]] if ring[0] != ring[-1] else ring
            geo = json.dumps({'type': 'Polygon', 'coordinates': [closed]})
            cur.execute("""INSERT INTO frontline_snapshot
                (story_id, scene_id, snapshot_date, control, geojson, source_id)
                VALUES(?,?,?,?,?,?)""",
                (story_id, scene_id, date, control, geo, src_id))
            inserted += 1

    mil_inserted, mil_unmatched = 0, []
    for (code, scene_ord), feats in MIL.items():
        row = cur.execute("""SELECT sc.id FROM scene sc JOIN story st ON st.id=sc.story_id
                             WHERE st.code=? AND sc.ord=?""", (code, scene_ord)).fetchone()
        if not row:
            mil_unmatched.append(f"{code}#{scene_ord}")
            continue
        scene_id = row[0]
        for i, (side, ftype, label, line) in enumerate(feats, start=1):
            geo = json.dumps({'type': 'LineString', 'coordinates': line})
            cur.execute("""INSERT INTO mil_feature
                (scene_id, ord, side, ftype, label, geojson, source_id)
                VALUES(?,?,?,?,?,?,?)""",
                (scene_id, i, side, ftype, label, geo, src_id))
            mil_inserted += 1

    con.commit()
    print(f"[phase3] frontline snapshots inserted: {inserted}")
    print(f"[phase3] military features inserted: {mil_inserted}")
    if unmatched:
        print(f"[phase3][WARN] unmatched scenes: {unmatched}")
    if mil_unmatched:
        print(f"[phase3][WARN] unmatched mil scenes: {mil_unmatched}")
    for code, ordn, n in cur.execute("""SELECT st.code, sc.ord, COUNT(fs.id)
                                        FROM frontline_snapshot fs
                                        JOIN scene sc ON sc.id=fs.scene_id
                                        JOIN story st ON st.id=sc.story_id
                                        GROUP BY fs.scene_id ORDER BY st.ord, sc.ord"""):
        print(f"  {code} scene#{ordn}: {n} snapshots")
    con.close()


if __name__ == '__main__':
    main()

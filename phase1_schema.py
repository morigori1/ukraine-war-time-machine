"""Phase 1: schema + 3-chapter scene seed.

Builds uwar.db — the storytelling spine for the Ukraine war-scars time machine.
Three independent chapters (story), each a sequence of ordered scenes:

  crimea2014 — クリミア 2014 「戦争と呼ばれなかった侵攻」
  kyiv2022   — キエフ 2022   「持ちこたえた首都」
  south2022  — 南部 2022–    「包囲」

No network. Deterministic. Re-runnable (drops + recreates).
Narration text is added by phase5; satellite imagery by phase2.

Coordinates are public-knowledge approximations (settlement / facility centroids);
focus_zoom drives the dashboard camera. Treat all positions as ±, not survey-grade.
"""
import sqlite3, os

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')

SCHEMA = """
DROP TABLE IF EXISTS narration;
DROP TABLE IF EXISTS conflict_event;
DROP TABLE IF EXISTS frontline_snapshot;
DROP TABLE IF EXISTS imagery_release;
DROP TABLE IF EXISTS obs_link;
DROP TABLE IF EXISTS observation;
DROP TABLE IF EXISTS scene;
DROP TABLE IF EXISTS story;
DROP TABLE IF EXISTS damage_site;
DROP TABLE IF EXISTS place;
DROP TABLE IF EXISTS source;

CREATE TABLE source (
    id INTEGER PRIMARY KEY,
    kind TEXT,                 -- report / news / dataset / satellite / seed_note
    title TEXT,
    publisher TEXT,
    url TEXT,
    captured_at TEXT,
    archive_uri TEXT,
    archive_sha256 TEXT,
    confidence_tier TEXT       -- verified / corroborated / circumstantial
);

CREATE TABLE place (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE,
    name_ja TEXT,
    name_uk TEXT,
    name_en TEXT,
    oblast TEXT,
    lat REAL, lon REAL,
    kind TEXT                  -- city / facility / region / square / dam ...
);

CREATE TABLE damage_site (
    id INTEGER PRIMARY KEY,
    place_id INTEGER,
    label TEXT,
    kind TEXT,                 -- residential / military / transport / cultural / energy / medical
    lat REAL, lon REAL,
    notes TEXT
);

CREATE TABLE story (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    ord INTEGER,
    title TEXT,
    subtitle TEXT,
    period_start TEXT,
    period_end TEXT,
    intro_text TEXT
);

CREATE TABLE scene (
    id INTEGER PRIMARY KEY,
    story_id INTEGER,
    ord INTEGER,
    scene_type TEXT,           -- establishing / location_dive / before_after / frontline_move / event_beat / epilogue
    title TEXT,
    date_label TEXT,
    focus_lat REAL, focus_lon REAL, focus_zoom REAL,
    duration_ms INTEGER,
    media_kind TEXT,           -- wide / time_machine / before_after / frontline / event
    place_id INTEGER
);

CREATE TABLE narration (
    id INTEGER PRIMARY KEY,
    scene_id INTEGER,
    ord INTEGER,
    title TEXT,
    body TEXT,
    source_id INTEGER
);

CREATE TABLE imagery_release (
    id INTEGER PRIMARY KEY,
    scene_id INTEGER,
    place_id INTEGER,
    release_num INTEGER,
    release_date TEXT,
    tile_z INTEGER, tile_x INTEGER, tile_y INTEGER,
    tile_url TEXT,
    tile_sha256 TEXT,
    is_distinct INTEGER
);

CREATE TABLE frontline_snapshot (
    id INTEGER PRIMARY KEY,
    story_id INTEGER,
    snapshot_date TEXT,
    control TEXT,               -- occupied / liberated / contested
    geojson TEXT,
    source_id INTEGER
);

CREATE TABLE conflict_event (
    id INTEGER PRIMARY KEY,
    scene_id INTEGER,
    happened_on TEXT,
    kind TEXT,
    lat REAL, lon REAL,
    summary TEXT,
    source_id INTEGER
);

CREATE TABLE observation (
    id INTEGER PRIMARY KEY,
    kind TEXT,
    captured_at TEXT,
    obs_lat REAL, obs_lon REAL,
    payload_json TEXT,
    source_id INTEGER,
    confidence_tier TEXT
);
CREATE TABLE obs_link (
    id INTEGER PRIMARY KEY,
    observation_id INTEGER,
    place_id INTEGER,
    link_kind TEXT,
    weight REAL
);

CREATE INDEX idx_scene_story ON scene(story_id, ord);
CREATE INDEX idx_narr_scene ON narration(scene_id, ord);
CREATE INDEX idx_imagery_scene ON imagery_release(scene_id);
CREATE INDEX idx_event_scene ON conflict_event(scene_id);
"""

# ---------------------------------------------------------------------------
# Places — named locations referenced by scenes. Coordinates are public-knowledge
# approximations (settlement / facility centroids).
# key: (name_ja, name_uk, name_en, oblast, lat, lon, kind)
PLACES = {
    # --- Crimea 2014 ---
    'kyiv_maidan':   ('独立広場（マイダン）', 'Майдан Незалежності', 'Maidan Nezalezhnosti', 'Kyiv', 50.4500, 30.5236, 'square'),
    'crimea_pen':    ('クリミア半島', 'Кримський півострів', 'Crimean Peninsula', 'Crimea', 45.30, 34.40, 'region'),
    'simferopol_rada': ('クリミア最高会議', 'Верховна Рада Криму', 'Supreme Council of Crimea', 'Crimea', 44.9516, 34.1009, 'facility'),
    'simferopol_apt': ('シンフェロポリ国際空港', 'Аеропорт Сімферополь', 'Simferopol Intl Airport', 'Crimea', 45.0382, 33.9831, 'facility'),
    'belbek':        ('ベルベク空軍基地', 'Аеродром Бельбек', 'Belbek Air Base', 'Crimea', 44.6867, 33.5670, 'facility'),
    'perevalne':     ('ペレヴァリネ駐屯地', 'Перевальне', 'Perevalne base', 'Crimea', 44.8451, 34.3161, 'facility'),
    'perekop':       ('ペレコープ地峡', 'Перекопський перешийок', 'Perekop Isthmus', 'Crimea', 46.1600, 33.6900, 'region'),
    'simferopol':    ('シンフェロポリ', 'Сімферополь', 'Simferopol', 'Crimea', 44.9521, 34.1024, 'city'),
    'novoozerne':    ('ノヴォオゼルネ海軍基地', 'Новоозерне', 'Novoozerne naval base', 'Crimea', 45.3837, 33.1170, 'facility'),
    'kerch_bridge':  ('ケルチ海峡大橋', 'Кримський міст', 'Crimean Bridge', 'Crimea', 45.2786, 36.5393, 'facility'),
    'crimea_south':  ('クリミア南岸', 'Південний берег Криму', 'Southern Crimea coast', 'Crimea', 44.5000, 34.2000, 'region'),
    # --- Kyiv 2022 ---
    'ukraine':       ('ウクライナ全土', 'Україна', 'Ukraine', None, 49.00, 31.50, 'region'),
    'kyiv_north':    ('キエフ州北部', 'Північ Київщини', 'Northern Kyiv oblast', 'Kyiv', 51.10, 30.05, 'region'),
    'hostomel_apt':  ('アントノフ空港（ホストメル）', 'Аеропорт «Антонов»', 'Antonov Airport (Hostomel)', 'Kyiv', 50.6048, 30.1909, 'facility'),
    'ivankiv':       ('イヴァンキフ', 'Іванків', 'Ivankiv', 'Kyiv', 50.9330, 29.9043, 'town'),
    'bucha':         ('ブチャ', 'Буча', 'Bucha', 'Kyiv', 50.5503, 30.2107, 'city'),
    'irpin_bridge':  ('イルピン橋（ロマニフカ）', 'Романівський міст', 'Romanivka bridge, Irpin', 'Kyiv', 50.5667, 30.2456, 'facility'),
    'irpin':         ('イルピン', 'Ірпінь', 'Irpin', 'Kyiv', 50.5207, 30.2449, 'city'),
    'borodyanka':    ('ボロジャンカ', 'Бородянка', 'Borodyanka', 'Kyiv', 50.6438, 29.9278, 'town'),
    'hostomel':      ('ホストメル', 'Гостомель', 'Hostomel', 'Kyiv', 50.5658, 30.1981, 'town'),
    'kyiv_oblast':   ('キエフ州', 'Київська область', 'Kyiv oblast', 'Kyiv', 50.70, 30.10, 'region'),
    'kyiv':          ('キーウ', 'Київ', 'Kyiv', 'Kyiv', 50.4501, 30.5234, 'city'),
    # --- South 2022 ---
    'south_pen':     ('ウクライナ南部', 'Південь України', 'Southern Ukraine', None, 46.50, 34.80, 'region'),
    'kherson':       ('ヘルソン', 'Херсон', 'Kherson', 'Kherson', 46.6354, 32.6169, 'city'),
    'melitopol':     ('メリトポリ', 'Мелітополь', 'Melitopol', 'Zaporizhzhia', 46.8467, 35.3827, 'city'),
    'zaporizhzhia_npp': ('ザポリージャ原子力発電所', 'Запорізька АЕС', 'Zaporizhzhia NPP', 'Zaporizhzhia', 47.5126, 34.5895, 'facility'),
    'mariupol':      ('マリウポリ', 'Маріуполь', 'Mariupol', 'Donetsk', 47.0958, 37.5500, 'city'),
    'mariupol_hosp': ('マリウポリ第3病院', 'Маріупольська лікарня №3', 'Mariupol Hospital No.3', 'Donetsk', 47.1009, 37.5520, 'facility'),
    'mariupol_theatre': ('マリウポリ・ドラマ劇場', 'Маріупольський драмтеатр', 'Mariupol Drama Theatre', 'Donetsk', 47.0958, 37.5447, 'facility'),
    'azovstal':      ('アゾフスタリ製鉄所', 'Азовсталь', 'Azovstal steelworks', 'Donetsk', 47.0883, 37.6360, 'facility'),
    'kherson_oblast': ('ヘルソン州', 'Херсонська область', 'Kherson oblast', 'Kherson', 46.80, 33.20, 'region'),
    'kakhovka_dam':  ('カホフカ・ダム', 'Каховська ГЕС', 'Kakhovka Dam', 'Kherson', 46.7783, 33.3700, 'dam'),
    # --- East / Donbas 2022– ---
    'east_overview': ('ウクライナ東部', 'Схід України', 'Eastern Ukraine', None, 49.00, 37.50, 'region'),
    'kharkiv':       ('ハルキウ', 'Харків', 'Kharkiv', 'Kharkiv', 49.9923, 36.2310, 'city'),
    'severodonetsk': ('セヴェロドネツク', 'Сєвєродонецьк', 'Sievierodonetsk', 'Luhansk', 48.9479, 38.4936, 'city'),
    'lysychansk':    ('リシチャンスク', 'Лисичанськ', 'Lysychansk', 'Luhansk', 48.9173, 38.4286, 'city'),
    'izyum':         ('イジューム', 'Ізюм', 'Izium', 'Kharkiv', 49.1913, 37.2784, 'city'),
    'bakhmut':       ('バフムート', 'Бахмут', 'Bakhmut', 'Donetsk', 48.5894, 38.0021, 'city'),
    'avdiivka':      ('アヴディーフカ', 'Авдіївка', 'Avdiivka', 'Donetsk', 48.1339, 37.7467, 'city'),
    # --- Infrastructure attacks 2022– ---
    'trypillia_tpp': ('トリピリスカTES', 'Трипільська ТЕС', 'Trypilska TPP', 'Kyiv', 50.1006, 30.7517, 'facility'),
    'burshtyn_tpp':  ('ブルシュチンTES', 'Бурштинська ТЕС', 'Burshtyn TPP', 'Ivano-Frankivsk', 49.2358, 24.6633, 'facility'),
    'ladyzhyn_tpp':  ('ラディジンTES', 'Ладижинська ТЕС', 'Ladyzhyn TPP', 'Vinnytsia', 48.7055, 29.2236, 'facility'),
    'dnipro_hpp':    ('ドニプロ水力発電所', 'Дніпровська ГЕС', 'Dnipro HPP', 'Zaporizhzhia', 47.8679, 35.0894, 'facility'),
    'lviv':          ('リヴィウ', 'Львів', 'Lviv', 'Lviv', 49.8420, 24.0316, 'city'),
    'odesa':         ('オデーサ', 'Одеса', 'Odesa', 'Odesa', 46.4843, 30.7323, 'city'),
    # --- Moving line 2024–25 ---
    'chasiv_yar':    ('チャシブヤール', 'Часів Яр', 'Chasiv Yar', 'Donetsk', 48.5874, 37.8373, 'town'),
    'toretsk':       ('トレツク', 'Торецьк', 'Toretsk', 'Donetsk', 48.3970, 37.8501, 'city'),
    'pokrovsk':      ('ポクロウシク', 'Покровськ', 'Pokrovsk', 'Donetsk', 48.2771, 37.1772, 'city'),
    'sudzha':        ('スジャ（クルスク州）', 'Суджа', 'Sudzha (Kursk)', 'Kursk', 51.1906, 35.2710, 'town'),
    'kupyansk':      ('クピャンスク', "Куп'янськ", 'Kupiansk', 'Kharkiv', 49.7133, 37.6142, 'city'),
    'vuhledar':      ('ヴフレダル', 'Вугледар', 'Vuhledar', 'Donetsk', 47.7810, 37.2461, 'town'),
    'donetsk_west':  ('ドネツク州西部', 'Захід Донецької обл.', 'Western Donetsk Oblast', 'Donetsk', 48.30, 37.50, 'region'),
    # --- Black Sea / Odesa 2022– ---
    'black_sea':     ('黒海', 'Чорне море', 'Black Sea', None, 45.50, 32.00, 'region'),
    'snake_island':  ('蛇島', 'Зміїний острів', 'Snake Island', 'Odesa', 45.2548, 30.2033, 'island'),
    'odesa_port':    ('オデーサ港', 'Одеський морський порт', 'Port of Odesa', 'Odesa', 46.5346, 30.6971, 'facility'),
    'sevastopol_bsf':('黒海艦隊司令部', 'Штаб ЧФ', 'BSF Headquarters', 'Crimea', 44.6128, 33.5242, 'facility'),
    'moskva_loc':    ('巡洋艦モスクワ沈没地点', 'Москва (затонула)', 'Moskva sinking site', None, 45.10, 30.90, 'point'),
    # --- West Ukraine 2022– ---
    'west_region':   ('ウクライナ西部', 'Захід України', 'Western Ukraine', None, 49.50, 24.50, 'region'),
    'vinnytsia_city':('ヴィンニツィア', 'Вінниця', 'Vinnytsia', 'Vinnytsia', 49.2320, 28.4680, 'city'),
    'yavoriv':       ('ヤヴォリウ', 'Яворів', 'Yavoriv', 'Lviv', 49.9456, 23.3886, 'town'),
    'stryi':         ('ストリー', 'Стрий', 'Stryi', 'Lviv', 49.2559, 23.8531, 'city'),
    'drohobych':     ('ドロホビチ', 'Дрогобич', 'Drohobych', 'Lviv', 49.3514, 23.5062, 'city'),
    'lutsk':         ('ルツク', 'Луцьк', 'Lutsk', 'Volyn', 50.7451, 25.3201, 'city'),
    'ternopil':      ('テルノピル', 'Тернопіль', 'Ternopil', 'Ternopil', 49.5535, 25.5948, 'city'),
    'ivano_frankivsk_city': ('イヴァノ・フランキウシク', 'Івано-Франківськ', 'Ivano-Frankivsk', 'Ivano-Frankivsk', 48.9226, 24.7111, 'city'),
    # --- Refugees / displacement 2022– ---
    'kyiv_station':  ('キーウ・パサジルスキー駅', 'Київ-Пасажирський', 'Kyiv-Pasazhyrskyi station', 'Kyiv', 50.4407, 30.4915, 'facility'),
    'lviv_station':  ('リヴィウ駅', 'Львів-Головний', 'Lviv main station', 'Lviv', 49.8395, 23.9988, 'facility'),
    'medyka':        ('メディカ国境（ポーランド）', 'Medyka', 'Medyka border (PL)', 'Podkarpackie', 49.8058, 22.9375, 'town'),
    'shehyni':       ('シェヒニ国境', 'Шегині', 'Shehyni border', 'Lviv', 49.8013, 22.9744, 'village'),
    'przemysl':      ('プシェミシル（ポーランド）', 'Przemyśl', 'Przemyśl (PL)', 'Podkarpackie', 49.7845, 22.7699, 'city'),
    'korczowa':      ('コルチョヴァ国境（ポーランド）', 'Korczowa', 'Korczowa border (PL)', 'Podkarpackie', 49.9522, 23.0798, 'village'),
    'krakovets':     ('クラコヴェツ国境', 'Краковець', 'Krakovets border', 'Lviv', 49.9621, 23.1603, 'town'),
    'dnipro_city':   ('ドニプロ市', 'Дніпро', 'Dnipro (city)', 'Dnipro', 48.4647, 35.0462, 'city'),
    'border_west':   ('ポーランド国境地帯', 'Польсько-український кордон', 'Polish-Ukrainian border', None, 49.90, 23.10, 'region'),
}

# ---------------------------------------------------------------------------
STORIES = [
    dict(code='crimea2014', ord=1,
         title='第1章 クリミア 2014',
         subtitle='戦争と呼ばれなかった侵攻',
         period_start='2014-02-18', period_end='2019-12-31',
         intro_text='2014年2月、記章のない兵士たちがクリミア半島の要所を静かに掌握した。'
                    '銃声はほとんど響かないまま、領土の帰属が変わっていく——'
                    'その不気味な数週間と、その後8年の「静かな要塞化」を、上空からたどる。'),
    dict(code='kyiv2022', ord=2,
         title='第2章 キエフ 2022',
         subtitle='持ちこたえた首都',
         period_start='2022-02-24', period_end='2022-04-03',
         intro_text='2022年2月24日未明、ウクライナへの全面侵攻が始まった。'
                    '首都キーウを狙う部隊は北から迫り、空港を奪い、装甲縦列を伸ばした。'
                    '首都は陥ちなかった。だが郊外の町には、占領の傷跡が残された。'),
    dict(code='south2022', ord=3,
         title='第3章 南部 2022–',
         subtitle='包囲',
         period_start='2022-02-24', period_end='2023-06-30',
         intro_text='2014年に掌握されたクリミアは、2022年の南部侵攻の発進拠点となった。'
                    '南部回廊が制圧され、港湾都市マリウポリは包囲される。'
                    '籠城の末に陥ちた街と、反攻で解放された街——対照的な二つの結末をたどる。'),
    dict(code='donbas2022', ord=4,
         title='第4章 東部 2022–24',
         subtitle='擦り減る街',
         period_start='2022-04-01', period_end='2024-02-29',
         intro_text='マリウポリ陥落の後、ロシア軍は東部に矛先を集中した。'
                    'ルハンシク州ではセヴェロドネツクとリシチャンスクが夏に陥ち、'
                    '9月にはハルキウ州で電撃的な反攻が起きる。だが東部の戦いは終わらない。'
                    'バフムート、アヴディーフカ——街々は、何ヶ月もかけて少しずつ瓦礫に変わっていく。'),
    dict(code='infra2022', ord=5,
         title='第5章 インフラ攻撃 2022–24',
         subtitle='電気を撃つ戦争',
         period_start='2022-10-10', period_end='2024-12-31',
         intro_text='2022年10月、戦争は前線の外側にも広がる。'
                    'ロシアはミサイルと無人機で、ウクライナの発電所と送電網を狙い始めた。'
                    '灯りが、暖房が、水道が止まる。前線から遠い街にも、戦争が届くようになった。'),
    dict(code='line2024', ord=6,
         title='第6章 動き続ける線 2024–25',
         subtitle='擦り減りはまだ続く',
         period_start='2024-02-17', period_end='2025-12-31',
         intro_text='アヴディーフカ陥落のあとも、東部の戦線は止まらない。'
                    'チャシブヤール、ポクロウシク、トレツク——街は引き続き、少しずつ削られていく。'
                    '2024年8月、ウクライナはロシア領クルスクへ侵攻し、戦争はさらに広がる形を見せた。'),
    dict(code='blacksea2022', ord=7,
         title='第7章 黒海 2022–',
         subtitle='海の戦線',
         period_start='2022-02-24', period_end='2025-12-31',
         intro_text='陸の戦線とは別に、黒海とアゾフ海でも戦争は続いた。'
                    '蛇島の小さな駐屯地、撃沈された旗艦、オデーサ港の倉庫、'
                    'クリミア大橋、セヴァストポリの司令部——'
                    '海と港をめぐる出来事を追う。'),
    dict(code='west2022', ord=8,
         title='第8章 西部 2022–',
         subtitle='届く線',
         period_start='2022-03-13', period_end='2024-12-31',
         intro_text='前線から遠い西部にも、ミサイルは届いた。'
                    'リヴィウ、ヤヴォリウ、ヴィンニツィア、ストリー——'
                    '安全だと信じられていた街々に、戦争は何度もやってきた。'),
    dict(code='refugees2022', ord=9,
         title='第9章 離れた家 2022–',
         subtitle='避難の地図',
         period_start='2022-02-24', period_end='2025-12-31',
         intro_text='侵攻が始まると、ウクライナの人々は西へ、国外へと動き始めた。'
                    '駅、国境、受け入れの街。'
                    '統計の中の「ピーク800万人」が、実際にどの線を歩いていったか、'
                    '地図上で追う。'),
]

# scene tuple: (ord, scene_type, title, date_label, lat, lon, zoom, duration_ms, media_kind, place_key)
SCENES = {
 'crimea2014': [
  (1,  'establishing',  'マイダンの最終局面',          '2014-02-18〜22', 50.4500, 30.5236,  6, 12000, 'wide',         'kyiv_maidan'),
  (2,  'establishing',  '半島の前夜',                  '2014-02-23〜26', 45.3000, 34.4000,  7, 12000, 'wide',         'crimea_pen'),
  (3,  'event_beat',    '議会前の対峙',                '2014-02-26',     44.9516, 34.1009, 15, 14000, 'event',        'simferopol_rada'),
  (4,  'location_dive', '記章なき占拠',                '2014-02-27 未明', 44.9516, 34.1009, 16, 22000, 'time_machine', 'simferopol_rada'),
  (5,  'location_dive', '空港と空軍基地',              '2014-02-28',     44.6867, 33.5670, 15, 22000, 'time_machine', 'belbek'),
  (6,  'location_dive', '駐屯地の包囲',                '2014-03-02〜',   44.8451, 34.3161, 16, 20000, 'time_machine', 'perevalne'),
  (7,  'frontline_move','半島の遮断',                  '2014-03-01〜15', 46.0500, 34.0000,  9, 16000, 'frontline',    'perekop'),
  (8,  'event_beat',    '住民投票',                    '2014-03-16',     44.9521, 34.1024, 13, 14000, 'event',        'simferopol'),
  (9,  'event_beat',    '併合条約の署名',              '2014-03-18',     44.9521, 34.1024, 13, 12000, 'event',        'simferopol'),
  (10, 'location_dive', '最後の撤収',                  '2014-03-19〜年末',44.6867, 33.5670, 15, 20000, 'time_machine', 'belbek'),
  (11, 'before_after',  '静かな要塞化',                '2014 → 2022',    45.3837, 33.1170, 15, 18000, 'before_after', 'novoozerne'),
  (12, 'before_after',  '海峡に橋が架かる',            '2015 → 2019',    45.2786, 36.5393, 13, 18000, 'before_after', 'kerch_bridge'),
  (13, 'epilogue',      'ここから矢印が伸びる',        '—',              44.5000, 34.2000,  7, 11000, 'wide',         'crimea_south'),
 ],
 'kyiv2022': [
  (1,  'establishing',  '04:00、全面侵攻',             '2022-02-24',     49.0000, 31.5000,  6, 13000, 'wide',         'ukraine'),
  (2,  'establishing',  '北からの進軍',                '2022-02-24 朝',  51.1000, 30.0500,  9, 12000, 'wide',         'kyiv_north'),
  (3,  'location_dive', 'アントノフ空港強襲',          '2022-02-24 午前', 50.6048, 30.1909, 15, 22000, 'time_machine', 'hostomel_apt'),
  (4,  'event_beat',    'ムリーヤの最期',              '2022-02-24〜25', 50.6048, 30.1909, 16, 14000, 'event',        'hostomel_apt'),
  (5,  'frontline_move','64キロの縦列',                '2022-02-25〜03-10',50.7000, 30.0000, 9, 16000, 'frontline',    'ivankiv'),
  (6,  'location_dive', 'ブチャへ',                    '2022-02-27〜',   50.5503, 30.2107, 15, 20000, 'time_machine', 'bucha'),
  (7,  'event_beat',    'イルピン橋を落とす',          '2022-03 初旬',   50.5667, 30.2456, 16, 14000, 'event',        'irpin_bridge'),
  (8,  'location_dive', '砲撃下のイルピン',            '2022-03 上旬',   50.5207, 30.2449, 14, 20000, 'time_machine', 'irpin'),
  (9,  'before_after',  'ボロジャンカの集合住宅',      '2022-02 → 04',   50.6438, 29.9278, 16, 18000, 'before_after', 'borodyanka'),
  (10, 'before_after',  'ホストメルの住宅地',          '2022-02 → 04',   50.5658, 30.1981, 15, 18000, 'before_after', 'hostomel'),
  (11, 'frontline_move','撤退と解放',                  '2022-03-29〜04-03',50.7000, 30.1000, 9, 16000, 'frontline',    'kyiv_oblast'),
  (12, 'event_beat',    '解放後のブチャ',              '2022-04-01〜03', 50.5503, 30.2107, 14, 15000, 'event',        'bucha'),
  (13, 'epilogue',      '首都は陥ちなかった',          '—',              50.4501, 30.5234, 10, 11000, 'wide',         'kyiv'),
 ],
 'south2022': [
  (1,  'establishing',  '南部への進軍',                '2022-02-24',     46.5000, 34.8000,  7, 12000, 'wide',         'south_pen'),
  (2,  'frontline_move','南部回廊の制圧',              '2022-02-24〜03-02',46.7000, 34.0000, 8, 16000, 'frontline',    'kherson'),
  (3,  'location_dive', '原発の占拠',                  '2022-03-04',     47.5126, 34.5895, 15, 20000, 'time_machine', 'zaporizhzhia_npp'),
  (4,  'establishing',  '包囲の始まり',                '2022-02-25〜',   47.0958, 37.5500, 12, 12000, 'wide',         'mariupol'),
  (5,  'location_dive', '途絶した街',                  '2022-03-02〜',   47.0958, 37.5500, 14, 22000, 'time_machine', 'mariupol'),
  (6,  'event_beat',    '産科病院への空爆',            '2022-03-09',     47.1009, 37.5520, 16, 14000, 'event',        'mariupol_hosp'),
  (7,  'event_beat',    '劇場',                        '2022-03-16',     47.0958, 37.5447, 16, 16000, 'event',        'mariupol_theatre'),
  (8,  'before_after',  '市街の広域破壊',              '2022-02 → 05',   47.0958, 37.5500, 14, 18000, 'before_after', 'mariupol'),
  (9,  'location_dive', '最後の拠点',                  '2022-03〜05',    47.0883, 37.6360, 15, 20000, 'time_machine', 'azovstal'),
  (10, 'event_beat',    'アゾフスタリ、戦闘終了',      '2022-05-16〜20', 47.0883, 37.6360, 15, 14000, 'event',        'azovstal'),
  (11, 'frontline_move','ヘルソンの解放',              '2022-08〜11-11', 46.7000, 33.0000,  8, 16000, 'frontline',    'kherson_oblast'),
  (12, 'event_beat',    'カホフカ・ダム決壊',          '2023-06-06',     46.7783, 33.3700, 12, 15000, 'event',        'kakhovka_dam'),
  (13, 'epilogue',      '解放された地、占領の続く地',  '—',              46.5000, 34.8000,  7, 11000, 'wide',         'south_pen'),
 ],
 'donbas2022': [
  (1,  'establishing',  '東部へ重心が移る',            '2022-04',         49.0000, 37.5000,  7, 12000, 'wide',         'east_overview'),
  (2,  'establishing',  '砲撃下のハルキウ',            '2022-03〜',       49.9923, 36.2310, 11, 12000, 'wide',         'kharkiv'),
  (3,  'location_dive', 'ハルキウ 郊外の街',           '2022-03〜09',     49.9923, 36.2310, 13, 22000, 'time_machine', 'kharkiv'),
  (4,  'event_beat',    'ドンバスへの集中',            '2022-04-19',     48.8000, 38.4000,  9, 14000, 'event',        'east_overview'),
  (5,  'location_dive', '双子都市の陥落',              '2022-05〜07',    48.9479, 38.4936, 14, 22000, 'time_machine', 'severodonetsk'),
  (6,  'event_beat',    'リシチャンスク陥落',          '2022-07-03',     48.9173, 38.4286, 14, 14000, 'event',        'lysychansk'),
  (7,  'frontline_move','ハルキウ州の電撃反攻',        '2022-09-06〜13', 49.5000, 37.0000,  8, 16000, 'frontline',    'izyum'),
  (8,  'event_beat',    'イジューム解放',              '2022-09-10',     49.1913, 37.2784, 13, 14000, 'event',        'izyum'),
  (9,  'location_dive', 'バフムート、長い包囲',        '2022-08〜2023-05', 48.5894, 38.0021, 13, 22000, 'time_machine', 'bakhmut'),
  (10, 'before_after',  'バフムート、瓦礫の街',        '2022 → 2024',    48.5894, 38.0021, 14, 18000, 'before_after', 'bakhmut'),
  (11, 'event_beat',    'バフムート陥落',              '2023-05-20',     48.5894, 38.0021, 13, 14000, 'event',        'bakhmut'),
  (12, 'location_dive', 'アヴディーフカ、もう一つの長い陥落', '2023〜2024-02', 48.1339, 37.7467, 13, 22000, 'time_machine', 'avdiivka'),
  (13, 'epilogue',      '擦り減り続ける線',            '—',              49.0000, 37.5000,  7, 11000, 'wide',         'east_overview'),
 ],
 'infra2022': [
  (1,  'establishing',  '前線の外へ',                  '2022-10',         49.0000, 32.0000,  6, 12000, 'wide',         'ukraine'),
  (2,  'event_beat',    'キーウ、ミサイルの朝',        '2022-10-10',     50.4501, 30.5234, 11, 14000, 'event',        'kyiv'),
  (3,  'event_beat',    'シャヘド、繰り返される夜',    '2022-10-17',     50.4501, 30.5234, 11, 14000, 'event',        'kyiv'),
  (4,  'event_beat',    '全土同時停電',                '2022-11-15',     49.0000, 32.0000,  6, 14000, 'event',        'ukraine'),
  (5,  'location_dive', 'ブルシュチンTES（西部）',     '2022-冬',         49.2358, 24.6633, 15, 22000, 'time_machine', 'burshtyn_tpp'),
  (6,  'event_beat',    '第2の冬を越えて',             '2023-03',         49.0000, 32.0000,  7, 12000, 'event',        'ukraine'),
  (7,  'before_after',  'ラディジンTES',               '2022 → 2024',    48.7055, 29.2236, 15, 18000, 'before_after', 'ladyzhyn_tpp'),
  (8,  'event_beat',    'ドニプロ水力発電所 攻撃',     '2024-03-22',     47.8679, 35.0894, 13, 14000, 'event',        'dnipro_hpp'),
  (9,  'location_dive', 'ドニプロ水力発電所',          '2024',            47.8679, 35.0894, 14, 22000, 'time_machine', 'dnipro_hpp'),
  (10, 'event_beat',    'トリピリスカTES、全機停止',   '2024-04-11',     50.1006, 30.7517, 13, 14000, 'event',        'trypillia_tpp'),
  (11, 'before_after',  'トリピリスカTES、動かない発電所', '2022 → 2024', 50.1006, 30.7517, 15, 18000, 'before_after', 'trypillia_tpp'),
  (12, 'event_beat',    '第3の冬へ',                   '2024-冬',        49.0000, 32.0000,  7, 12000, 'event',        'ukraine'),
  (13, 'epilogue',      '電気が来ない夜',              '—',              50.4501, 30.5234,  8, 11000, 'wide',         'kyiv'),
 ],
 'line2024': [
  (1,  'establishing',  '線の蠕動',                    '2024 spring',     48.5000, 37.5000,  7, 12000, 'wide',         'east_overview'),
  (2,  'event_beat',    'アヴディーフカ、4か月の末',   '2024-02-17',     48.1339, 37.7467, 13, 14000, 'event',        'avdiivka'),
  (3,  'location_dive', 'チャシブヤール、次の街',      '2024 春〜',       48.5874, 37.8373, 14, 22000, 'time_machine', 'chasiv_yar'),
  (4,  'event_beat',    'クルスク侵攻',                '2024-08-06',     51.1906, 35.2710, 11, 14000, 'event',        'sudzha'),
  (5,  'location_dive', 'スジャ周辺',                  '2024-08〜',       51.1906, 35.2710, 13, 22000, 'time_machine', 'sudzha'),
  (6,  'before_after',  'ヴフレダル',                  '2022 → 2025',    47.7810, 37.2461, 14, 18000, 'before_after', 'vuhledar'),
  (7,  'event_beat',    'ヴフレダル陥落',              '2024-10-02',     47.7810, 37.2461, 13, 14000, 'event',        'vuhledar'),
  (8,  'location_dive', 'ポクロウシク方面',            '2024 秋',         48.2771, 37.1772, 12, 22000, 'time_machine', 'pokrovsk'),
  (9,  'event_beat',    'トレツク陥落',                '2024-12',         48.3970, 37.8501, 13, 14000, 'event',        'toretsk'),
  (10, 'frontline_move','ドネツク州西部の蠕動',        '2024-2025',      48.3000, 37.5000,  8, 16000, 'frontline',    'donetsk_west'),
  (11, 'event_beat',    'クルスクからの撤退',          '2025-03',         51.1906, 35.2710, 10, 14000, 'event',        'sudzha'),
  (12, 'location_dive', 'クピャンスク方面',            '2025',            49.7133, 37.6142, 13, 22000, 'time_machine', 'kupyansk'),
  (13, 'epilogue',      '止まらない線',                '—',              48.5000, 37.5000,  7, 11000, 'wide',         'east_overview'),
 ],
 'blacksea2022': [
  (1,  'establishing',  '黒海全景',                    '2022-02',         45.5000, 32.0000,  6, 12000, 'wide',         'black_sea'),
  (2,  'event_beat',    '蛇島の朝',                    '2022-02-24',     45.2548, 30.2033, 13, 14000, 'event',        'snake_island'),
  (3,  'location_dive', '蛇島、孤立した駐屯地',        '2022-02〜06',     45.2548, 30.2033, 15, 22000, 'time_machine', 'snake_island'),
  (4,  'event_beat',    '旗艦モスクワ撃沈',            '2022-04-14',     45.1000, 30.9000,  8, 14000, 'event',        'moskva_loc'),
  (5,  'event_beat',    '蛇島奪回',                    '2022-06-30',     45.2548, 30.2033, 13, 14000, 'event',        'snake_island'),
  (6,  'event_beat',    '穀物回廊の発足',              '2022-07-22',     46.5346, 30.6971, 11, 14000, 'event',        'odesa_port'),
  (7,  'location_dive', 'オデーサ港',                  '2022-23',         46.5346, 30.6971, 14, 22000, 'time_machine', 'odesa_port'),
  (8,  'event_beat',    '穀物合意の終わり',            '2023-07-17',     46.5346, 30.6971, 11, 14000, 'event',        'odesa_port'),
  (9,  'before_after',  'オデーサ港の傷跡',            '2022 → 2024',    46.5346, 30.6971, 14, 18000, 'before_after', 'odesa_port'),
  (10, 'event_beat',    'クリミア大橋への攻撃',        '2022-10 / 2023-07', 45.2786, 36.5393, 12, 14000, 'event',     'kerch_bridge'),
  (11, 'event_beat',    'セヴァストポリ司令部',        '2023-09-22',     44.6128, 33.5242, 15, 14000, 'event',        'sevastopol_bsf'),
  (12, 'frontline_move','黒海艦隊の後退',              '2023-2024',      44.8000, 33.5000,  8, 16000, 'frontline',    'crimea_pen'),
  (13, 'epilogue',      '海の今',                      '—',              45.5000, 32.0000,  6, 11000, 'wide',         'black_sea'),
 ],
 'west2022': [
  (1,  'establishing',  '西部の地図',                  '2022-03',         49.5000, 24.5000,  7, 12000, 'wide',         'west_region'),
  (2,  'event_beat',    'ヤヴォリウ訓練施設攻撃',      '2022-03-13',     49.9456, 23.3886, 13, 14000, 'event',        'yavoriv'),
  (3,  'event_beat',    'リヴィウ郊外への攻撃',        '2022-03-26',     49.8420, 24.0316, 11, 14000, 'event',        'lviv'),
  (4,  'location_dive', 'リヴィウ市街',                '2022〜2024',     49.8420, 24.0316, 13, 22000, 'time_machine', 'lviv'),
  (5,  'event_beat',    'ヴィンニツィア攻撃',          '2022-07-14',     49.2320, 28.4680, 13, 14000, 'event',        'vinnytsia_city'),
  (6,  'event_beat',    'ストリー精製施設攻撃',        '2022-08',         49.2559, 23.8531, 13, 14000, 'event',        'stryi'),
  (7,  'location_dive', 'ヴィンニツィア中心',          '2022〜2024',     49.2320, 28.4680, 14, 22000, 'time_machine', 'vinnytsia_city'),
  (8,  'event_beat',    'リヴィウ エネルギーインフラ', '2022-10〜',       49.8420, 24.0316, 12, 14000, 'event',        'lviv'),
  (9,  'event_beat',    'ルツクへの攻撃',              '2022〜2023',     50.7451, 25.3201, 12, 14000, 'event',        'lutsk'),
  (10, 'location_dive', 'ストリー／ドロホビチ',        '2022〜2024',     49.3514, 23.5062, 13, 22000, 'time_machine', 'drohobych'),
  (11, 'event_beat',    'リヴィウ住宅地攻撃 2024',     '2024-09-04',     49.8420, 24.0316, 13, 14000, 'event',        'lviv'),
  (12, 'before_after',  'リヴィウ住宅地区',            '2022 → 2024',    49.8420, 24.0316, 15, 18000, 'before_after', 'lviv'),
  (13, 'epilogue',      '線でない所まで線は伸びる',    '—',              49.5000, 24.5000,  7, 11000, 'wide',         'west_region'),
 ],
 'refugees2022': [
  (1,  'establishing',  '家を離れる',                  '2022-02',         49.0000, 32.0000,  6, 12000, 'wide',         'ukraine'),
  (2,  'event_beat',    '大規模避難の始まり',          '2022-02-24',     50.4501, 30.5234,  9, 14000, 'event',        'kyiv'),
  (3,  'location_dive', 'キーウの駅',                  '2022-02〜03',     50.4407, 30.4915, 15, 22000, 'time_machine', 'kyiv_station'),
  (4,  'event_beat',    '西への流れ',                  '2022-03',         49.5000, 28.0000,  7, 14000, 'event',        'ukraine'),
  (5,  'location_dive', 'リヴィウの駅',                '2022-03〜',       49.8395, 23.9988, 15, 22000, 'time_machine', 'lviv_station'),
  (6,  'event_beat',    '国境を越える',                '2022-03',         49.8058, 22.9375, 11, 14000, 'event',        'medyka'),
  (7,  'location_dive', 'メディカ／シェヒニ国境',      '2022-03〜',       49.8035, 22.9559, 14, 22000, 'time_machine', 'medyka'),
  (8,  'event_beat',    'プシェミシル到着',            '2022-03',         49.7845, 22.7699, 12, 14000, 'event',        'przemysl'),
  (9,  'event_beat',    'コルチョヴァ／クラコヴェツ',  '2022-03〜',       49.9572, 23.1190, 12, 14000, 'event',        'korczowa'),
  (10, 'event_beat',    'IDP のピーク',                '2022-04',         48.4647, 35.0462,  8, 14000, 'event',        'dnipro_city'),
  (11, 'event_beat',    '民間人被害の記録',            '2022-2024',       49.0000, 32.0000,  6, 14000, 'event',        'ukraine'),
  (12, 'event_beat',    '帰還と滞在',                  '2023-2024',       49.0000, 32.0000,  6, 14000, 'event',        'ukraine'),
  (13, 'epilogue',      '離れた家、戻る家',            '—',              49.0000, 32.0000,  6, 11000, 'wide',         'ukraine'),
 ],
}


def main():
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.executescript(SCHEMA)

    # seed source note
    cur.execute("""INSERT INTO source(kind, title, publisher, confidence_tier)
                   VALUES('seed_note','phase1 scene skeleton','U project','corroborated')""")

    # places
    place_id = {}
    for key, (ja, uk, en, oblast, lat, lon, kind) in PLACES.items():
        cur.execute("""INSERT INTO place(key, name_ja, name_uk, name_en, oblast, lat, lon, kind)
                       VALUES(?,?,?,?,?,?,?,?)""", (key, ja, uk, en, oblast, lat, lon, kind))
        place_id[key] = cur.lastrowid

    # stories + scenes
    for s in STORIES:
        cur.execute("""INSERT INTO story(code, ord, title, subtitle, period_start, period_end, intro_text)
                       VALUES(?,?,?,?,?,?,?)""",
                    (s['code'], s['ord'], s['title'], s['subtitle'],
                     s['period_start'], s['period_end'], s['intro_text']))
        sid = cur.lastrowid
        for (ordn, stype, title, datelbl, lat, lon, zoom, dur, media, pkey) in SCENES[s['code']]:
            cur.execute("""INSERT INTO scene(story_id, ord, scene_type, title, date_label,
                              focus_lat, focus_lon, focus_zoom, duration_ms, media_kind, place_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (sid, ordn, stype, title, datelbl, lat, lon, zoom, dur, media,
                         place_id.get(pkey)))

    con.commit()

    # report
    print(f"[phase1] {DB}")
    for code, n in cur.execute("""SELECT s.code, COUNT(sc.id) FROM story s
                                  LEFT JOIN scene sc ON sc.story_id=s.id
                                  GROUP BY s.id ORDER BY s.ord"""):
        print(f"  {code:12s}: {n} scenes")
    for name, q in [('places', 'SELECT COUNT(*) FROM place'),
                    ('stories', 'SELECT COUNT(*) FROM story'),
                    ('scenes', 'SELECT COUNT(*) FROM scene')]:
        print(f"  {name:12s}: {cur.execute(q).fetchone()[0]}")
    print("  scene_type breakdown:")
    for st, n in cur.execute("SELECT scene_type, COUNT(*) FROM scene GROUP BY scene_type ORDER BY 2 DESC"):
        print(f"    {st:16s}: {n}")
    con.close()


if __name__ == '__main__':
    main()

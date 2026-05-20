"""Phase 6: per-scene incidents + verified before/after satellite imagery.

Each incident is an area/landmark anchor (NOT a pinpoint building) framed at a
wide zoom (z13-14) so the affected district is reliably inside the tile even with
modest coordinate error. For each incident the script downloads the actual tile
pixels across many Esri Wayback releases, measures a colour-shift-robust
structural difference, and picks the release that genuinely changed most — so the
dashboard's before/after swipe shows real change, not a re-tinted copy.

Network: Wayback config + tile downloads (several minutes). Owns the `incident`
table. Run after phase1_schema.py.
"""
import sqlite3, urllib.request, json, os, datetime, sys, time, math

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'uwar.db')
CONFIG_URL = 'https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json'
UA = 'uwar-incidents/0.3'

# Mean structural difference (colour-normalised, ~0-80 scale) above which a
# before/after pair counts as a real visible change.
CHANGE_THRESHOLD = 20.0
AFTER_SAMPLES = 0   # 0 = evaluate every post-event release (no sampling)

# (story_code, scene_ord, title, kind, lat, lon, zoom, before_ym, after_ym, blurb, focus_note)
#   coordinates are area/landmark anchors; zoom kept wide so the district fits.
INCIDENTS = [
 # ---------------- 第1章 クリミア 2014 ----------------
 ('crimea2014', 2, 'セヴァストポリ軍港', 'facility', 44.6090, 33.5230, 13,
  '2014-04', '2021-09',
  'ロシア黒海艦隊が協定に基づき駐留していた軍港。併合後、ロシア海軍の主要拠点となった。',
  '湾内の艦艇の係留と港湾施設の使われ方の変化。'),
 ('crimea2014', 4, 'クリミア最高会議（議事堂）', 'facility', 44.9520, 34.1010, 15,
  '2014-04', '2020-09',
  '2014年2月27日未明、記章のない武装集団が占拠し、ロシア国旗を掲げた議会庁舎。',
  '建物の外観はほぼ不変。破壊を伴わずに統治機構が掌握された場所。'),
 ('crimea2014', 5, 'ベルベク空軍基地', 'facility', 44.6896, 33.5719, 14,
  '2014-04', '2022-07',
  '併合後、駐機場と関連施設が拡張された軍用飛行場。',
  '駐機場の舗装や建物の増加。空き地が埋まっていく。'),
 ('crimea2014', 5, 'シンフェロポリ国際空港', 'facility', 45.0145, 33.9753, 14,
  '2014-04', '2021-09',
  '2018年に新ターミナルが開業し、規模が大きく変わった空港。',
  '滑走路脇に巨大なターミナル新棟が出現している。'),
 ('crimea2014', 6, 'ペレヴァリネ駐屯地', 'facility', 44.8451, 34.3161, 14,
  '2014-04', '2022-07',
  '2014年3月に包囲されたウクライナ軍駐屯地。その後ロシア軍の拠点となった。',
  '駐屯地の車両・構造物の増加。'),
 ('crimea2014', 8, 'シンフェロポリ 中心市街', 'street', 44.9505, 34.1005, 14,
  '2014-04', '2021-09',
  '住民投票の前後、集会が開かれた州都の中心市街。',
  '街区の構成。集会の舞台となった都市の中心。'),
 ('crimea2014', 10, 'ベルベク空軍基地（西側）', 'facility', 44.6896, 33.5640, 14,
  '2014-04', '2022-07',
  'ウクライナ軍機が地上で封じられた飛行場。撤収後、配置が変わっていった。',
  '駐機エリアと格納庫まわりの変化。'),
 ('crimea2014', 11, 'ドンゾラフ湖 海軍基地', 'facility', 45.3837, 33.1170, 14,
  '2014-04', '2022-07',
  '内海ドンゾラフに面した海軍拠点。8年のあいだに施設が増設された。',
  '係留施設と支援建屋の増設。要塞化のひとこま。'),
 ('crimea2014', 12, 'ケルチ海峡大橋（クリミア側）', 'infrastructure', 45.3360, 36.5030, 13,
  '2015-09', '2020-09',
  '2016〜2018年に架けられた橋のクリミア側。',
  '海上に道路と鉄道の桁が出現している。'),
 ('crimea2014', 12, 'ケルチ海峡大橋（タマン側）', 'infrastructure', 45.2730, 36.6650, 13,
  '2015-09', '2020-09',
  'ロシア本土タマン半島側の接続部。半島が本土と物理的につながった。',
  '本土側の取り付け部と道路網の建設。'),

 # ---------------- 第2章 キエフ 2022 ----------------
 ('kyiv2022', 2, 'イヴァンキフ', 'street', 50.9389, 29.8919, 14,
  '2021-06', '2022-05',
  'ベラルーシ国境からキーウへ向かう進軍路上の町。装甲縦列が通過した。',
  '町と幹線道路の様子。進軍路の通過点。'),
 ('kyiv2022', 3, 'アントノフ空港（ホストメル飛行場）', 'facility', 50.6035, 30.1968, 14,
  '2021-06', '2022-05',
  '侵攻初日に空挺強襲を受けた飛行場。滑走路は戦闘で使用不能になった。',
  '滑走路と駐機エリアの損傷。'),
 ('kyiv2022', 3, 'アントノフ空港 格納庫エリア', 'facility', 50.6047, 30.1900, 15,
  '2021-06', '2022-05',
  '世界最大の輸送機An-225「ムリーヤ」が置かれていた格納庫の区域。機体ごと破壊された。',
  '格納庫の屋根の崩落。'),
 ('kyiv2022', 6, 'ブチャ 市街', 'street', 50.5447, 30.2147, 14,
  '2021-06', '2022-05',
  'ロシア軍に約1か月占領されたキーウ郊外の町。解放後、被害の記録が行われた。',
  '街区の建物と通りの変化。'),
 ('kyiv2022', 7, 'イルピン ロマニフカ橋', 'infrastructure', 50.5641, 30.2456, 15,
  '2021-06', '2022-05',
  'ウクライナ側が爆破した橋。落とされた橋桁の下を市民が避難した。',
  '橋桁が落とされ、川が渡れなくなっている。'),
 ('kyiv2022', 8, 'イルピン 市街', 'building', 50.5216, 30.2506, 14,
  '2021-06', '2022-05',
  '砲撃と市街戦にさらされた、キーウ防衛の最前線の町。',
  '建物の焼損と屋根の損傷。'),
 ('kyiv2022', 9, 'ボロジャンカ 中心部', 'building', 50.6420, 29.9344, 14,
  '2021-06', '2022-05',
  '中心部の集合住宅が空爆を受け、建物が崩落した町。被害の象徴となった。',
  '中心市街の建物の崩落と焼け跡。'),
 ('kyiv2022', 9, 'ボロジャンカ 中心部（北側）', 'building', 50.6452, 29.9360, 14,
  '2021-06', '2022-05',
  '中心部に隣接する街区。空爆と火災の跡が残った。',
  '街区の焼け跡と崩れた屋根。'),
 ('kyiv2022', 10, 'ホストメル 市街', 'building', 50.5670, 30.2010, 14,
  '2021-06', '2022-05',
  '空港の町ホストメルの市街。占領と戦闘の後、焼けた建物が残った。',
  '住宅の焼損と破壊の広がり。'),
 ('kyiv2022', 12, 'ブチャ 鉄道駅周辺', 'facility', 50.5510, 30.2117, 15,
  '2021-06', '2022-05',
  '避難と占領の舞台となった鉄道駅の周辺。',
  '駅前の建物と街区の変化。'),

 # ---------------- 第3章 南部 2022– ----------------
 ('south2022', 2, 'ヘルソン 中心部', 'facility', 46.6425, 32.6155, 14,
  '2021-06', '2022-12',
  '2022年3月に占領された州都の中心部。同年11月に解放された。',
  '占領下に置かれた州都の街区。'),
 ('south2022', 3, 'ザポリージャ原子力発電所', 'facility', 47.5089, 34.5858, 14,
  '2021-06', '2023-06',
  '欧州最大の原発。2022年3月、軍の管理下に置かれた。',
  '構内の建物・車両配置の変化。'),
 ('south2022', 4, 'マリウポリ 市街全景', 'building', 47.0958, 37.5430, 13,
  '2021-06', '2023-02',
  '包囲が始まる前は人口40万規模の港湾工業都市だったマリウポリ。',
  '市街全体の広がりと、包囲後の変化。'),
 ('south2022', 5, 'マリウポリ 中心市街', 'building', 47.0958, 37.5430, 14,
  '2021-06', '2023-02',
  '包囲下で電気・水・暖房を断たれた市の中心市街。',
  '建物の屋根が広範に黒く焼け抜けている。'),
 ('south2022', 5, 'マリウポリ 港湾地区', 'facility', 47.0838, 37.5520, 14,
  '2021-06', '2023-02',
  'アゾフ海に面した港湾。工業都市マリウポリの中核施設。',
  '港湾施設と周辺の変化。'),
 ('south2022', 6, 'マリウポリ 病院周辺', 'building', 47.1010, 37.5470, 14,
  '2021-06', '2023-02',
  '2022年3月9日、産科・小児科病院が空爆を受けた区域。',
  '病院を含む街区の損壊。'),
 ('south2022', 7, 'マリウポリ ドラマ劇場周辺', 'building', 47.0961, 37.5447, 15,
  '2021-06', '2023-02',
  '数百人の避難所となっていた劇場の区域。3月16日の空爆で中央部分が崩落した。',
  '劇場とその周辺の建物の損壊。'),
 ('south2022', 8, 'マリウポリ 住宅地区（中央）', 'building', 47.1010, 37.5380, 14,
  '2021-06', '2023-02',
  '包囲の前後で建物の多くが焼け、崩れた住宅地区。',
  '街区全体で屋根が黒く焼け抜けている。'),
 ('south2022', 8, 'マリウポリ 住宅地区（東部）', 'building', 47.1120, 37.5760, 14,
  '2021-06', '2023-02',
  '市の東側に広がる住宅地区。包囲戦の被害が及んだ。',
  '広範囲にわたる建物の被害。'),
 ('south2022', 9, 'アゾフスタリ 製鉄所', 'facility', 47.0883, 37.6360, 13,
  '2021-06', '2023-02',
  '市内最後の抵抗拠点となった、広大な敷地を持つ製鉄所。',
  '工場群の損壊の広がり。'),
 ('south2022', 10, 'アゾフスタリ 製鉄所（東側）', 'facility', 47.0900, 37.6470, 14,
  '2021-06', '2023-02',
  '製鉄所の東側の建屋群。長期の戦闘で大きく損壊した。',
  '巨大な工場建屋の損壊。'),
 ('south2022', 11, 'ヘルソン 解放された市街', 'street', 46.6380, 32.6090, 14,
  '2021-06', '2023-06',
  '2022年11月11日、約8か月半ぶりに解放された市の中心部。',
  '占領と解放を経た街の様子。'),
 ('south2022', 12, 'カホフカ・ダム', 'infrastructure', 46.7783, 33.3700, 14,
  '2023-04', '2024-02',
  '2023年6月6日に決壊したダムと水力発電所。下流の広い範囲が浸水した。',
  'ダム本体の決壊と、貯水池の水位の変化。'),

 # ---------------- 第4章 東部 2022–24 ----------------
 ('donbas2022', 3, 'ハルキウ サルティウカ', 'building', 50.0420, 36.3050, 14,
  '2021-06', '2023-03',
  'ハルキウ北部の大規模集合住宅地区。近距離からの砲撃にさらされた。',
  '集合住宅の屋根の損傷と、焼け抜けた建物。'),
 ('donbas2022', 5, 'セヴェロドネツク 市中心部', 'building', 48.9479, 38.4936, 14,
  '2021-06', '2023-06',
  '5〜6月の長期の砲撃と市街戦で大きく損壊した、ルハンシク州工業都市の中心。',
  '建物の屋根の崩落と街区の被害。'),
 ('donbas2022', 6, 'リシチャンスク 市中心部', 'building', 48.9173, 38.4286, 14,
  '2021-06', '2023-06',
  'シヴェルスキー・ドネツ川対岸の双子都市。7月初頭に陥落した。',
  '街区の屋根と建物の損壊。'),
 ('donbas2022', 8, 'イジューム 市街', 'building', 49.1913, 37.2784, 14,
  '2021-06', '2023-03',
  '2022年3月から9月まで占領されていた要衝。解放後、被害の記録が行われた。',
  '占領期間中に生じた市街の損傷。'),
 ('donbas2022', 10, 'バフムート 市街', 'building', 48.5894, 38.0021, 13,
  '2021-06', '2024-02',
  '約9か月の包囲戦の末、市街地のほぼ全域が瓦礫と化した街。',
  '市街全体の建物の崩壊。マリウポリと並ぶ広域破壊。'),
 ('donbas2022', 12, 'アヴディーフカ 市街', 'building', 48.1339, 37.7467, 13,
  '2021-06', '2024-03',
  '2023年秋からの集中攻撃で、2024年2月に陥落した街。',
  '街区全体の建物の崩壊。'),

 # ---------------- 第5章 インフラ攻撃 ----------------
 ('infra2022', 5, 'ブルシュチンTES', 'facility', 49.2358, 24.6633, 14,
  '2021-06', '2024-06',
  'ウクライナ西部の主要火力発電所。攻撃と修復が繰り返された。',
  '構内の設備配置と煙突周辺の変化。'),
 ('infra2022', 7, 'ラディジンTES', 'facility', 48.7055, 29.2236, 14,
  '2021-06', '2024-09',
  'ヴィンニツィア州の中部火力発電所。2024年に大きな損傷を受けた。',
  'ボイラー塔・建屋の損壊。'),
 ('infra2022', 9, 'ドニプロ水力発電所', 'facility', 47.8679, 35.0894, 14,
  '2021-06', '2024-09',
  'ザポリージャ市のダムと水力発電所。2024年3月の攻撃で機械室等が損傷。',
  '機械室・設備の損傷と運用の変化。'),
 ('infra2022', 11, 'トリピリスカTES', 'facility', 50.1006, 30.7517, 14,
  '2021-06', '2024-09',
  'キーウ州ウクラインカの火力発電所。2024年4月、全機停止に至る。',
  '稼働中の煙突と、動かない発電所の対比。'),

 # ---------------- 第6章 動き続ける線 ----------------
 ('line2024', 3, 'チャシブヤール 市街', 'building', 48.5874, 37.8373, 14,
  '2021-06', '2025-03',
  'バフムートの西、運河沿いの丘上の街。2024年以降の主戦場。',
  '街区の建物と運河沿いの変化。'),
 ('line2024', 5, 'スジャ 市街（クルスク州）', 'street', 51.1906, 35.2710, 14,
  '2021-06', '2024-12',
  '2024年8月以降ウクライナ軍が支配下に置いたロシア領の小さな町。',
  '町とその周辺の様子。'),
 ('line2024', 6, 'ヴフレダル 市街', 'building', 47.7810, 37.2461, 14,
  '2021-06', '2025-03',
  '2014年から長く前線に近かった街。2024年10月に陥落した。',
  '街区全体の損壊。'),
 ('line2024', 8, 'ポクロウシク 中心部', 'building', 48.2771, 37.1772, 14,
  '2021-06', '2025-06',
  '東部前線の物流拠点。2024年秋以降、ロシア軍の主目標となる。',
  '街と周辺の砲撃跡。'),
 ('line2024', 9, 'トレツク 市街', 'building', 48.3970, 37.8501, 14,
  '2021-06', '2025-03',
  'バフムートとアヴディーフカの間にある街。2024年12月に陥落。',
  '街区の損壊。'),
 ('line2024', 12, 'クピャンスク 市街', 'building', 49.7133, 37.6142, 14,
  '2021-06', '2025-06',
  '2022年9月に解放され、その後再び戦線に近づいた街。',
  '解放後の街と、再びの戦線。'),

 # ---------------- 第7章 黒海 ----------------
 ('blacksea2022', 3, '蛇島 駐屯地', 'facility', 45.2548, 30.2033, 16,
  '2021-06', '2024-06',
  '黒海北西部の小さな岩礁。占領・砲撃・奪回を経た、戦争初期の象徴的な場所。',
  '塔と建物の損壊と、施設の増減。'),
 ('blacksea2022', 7, 'オデーサ港', 'facility', 46.5346, 30.6971, 14,
  '2021-06', '2024-06',
  '黒海最大のウクライナ港湾。穀物船・コンテナの拠点。',
  '港湾の倉庫・サイロの損壊と、岸壁の様子。'),
 ('blacksea2022', 9, 'オデーサ港の傷跡', 'facility', 46.5346, 30.6971, 15,
  '2021-06', '2024-09',
  '2023年7月以降、ロシアの穀物合意離脱後の攻撃で繰り返し損傷した港湾倉庫。',
  '具体的な倉庫の崩壊と修復の痕。'),
 ('blacksea2022', 11, 'セヴァストポリ 司令部', 'building', 44.6128, 33.5242, 16,
  '2021-06', '2024-06',
  '2023年9月にミサイル着弾を受けたロシア黒海艦隊の司令部。',
  '建物の損壊と、構内の車両・配置の変化。'),
 ('blacksea2022', 10, 'ケルチ海峡大橋（攻撃の痕）', 'infrastructure', 45.2786, 36.5393, 14,
  '2021-06', '2024-09',
  '2022年10月と2023年7月の2度の攻撃で損傷した橋。修復が繰り返された。',
  '車道部分の損傷と修復の痕。'),

 # ---------------- 第8章 西部 ----------------
 ('west2022', 2, 'ヤヴォリウ訓練施設', 'facility', 49.9456, 23.3886, 14,
  '2021-06', '2023-09',
  '2022年3月13日のミサイル攻撃を受けた、ポーランド国境近くの軍事訓練施設。',
  '構内の建物・施設の損傷。'),
 ('west2022', 4, 'リヴィウ 中心市街', 'building', 49.8420, 24.0316, 14,
  '2021-06', '2024-09',
  'ユネスコ世界遺産の街、リヴィウ。攻撃と避難民流入の中心地。',
  '街区の様子と、攻撃された場所の痕。'),
 ('west2022', 7, 'ヴィンニツィア 中心部', 'building', 49.2320, 28.4680, 14,
  '2021-06', '2024-06',
  '2022年7月14日にミサイル攻撃を受けた中部の州都。',
  '市街区の様子と、攻撃地点付近。'),
 ('west2022', 10, 'ドロホビチ 石油施設', 'facility', 49.3514, 23.5062, 14,
  '2021-06', '2024-06',
  '繰り返し攻撃を受けた西部の石油精製・燃料施設。',
  '施設・タンクの損壊と火災の痕。'),
 ('west2022', 12, 'リヴィウ 住宅地区', 'building', 49.8420, 24.0316, 15,
  '2021-06', '2024-12',
  '2024年9月4日の住宅地攻撃の現場。複数の民間人犠牲者が出た。',
  '住宅地区の建物の損壊。'),

 # ---------------- 第9章 離れた家（避難の場所） ----------------
 ('refugees2022', 3, 'キーウ・パサジルスキー駅', 'facility', 50.4407, 30.4915, 16,
  '2021-06', '2024-09',
  '侵攻直後、西行きの列車を待つ人々で埋まった首都の中央駅。',
  '駅と周辺の様子。戦時の人の集まる場所。'),
 ('refugees2022', 5, 'リヴィウ駅', 'facility', 49.8395, 23.9988, 16,
  '2021-06', '2024-09',
  '東部からの避難民の主要な中継地点となったリヴィウの中央駅。',
  '駅と周辺の様子。人の流れの結節点。'),
 ('refugees2022', 7, 'メディカ・シェヒニ国境', 'facility', 49.8035, 22.9559, 14,
  '2021-06', '2024-09',
  '徒歩での越境で最も知られたポーランド-ウクライナ国境検問所。',
  '駐車場の車列、受け入れエリアの増設。'),
 ('refugees2022', 8, 'プシェミシル駅周辺', 'facility', 49.7845, 22.7699, 15,
  '2021-06', '2024-09',
  'ポーランド側の最初の主要駅。受け入れ拠点として街全体が機能した。',
  '駅と周辺の街区。受け入れ施設の変化。'),
]


def http(url, timeout=22):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=timeout).read()


def deg2tile(lat, lon, z):
    n = 1 << z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat)))
             / math.pi) / 2 * n)
    return x, y


def leaf(raw):
    return raw.replace('{level}', '{z}').replace('{row}', '{y}').replace('{col}', '{x}')


def resolved(raw, z, x, y):
    return raw.replace('{level}', str(z)).replace('{row}', str(y)).replace('{col}', str(x))


def main():
    import io
    import numpy as np
    from PIL import Image

    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("DROP TABLE IF EXISTS incident")
    cur.execute("""CREATE TABLE incident (
        id INTEGER PRIMARY KEY,
        scene_id INTEGER, ord INTEGER,
        title TEXT, kind TEXT,
        lat REAL, lon REAL, zoom INTEGER,
        blurb TEXT, focus_note TEXT,
        before_tmpl TEXT, before_date TEXT,
        after_tmpl TEXT,  after_date TEXT,
        changed INTEGER, diff_score REAL,
        source_id INTEGER)""")

    releases = []   # (date, raw_itemURL)
    try:
        print('[phase6] fetching Wayback config ...')
        cfg = json.loads(http(CONFIG_URL, 45))
        for v in cfg.values():
            ds = v['itemTitle'][-11:-1]
            try:
                d = datetime.date.fromisoformat(ds)
            except ValueError:
                continue
            releases.append((d, v['itemURL']))
        releases.sort()
        print(f'[phase6] {len(releases)} Wayback releases, '
              f'{releases[0][0]} .. {releases[-1][0]}')
    except Exception as e:
        print(f'[phase6][WARN] Wayback config unavailable ({e})', file=sys.stderr)

    img_cache = {}

    def fetch_norm(rel, z, x, y):
        """Download a tile and return a colour-normalised grayscale array.
        Per-image zero-mean / unit-std removes uniform brightness / tint / vendor
        differences, so the score reflects STRUCTURE (buildings, rubble), not
        re-grading between imagery vintages."""
        key = (rel[0], z, x, y)
        if key in img_cache:
            return img_cache[key]
        arr = None
        try:
            body = http(resolved(rel[1], z, x, y), 20)
            im = Image.open(io.BytesIO(body)).convert('L').resize((256, 256))
            g = np.asarray(im, dtype='float32')
            s = g.std()
            arr = (g - g.mean()) / (s if s > 1e-3 else 1.0)
        except Exception:
            arr = None
        img_cache[key] = arr
        time.sleep(0.04)
        return arr

    def diff(a, b):
        if a is None or b is None:
            return -1.0
        return float(np.abs(a - b).mean() * 50.0)

    def pick_before(ym, z, x, y, limit=14):
        if not releases:
            return None, None
        t = datetime.date.fromisoformat(ym + '-15')
        for rel in sorted(releases, key=lambda r: abs((r[0] - t).days))[:limit]:
            arr = fetch_norm(rel, z, x, y)
            if arr is not None:
                return rel, arr
        return None, None

    def pick_after(ym, z, x, y, before_arr):
        """Sample post-event releases, score each structurally against 'before',
        and return the EARLIEST release that already shows ~most of the maximum
        change — a clearly different frame, not a near-copy."""
        if not releases or before_arr is None:
            return None, 0.0
        t0 = datetime.date.fromisoformat(ym + '-01')
        post = sorted([r for r in releases if r[0] >= t0])
        if not post:
            return None, 0.0
        # AFTER_SAMPLES == 0 means evaluate every post-event release.
        if AFTER_SAMPLES > 0 and len(post) > AFTER_SAMPLES:
            step = (len(post) - 1) / (AFTER_SAMPLES - 1)
            idx = sorted(set(round(i * step) for i in range(AFTER_SAMPLES)))
            cand = [post[i] for i in idx]
        else:
            cand = post
        scored = []
        for rel in cand:
            s = diff(before_arr, fetch_norm(rel, z, x, y))
            if s >= 0:
                scored.append((rel, s))
        if not scored:
            return None, 0.0
        mx = max(s for _, s in scored)
        target = max(CHANGE_THRESHOLD, 0.85 * mx)
        for rel, s in scored:
            if s >= target:
                return rel, s
        best = max(scored, key=lambda r: r[1])
        return best[0], best[1]

    cur.execute("""INSERT INTO source(kind, title, publisher, confidence_tier)
                   VALUES('satellite',
                          'インシデント衛星画像（Esri Wayback・構造差分で実変化を確認）',
                          'Esri Wayback / Maxar Open Data','corroborated')""")
    src_id = cur.lastrowid

    inserted, unmatched = 0, []
    changed_n, weak_n, noimg_n = 0, 0, 0
    by_scene = {}
    total = len(INCIDENTS)
    for idx, (code, scene_ord, title, kind, lat, lon, z,
              bym, aym, blurb, note) in enumerate(INCIDENTS, 1):
        row = cur.execute("""SELECT sc.id FROM scene sc JOIN story st ON st.id=sc.story_id
                             WHERE st.code=? AND sc.ord=?""", (code, scene_ord)).fetchone()
        if not row:
            unmatched.append(f"{code}#{scene_ord}")
            continue
        scene_id = row[0]
        ordn = by_scene.get(scene_id, 0) + 1
        by_scene[scene_id] = ordn

        b_tmpl = b_date = a_tmpl = a_date = None
        changed, score = 0, 0.0
        if releases:
            x, y = deg2tile(lat, lon, z)
            rel_b, arr_b = pick_before(bym, z, x, y)
            rel_a, score = pick_after(aym, z, x, y, arr_b)
            changed = 1 if score >= CHANGE_THRESHOLD else 0
            if rel_b:
                b_tmpl, b_date = leaf(rel_b[1]), rel_b[0].isoformat()
            if rel_a:
                a_tmpl, a_date = leaf(rel_a[1]), rel_a[0].isoformat()
        if b_tmpl and a_tmpl:
            changed_n += changed
            weak_n += (0 if changed else 1)
        else:
            noimg_n += 1
        flag = 'CHANGED' if changed else ('weak' if (b_tmpl and a_tmpl) else 'no imagery')
        print(f'  [{idx:2d}/{total}] {code:11s}#{scene_ord:<2d} {title[:20]:20s} '
              f'z{z} {b_date} -> {a_date}  diff={score:5.1f}  [{flag}]')

        cur.execute("""INSERT INTO incident
            (scene_id, ord, title, kind, lat, lon, zoom, blurb, focus_note,
             before_tmpl, before_date, after_tmpl, after_date,
             changed, diff_score, source_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (scene_id, ordn, title, kind, lat, lon, z, blurb, note,
             b_tmpl, b_date, a_tmpl, a_date, changed, round(score, 1), src_id))
        inserted += 1

    con.commit()
    print(f"[phase6] incidents inserted: {inserted}")
    print(f"[phase6]   clear change (diff>={CHANGE_THRESHOLD}) : {changed_n}")
    print(f"[phase6]   weak / no visible change      : {weak_n}")
    print(f"[phase6]   no imagery                    : {noimg_n}")
    if unmatched:
        print(f"[phase6][WARN] unmatched scenes: {unmatched}")
    con.close()


if __name__ == '__main__':
    main()

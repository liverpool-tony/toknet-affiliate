#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
追加トレンド収集モジュール
mstdn.jp の他のソースからのトレンドを補完する

- はてなブックマーク (テック系人気エントリー)
- ITmedia NEWS RSS
- Engadget 日本版 RSS
- 価格.com 新着・人気 (スクレイピング)

標準ライブラリのみで動作（pip install 不要）
"""

import subprocess, json, re, sys, time, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from collections import Counter
import xml.etree.ElementTree as ET

JST = timezone(timedelta(hours=9))
SCRIPT_DIR = Path(__file__).parent
DATA_DIR = SCRIPT_DIR / 'data'
TREND_CACHE_FILE = DATA_DIR / 'multi_trend_cache.json'

# 商品関連キーワード（スコアリング用）
PRODUCT_KEYWORDS = [
    'ノートPC', 'パソコン', 'PC', 'カメラ', 'レンズ', 'ヘッドホン', 'イヤホン',
    'スマホ', 'iPhone', 'Android', 'タブレット', 'iPad', 'Apple',
    'Nintendo', 'Switch', 'PS5', 'PlayStation', 'Xbox', 'ゲーム',
    '家電', '洗濯機', '冷蔵庫', '掃除機', 'ダイソン',
    'モニター', 'ディスプレイ', '4K', 'SSD', 'メモリ', 'グラボ',
    'レビュー', 'おすすめ', 'ランキング', '比較',
    'セール', '割引', '安い', '激安', 'お買い得',
    'laptop', 'notebook', 'camera', 'headphone', 'earphone',
    'smartphone', 'tablet', 'monitor', 'display', 'gaming',
    # 'deal', 'sale' removed — meta-words, not product names
    # 追加: 多様な商品キーワード
    'MacBook', 'iMac', 'MacStudio', 'MacPro', 'AirPods', 'AppleWatch', 'Watch',
    'Sony', 'Panasonic', 'Sharp', '東芝', 'Hitachi', 'Canon', 'Nikon', 'Fujifilm',
    'Olympus', 'SIGMA', 'TAMRON', 'Bose', 'Sennheiser', 'AudioTechnica', 'JBL',
    'Polaroid', 'ポラロイド', 'インスタントカメラ', 'インスタント', 'フィルムカメラ',
    'Razer', 'Logitech', 'Corsair', 'SteelSeries',
    'Kindle', 'FireTV', 'Chromecast', 'RaspberryPi',
    'ドローン', 'DJI', 'Oculus', 'MetaQuest',
    '電動', '充電', 'バッテリー', 'ワイヤレス', 'Bluetooth',
    '新作', '発売', '予約', '限定', 'プレオーダー',
    'Claude', 'GPT', 'Gemini', 'AI',
    'iPad', 'iPod', 'AirTag', 'HomePod', 'AppleTV',
    '買取', '下取り', 'リセール', '中古', '整備品',
    '価格', '最安値', '価格比較', 'クチコミ',
    'ポラロイド', 'Polaroid', 'インスタント',
    'Roku', 'roku', 'FireTV', 'FireStick', 'Chromecast', 'AppleTV', 'Apple TV',
    'Spotify', 'YouTube', 'Netflix', 'DisneyPlus', 'Hulu',
    'Nintendo', 'PlayStation', 'Xbox', 'SteamDeck', 'Steam',
    'キーボード', 'マウス', 'トラックパッド',
    'プリンタ', 'スキャナ', 'プロジェクター',
    'ウェアラブル', 'フィットネス', '健康',
    'コスメ', '美容',
    '時計', 'メガネ',
    'dyson', 'bose', 'sony', 'canon', 'nikon',
    # 追加: mstdn.jpでトレンドになりやすいソフトウェア・サービス名
    'cursor', 'starbucks', 'deltachat', 'signal', 'telegram',
    'notion', 'slack', 'discord', 'github', 'gitlab',
    'vscode', 'vim', 'neovim', 'emacs',
    'docker', 'kubernetes', 'terraform',
    'vercel', 'netlify', 'railway',
    'openai', 'anthropic', 'mistral',
    'spotify', 'applemusic', 'youtube', 'netflix',
    'tesla', 'rivian',
    'ikea', 'muji', 'uniqlo',
    'hp', 'dell', 'lenovo', 'asus',
    'samsung', 'lg', 'xiaomi',
    'intel', 'amd', 'nvidia',
    'gopro', 'insta360', 'dji',
    'kindle', 'kobo',
    'anker', 'belkin', 'ugreen',
    'logitech', 'razer', 'corsair',
    # XR / スマートグラス
    'XR', 'XREAL', 'AURA', 'スマートグラス',
]


def fetch_url(url, timeout=15):
    """curl経由でURLを取得（失敗理由を stderr に出す）"""
    try:
        result = subprocess.run(
            ['curl', '-skL', '--connect-timeout', '10', '-m', str(timeout), url],
            capture_output=True, text=True, timeout=timeout + 5
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout
        print(f"  ⚠️ fetch失敗 {url[:70]} (curl exit={result.returncode}, {len(result.stdout)}B)", file=sys.stderr)
        return None
    except subprocess.TimeoutExpired:
        print(f"  ⚠️ fetchタイムアウト {url[:70]}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  ⚠️ fetch例外 {url[:70]}: {e}", file=sys.stderr)
        return None


def fetch_rss(url):
    """RSS/Atom/RDF(RSS1.0)フィードを取得してエントリーリストを返す

    0 件の理由（接続不能・パース失敗・形式不明）を stderr に出す。
    """
    content = fetch_url(url, timeout=15)
    if not content:
        return []

    entries = []
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        print(f"  ⚠️ RSSパース失敗 {url[:70]}: {e}", file=sys.stderr)
        return []

    # RSS 2.0
    for item in root.iter('item'):
        title = item.findtext('title', '')
        link = item.findtext('link', '')
        desc = item.findtext('description', '')
        if title:
            entries.append({'title': title.strip(), 'link': link.strip(), 'description': desc.strip() if desc else ''})

    # RSS 1.0 / RDF（Impress Watch 系）: item がデフォルト名前空間付き
    if not entries:
        ns10 = {'rss': 'http://purl.org/rss/1.0/'}
        for item in root.findall('.//rss:item', ns10):
            title = item.findtext('rss:title', '', ns10)
            link = item.findtext('rss:link', '', ns10)
            desc = item.findtext('rss:description', '', ns10)
            if title:
                entries.append({'title': title.strip(), 'link': link.strip(), 'description': desc.strip() if desc else ''})

    # Atom
    if not entries:
        ns = {'atom': 'http://www.w3.org/2005/Atom'}
        for entry in root.findall('.//atom:entry', ns):
            title = entry.findtext('atom:title', '', ns)
            link_el = entry.find('atom:link', ns)
            link = link_el.get('href', '') if link_el is not None else ''
            summary = entry.findtext('atom:summary', '', ns)
            if title:
                entries.append({'title': title.strip(), 'link': link.strip(), 'description': summary.strip() if summary else ''})

    if not entries:
        print(f"  ⚠️ RSSエントリ0件（未知の形式?） {url[:70]} root=<{root.tag}>", file=sys.stderr)
    return entries


def extract_keywords(text):
    """テキストから商品関連キーワードを抽出"""
    found = []
    text_lower = text.lower()
    for kw in PRODUCT_KEYWORDS:
        if kw.lower() in text_lower:
            found.append(kw)
    return found


def scrape_hatena_tech():
    """はてなブックマック - テック系人気エントリー"""
    entries = fetch_rss('https://b.hatena.ne.jp/hotentry/it.rss')
    if not entries:
        return []

    results = []
    for entry in entries[:20]:
        title = entry['title']
        keywords = extract_keywords(title)
        if keywords:
            results.append({
                'source': 'hatena',
                'title': title,
                'url': entry.get('link', ''),
                'keywords': keywords,
                'score': len(keywords) * 10,  # キーワード数で簡易スコア
            })
    return results


def scrape_itmedia_news():
    """ITmedia NEWS RSS"""
    entries = fetch_rss('https://rss.itmedia.co.jp/rss/2.0/news_bursts.xml')
    if not entries:
        return []

    results = []
    for entry in entries[:20]:
        title = entry['title']
        keywords = extract_keywords(title)
        if keywords:
            results.append({
                'source': 'itmedia',
                'title': title,
                'url': entry.get('link', ''),
                'keywords': keywords,
                'score': len(keywords) * 10,
            })
    return results


def scrape_gizmodo_jp():
    """ギズモード・ジャパン RSS（Engadget 日本版の閉鎖に伴う代替）"""
    entries = fetch_rss('https://www.gizmodo.jp/feed/index.xml')
    if not entries:
        return []

    results = []
    for entry in entries[:20]:
        title = entry['title']
        keywords = extract_keywords(title)
        if keywords:
            results.append({
                'source': 'gizmodo',
                'title': title,
                'url': entry.get('link', ''),
                'keywords': keywords,
                'score': len(keywords) * 10,
            })
    return results


def scrape_pc_watch():
    """Impress PC Watch RSS（RSS 1.0/RDF。商品・ハードウェア系ニュース）"""
    entries = fetch_rss('https://pc.watch.impress.co.jp/data/rss/1.0/pcw/feed.rdf')
    if not entries:
        return []

    results = []
    for entry in entries[:20]:
        title = entry['title']
        keywords = extract_keywords(title)
        if keywords:
            results.append({
                'source': 'pcwatch',
                'title': title,
                'url': entry.get('link', ''),
                'keywords': keywords,
                'score': len(keywords) * 10,
            })
    return results


def _load_x_search_trends():
    """X Search トレンドをキャッシュから読み込み（形式不正は警告して無視）"""
    x_cache = DATA_DIR / 'x_search_trends.json'
    if not x_cache.exists():
        return []
    try:
        with open(x_cache) as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"  ⚠️ x_search_trends.json パース失敗 → 無視: {e}", file=sys.stderr)
        return []
    if not isinstance(data, dict) or 'items' not in data:
        keys = list(data.keys())[:5] if isinstance(data, dict) else type(data).__name__
        print(f"  ⚠️ x_search_trends.json に 'items' キーが無い（{keys}）→ 無視。"
              f" 'results'/'trends' 等は無効です", file=sys.stderr)
        return []
    items = data['items']
    if not isinstance(items, list):
        print(f"  ⚠️ x_search_trends.json の 'items' が list でない → 無視", file=sys.stderr)
        return []
    return items


def collect_multi_trends():
    """複数のソースからトレンドを収集"""
    collected = {
        'sources': {},
        'all_keywords': Counter(),
        'all_items': [],
        'errors': [],
        'collected_at': datetime.now(JST).isoformat(),
    }

    # X Search トレンドをキャッシュから読み込み
    x_search_items = _load_x_search_trends()

    sources = [
        ('hatena', scrape_hatena_tech),
        ('itmedia', scrape_itmedia_news),
        ('gizmodo', scrape_gizmodo_jp),
        ('pcwatch', scrape_pc_watch),
        ('x_search', lambda: x_search_items),
    ]

    for name, fetcher in sources:
        try:
            items = fetcher()
            collected['sources'][name] = len(items)
            collected['all_items'].extend(items)
            for item in items:
                for kw in item['keywords']:
                    collected['all_keywords'][kw] += 1
            print(f"  ✅ {name}: {len(items)} items", file=sys.stderr)
        except Exception as e:
            collected['errors'].append(f"{name}: {e}")
            print(f"  ⚠️ {name}: {e}", file=sys.stderr)

    # キーワード頻度でトップトレンドを決定
    top_keywords = collected['all_keywords'].most_common(10)
    collected['top_keywords'] = [{'keyword': k, 'count': v} for k, v in top_keywords]

    return collected


def select_trend_topic(collected, used_cache=True, exclude_tags=None):
    """収集結果から記事化するトピックを選択

    Args:
        collected: マルチソース収集結果
        used_cache: キャッシュ使用フラグ（互換性維持）
        exclude_tags: 除外するタグ名のセット（既に投稿済みタグ）
    """
    if not collected['all_items']:
        return None

    exclude = exclude_tags or set()
    # exclude をセットに統一し、小文字化して正規化
    if isinstance(exclude, (list, tuple)):
        exclude = set(exclude)
    # 小文字化して正規化（大文字小文字の不一致による除外漏れを防ぐ）
    exclude = {t.strip().lower() for t in exclude}

    # 英日対応表: 正規化用（excludeに日本語タグが含まれる場合の照合用）
    _JA_EN_MAP = {
        'ポラロイド': 'polaroid', 'インスタントカメラ': 'instantcamera',
        'インスタント': 'instant', 'フィルムカメラ': 'filmcamera',
        'ノートパソコン': 'laptop', 'パソコン': 'pc',
        'スマートフォン': 'smartphone', 'スマホ': 'smartphone',
        'タブレット': 'tablet', 'ヘッドホン': 'headphone',
        'イヤホン': 'earphone', 'スピーカー': 'speaker',
        'モニター': 'monitor', 'ディスプレイ': 'display',
        'カメラ': 'camera', 'レンズ': 'lens',
        'ゲーム機': 'gaming', 'ゲーム': 'game',
        'ドローン': 'drone', '時計': 'watch',
        'テレビ': 'tv', 'プロジェクター': 'projector',
    }
    # excludeを拡張: 英日対応の逆マッピングも追加
    exclude_expanded = set(exclude)
    for ja, en in _JA_EN_MAP.items():
        if en in exclude:
            exclude_expanded.add(ja)
        if ja in exclude:
            exclude_expanded.add(en)

    # メタタグ（商品名でない汎用ワード）— 記事の品質が大幅に低下するため除外
    META_TAGS = {
        'レビュー', 'おすすめ', '比較', 'ランキング', 'review', 'best',
        'top', 'comparison', 'vs', '選び方', 'ガイド', 'guide', 'howto',
        'how-to', 'ニュース', 'news', '話題', 'トレンド', 'trend', 'sns',
        'で話題', '徹底', '徹底レビュー', '実運用レビュー', 'インスタント',
        '価格', '最安値', '価格比較', 'クチコミ',
        # 販促メタ語（記事の主題にすると中身のないページになる）
        'セール', '割引', 'クーポン', 'お買い得', '激安', '安い', '値下げ', 'ポイント',
        'プレゼント', 'キャンペーン', '懸賞', '当選',
        # 範囲が広すぎて商品レビューにならないタグ
        'スポーツ', '子ども', 'キッズ', 'ニュース', '政治', '社会',
        'ライフスタイル', '生活', '仕事', 'ビジネス',
        # 単体「PC」は商品カテゴリとして広すぎる（ノートPC/ミニPC等は有効）
        'PC', 'pc',
        # 機能語（商品カテゴリにならない）
        '音声録音', '録音', '充電',
        # 企業名・サービス名（商品レビューにならない）
        'SpaceX', 'SBG', 'SoftBank', 'Google', 'Amazon', 'Meta', 'Apple', 'apple',
        'Microsoft', 'Tesla', 'Toyota', 'NTT', 'nvidia', 'NVIDIA',
        'intel', 'Intel', 'amd', 'AMD', 'asus', 'ASUS', 'dell', 'Dell',
        # 2026-12-06: メーカー名なのに未登録で #hp が選定された（dell/asus と同類）
        'hp', 'HP', 'lenovo', 'Lenovo',
        'Razer', 'razer',
        # 抽象的なカテゴリ名
        'インフラ', 'Home', 'IoT', 'クラウド', 'ブロックチェーン',
        'スタートアップ', '投資', 'IPO', '決算', '業績', 'オープンソース',
        'ゲーム', 'gaming', 'Gaming', 'ゲーミング',
        # 2026-12-18: #gaming が汎用スタブ記事（自己申告0件）を生成したため追加
        # ソフトウェア/サービス名（商品レビューにならない）
        'Premiere', 'DaVinci', 'Codex', 'ソフト', 'Record', 'Replay', 'ハーバード',
        # 開発者向けサービス名（商品レビューにならない）
        # 2026-10-01: PRODUCT_KEYWORDS の小文字 'github' がRSS候補を通過し #github 選定
        # （9/28恒久策調査で「サービス名=汎用語クラス」と確定。大小両ケース登録の9/24ルール適用）
        'github', 'GitHub', 'gitlab', 'GitLab',
        # 2026-12-12: PRODUCT_KEYWORDS のみ登録（L64/L77）でRSS候補を通過し、
        # #discord(1,117字)・#anker(1,540字) が根拠ゼロの汎用記事として生成された（同日noindex）。
        # チャットサービス名/ブランド名は単体では商品レビューにならないため除外（大小両ケース）
        'discord', 'Discord', 'anker', 'Anker',
        # その他
        'イベント', 'セミナー', 'カンファレンス', '展示会',
        '求人', '採用', '人事', '組織',
        # 外国地名・政治タグ
        'Algeria', 'Poland', 'Gaza', 'France', 'Germany', 'Brazil',
        'India', 'China', 'Korea', 'Russia', 'Mexico',
        # SNSプラットフォーム名
        'Twitter', 'X', 'Instagram', 'Facebook', 'YouTube', 'youtube', 'TikTok',
        'Netflix', 'netflix', 'Spotify', 'spotify', 'DisneyPlus', 'Hulu', 'SNS',
        'AppleMusic', 'applemusic', 'iTunes', 'AppleTV',
        # メディア名トークン（RSSタイトルのサイト名サフィックス「- PC Watch」由来の誤検出。
        # 2026-09-23: #Watch が最高スコア(140)で選ばれ、製品名なしの汎用記事になった）
        'Watch',
        # AI/テック企業・サービス名（商品レビューにならない）
        # Sony, Panasonic, Samsung, Nintendo は商品名として有効なので除外しない
        # ただし Google, openai, Gemini, Anthropic は企業/サービス名であり商品名でない
        # 2026-09-24: PRODUCT_KEYWORDS は小文字 'anthropic'/'mistral' を返すため
        # 大小両ケースを登録（RSS候補に #anthropic score:100 が通過した実測あり）
        'Google', 'Gemini', 'openai', 'OpenAI', 'Anthropic', 'anthropic', 'Claude', 'AI', 'Adobe', 'Creative', 'Cloud',
        'mistral', 'Mistral',
        'GPT', 'ChatGPT', 'Scheduled', 'タスク',
        # 抽象的なIT用語（商品レビューにならない）
        'Patching', 'Service', 'Coding', 'コーディング', 'プログラミング',
        'セキュリティ', '脆弱性', 'アップデート', 'Update',
        # 2026-10-15: 'Android' 追加（プラットフォーム名=非製品。10/12 'xbox'選定に続く同型。
        # 10/15 RSS候補2件は両方ともセキュリティ/脆弱性記事〈JVN楽天モバイル鍵問題・NICT注意喚起〉で
        # 製品レビュー対象なし。iPhoneと異なり実製品名として機能しない）
        'Android', 'android',
        # その他メタワード
        'AURA', 'gentechnik', 'Gentechnik',
        'ノーム・シャジーア', 'ディーン・ボール',
        # 2026-10-02: '限定' 追加（6/28・6/29に続き 10/2 も RSS候補 #限定 score80 として浮上。
        # meta-tags-history に HIGH PRIORITY 記載済みだった未適用分・発売/予約/新作と同クラス）
        '発売', '予約', '新作', '限定',
        'エッセイ',
        'デスク', 'ベッド',
        # 抽象的な機能・アプリカテゴリ（商品レビューにならない）
        'マルチタスク', 'アプリ', 'ゲーミングモード',
        # その他の抽象タグ
        'オタク', 'デジタル',
        # 2026-10-15: '4K' 追加（解像度規格=仕様語。10/15 RSS候補 #4K score100 が選択され
        # 「汎用検索URL」記事になるため。10/6 'ディスプレイ'選定と同クラス。SSD/メモリ等も同様の仕様語）
        '4K', '4k',
        # ギリシャ文字（モデル名/バージョン名）
        'Zeta',
        # 金融カテゴリ（商品レビューにならない）
        'メガバンク',
        # 非商品トピック
        'ミュトス',
        # 2026-12-24: 'ドローン' 追加。製品カテゴリではあるが CATEGORY_MAP に drone が無く
        # detect_correct_category() が laptop-pc へフォールバックし、Amazon リンクが
        # 汎用 s?k=ドローン になる。かつ 2026-09-29 の同名記事（1,141字）が既に noindex 済みで
        # 同型の汎用記事を再生産するだけになるため除外（大小+英語表記）
        'ドローン', 'drone', 'Drone',
    }

    # キーワード頻度 + ソース数の多いものを優先
    keyword_scores = {}
    for item in collected['all_items']:
        for kw in item['keywords']:
            if kw.lower() in exclude_expanded or kw in META_TAGS:
                continue  # 既に投稿済みタグまたはメタタグはスキップ
            if kw not in keyword_scores:
                keyword_scores[kw] = {'score': 0, 'items': [], 'sources': set()}
            keyword_scores[kw]['score'] += item['score']
            keyword_scores[kw]['items'].append(item)
            keyword_scores[kw]['sources'].add(item['source'])

    # ソース数でボーナス（複数ソースで上がっているトピックは優先）
    ranked = []
    for kw, data in keyword_scores.items():
        multi_source_bonus = len(data['sources']) * 20
        total = data['score'] + multi_source_bonus
        ranked.append({
            'tag': kw,
            'score': total,
            'source_count': len(data['sources']),
            'items': data['items'][:3],
            'sources': list(data['sources']),
        })

    ranked.sort(key=lambda x: (x['score'], x['source_count'], len(x['tag'])), reverse=True)

    if ranked:
        return ranked[0]

    # フォールバック: 全キーワードが除外された場合、ニュースタイトルから
    # 固有名詞（大文字始まりの英単語やカタカナ語）を抽出して新トピックを探す
    import re
    fallback_candidates = {}
    for item in collected['all_items']:
        title = item.get('title', '')
        # カタカナ語（3文字以上）を抽出
        for word in re.findall(r'[\u30a0-\u30ff]{3,}', title):
            if word not in exclude_expanded and word not in META_TAGS:
                if word not in fallback_candidates:
                    fallback_candidates[word] = {'score': 0, 'items': [], 'sources': set()}
                fallback_candidates[word]['score'] += item['score']
                fallback_candidates[word]['items'].append(item)
                fallback_candidates[word]['sources'].add(item['source'])
        # 大文字始まりの英単語（2文字以上）を抽出
        for word in re.findall(r'[A-Z][a-zA-Z]{1,}', title):
            wl = word.lower()
            if wl not in exclude_expanded and word not in META_TAGS:
                if word not in fallback_candidates:
                    fallback_candidates[word] = {'score': 0, 'items': [], 'sources': set()}
                fallback_candidates[word]['score'] += item['score']
                fallback_candidates[word]['items'].append(item)
                fallback_candidates[word]['sources'].add(item['source'])

    if fallback_candidates:
        ranked2 = []
        for kw, data in fallback_candidates.items():
            multi_source_bonus = len(data['sources']) * 20
            total = data['score'] + multi_source_bonus
            ranked2.append({
                'tag': kw,
                'score': total,
                'source_count': len(data['sources']),
                'items': data['items'][:3],
                'sources': list(data['sources']),
            })
        ranked2.sort(key=lambda x: x['score'], reverse=True)
        return ranked2[0] if ranked2 else None

    return None


def get_multi_trends(use_cache=True):
    """マルチソーストレンドを取得（キャッシュ付き）"""
    # キャッシュ確認
    if use_cache and TREND_CACHE_FILE.exists():
        try:
            with open(TREND_CACHE_FILE) as f:
                cached = json.load(f)
            cached_at = datetime.fromisoformat(cached['collected_at'])
            age_min = (datetime.now(JST) - cached_at).total_seconds() / 60
            if age_min < 60:  # 1時間以内のキャッシュは有効
                print(f"  📦 マルチトレンドキャッシュ使用 ({age_min:.0f}min old)", file=sys.stderr)
                return cached
        except (json.JSONDecodeError, KeyError):
            pass

    # 新規取得
    collected = collect_multi_trends()

    # キャッシュ保存
    DATA_DIR.mkdir(exist_ok=True)
    with open(TREND_CACHE_FILE, 'w') as f:
        json.dump(collected, f, ensure_ascii=False, indent=2)

    return collected


if __name__ == '__main__':
    print("マルチソーストレンド収集テスト", file=sys.stderr)
    result = get_multi_trends(use_cache=False)
    print(f"\nソース別: {result['sources']}", file=sys.stderr)
    print(f"キーワード別: {result['top_keywords'][:10]}", file=sys.stderr)
    topic = select_trend_topic(result)
    if topic:
        print(f"\n選択トピック: {topic['tag']} (score: {topic['score']}, sources: {topic['sources']})", file=sys.stderr)

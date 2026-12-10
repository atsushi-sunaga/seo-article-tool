"""Search ConsoleのページCSVを端末内で集計する。外部通信は行わない。"""
import argparse
import csv
import io
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

VERSION = '1.0.1'
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000
ALIASES = {
    'url': {'top pages', 'pages', 'page', 'url', '上位のページ', 'ページ'},
    'clicks': {'clicks', 'クリック数'},
    'impressions': {'impressions', '表示回数'},
    'ctr': {'ctr', 'クリック率'},
    'position': {'position', 'average position', '掲載順位', '平均掲載順位'},
}
STATUS = {'candidate': '改善候補', 'monitor': '経過観察', 'unknown': '判定不能'}


def decode_csv(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('CSVは5 MiB以下にしてください')
    for encoding in ('utf-8-sig', 'cp932'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError('CSVをUTF-8またはCP932で保存してください')


def number(value, integer=False):
    value = str(value or '').strip()
    if ',' in value and not re.fullmatch(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?',value):
        raise ValueError('桁区切りが不正です')
    value = value.replace(',', '')
    try:
        result = float(value)
    except ValueError:
        raise ValueError('数値の欠損・形式不正') from None
    if not math.isfinite(result) or result < 0 or (integer and not result.is_integer()):
        raise ValueError('数値が範囲外です')
    return int(result) if integer else result


def csv_rows(reader):
    while True:
        try: yield next(reader)
        except StopIteration: return
        except csv.Error: raise ValueError('CSVの引用符・列の形式を確認してください') from None


def parse_csv(text, ctr_unit):
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('CSVは5 MiB以下にしてください')
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True)
    try: headers = reader.fieldnames or []
    except csv.Error: raise ValueError('CSV見出しの引用符を確認してください') from None
    mapping = {}
    for key, aliases in ALIASES.items():
        matched = [h for h in headers if h and h.strip().lower() in aliases]
        if len(matched) != 1:
            raise ValueError('ページ（URL）単位のCSVが必要です。URL・クリック数・表示回数・CTR・掲載順位の5列を確認してください。比較は期間ごとに別CSVで出力します。')
        mapping[key] = matched[0]
    result = {}
    for index, raw in enumerate(csv_rows(reader), 1):
        if index > MAX_ROWS:
            raise ValueError('CSVは10000行以下にしてください')
        url = str(raw.get(mapping['url']) or '').strip()
        errors = []
        metrics = None
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password or any(ord(c) < 33 for c in url):
                errors.append('有効なhttp/httpsのページURLではありません')
        except ValueError:
            errors.append('URLの形式が不正です')
        try:
            if None in raw:
                raise ValueError('列数が一致しません')
            clicks = number(raw.get(mapping['clicks']), True)
            impressions = number(raw.get(mapping['impressions']), True)
            position = number(raw.get(mapping['position']))
            ctr_text = str(raw.get(mapping['ctr']) or '').strip()
            ctr = number(ctr_text[:-1] if ctr_text.endswith('%') else ctr_text)
            if ctr_text.endswith('%') or ctr_unit == 'percent':
                ctr /= 100
            if impressions == 0 or clicks > impressions or not 0 <= ctr <= 1 or position < 1:
                raise ValueError('表示回数0、クリック数超過、CTRまたは掲載順位の範囲外')
            # CTRの小数点以下2桁（%表記）の丸めを許容する。
            if abs(ctr - clicks / impressions) > .000100001:
                raise ValueError('CTRとクリック数÷表示回数が一致しません。CTR単位を確認してください')
            metrics = dict(clicks=clicks, impressions=impressions, ctr=ctr, position=position)
        except ValueError as error:
            errors.append(str(error))
        if url in result:
            result[url]['errors'].append('同じURLが重複しています。ページ単位で1行に集計してください')
        else:
            result[url] = {'metrics': metrics, 'errors': errors}
    if not result: raise ValueError('ページのデータ行がありません')
    return result


def analyze(current_csv, previous_csv=None, *, min_impressions=100, ctr_threshold=.02,
            ctr_unit='ratio', current_days=None, previous_days=None, same_scope=False):
    if not isinstance(min_impressions, int) or isinstance(min_impressions, bool) or min_impressions < 1:
        raise ValueError('最低表示回数は1以上の整数です')
    if not isinstance(ctr_threshold, (int, float)) or not 0 < ctr_threshold <= 1:
        raise ValueError('CTR基準は0より大きく1以下です')
    if ctr_unit not in {'ratio', 'percent'}:
        raise ValueError('CTR単位はratioまたはpercentです')
    for days in (current_days, previous_days):
        if days is not None and (not isinstance(days, int) or isinstance(days, bool) or days < 1):
            raise ValueError('期間日数は1以上の整数です')
    if not isinstance(same_scope, bool):
        raise ValueError('集計条件の確認は真偽値です')
    current = parse_csv(current_csv, ctr_unit)
    previous = parse_csv(previous_csv, ctr_unit) if previous_csv is not None else {}
    rows = []
    for url in current.keys() | previous.keys():
        now = current.get(url)
        old = previous.get(url)
        metrics = now['metrics'] if now else None
        errors = list(now['errors']) if now else ['当期CSVにURLがありません。欠落をゼロとは扱いません']
        notes = []
        if metrics and metrics['impressions'] < min_impressions:
            errors.append(f"表示回数{metrics['impressions']}は最低表示回数{min_impressions}未満です")
        comparison = None
        if previous_csv is not None:
            if not same_scope or not current_days or not previous_days:
                notes.append('比較には両期間の日数と、プロパティ・検索タイプ・国・デバイス等の集計条件の一致確認が必要です')
            elif not old or not old['metrics'] or old['errors'] or errors:
                notes.append('片方の期間が欠損・不正のため比較不能です。欠落をゼロとは扱いません')
            elif old['metrics']['impressions'] < min_impressions:
                notes.append('前期の表示回数が最低表示回数未満のため比較不能です')
            else:
                prior = old['metrics']
                daily = metrics['clicks'] / current_days
                prior_daily = prior['clicks'] / previous_days
                comparison = {
                    'clicks_delta': metrics['clicks'] - prior['clicks'],
                    'impressions_delta': metrics['impressions'] - prior['impressions'],
                    'clicks_daily_change_pct': round((daily / prior_daily - 1) * 100, 4) if prior_daily else None,
                    'impressions_daily_change_pct': round((metrics['impressions'] / current_days / (prior['impressions'] / previous_days) - 1) * 100, 4),
                    'ctr_change_pp': round((metrics['ctr'] - prior['ctr']) * 100, 4),
                    'position_change': round(metrics['position'] - prior['position'], 4),
                }
        parts = None
        reasons = errors
        status = 'unknown'
        score = None
        if not errors and metrics:
            m = metrics
            # 加点の境界は表示用に丸めず、整数の比で判定する。
            decline = comparison and prior['clicks'] > 0 and 100 * m['clicks'] * previous_days <= 80 * prior['clicks'] * current_days
            parts = {'exposure': round(min(40, 10 * math.log10(m['impressions'])), 2),
                     'ctr_review': 30 if m['position'] <= 10 and m['ctr'] < ctr_threshold else 0,
                     'rank_review': 15 if 4 <= m['position'] <= 20 else 0,
                     'decline_review': 15 if decline else 0}
            score = round(sum(parts.values()), 2)
            status = 'candidate' if any(parts[k] for k in ('ctr_review', 'rank_review', 'decline_review')) else 'monitor'
            reasons = [f"表示回数{m['impressions']}・クリック数{m['clicks']}・CTR {m['ctr']*100:.2f}%・平均掲載順位{m['position']:g}"]
            if parts['ctr_review']:
                reasons.append(f'平均掲載順位10以内かつCTRが設定基準{ctr_threshold*100:g}%未満。クエリの意図とタイトル・検索結果の表示を確認')
            if parts['rank_review']:
                reasons.append('平均掲載順位4〜20。ページ別クエリを確認し、回答不足・情報の古さ・内部リンクを点検')
            if decline:
                reasons.append(f"1日あたりクリック数が前期比{comparison['clicks_daily_change_pct']:+g}%。需要・順位・CTRの変化を切り分け")
            if status == 'monitor':
                reasons.append('設定した見直し条件に該当しません。改善不要との断定ではありません')
        rows.append(dict(url=url, current=metrics, previous=old['metrics'] if old else None, comparison=comparison,
                         status=status, score=score, score_parts=parts, reasons=reasons, notes=notes))
    rows.sort(key=lambda r: ({'candidate': 0, 'monitor': 1, 'unknown': 2}[r['status']], -(r['score'] or 0), r['url']))
    return {'version': VERSION, 'rows': rows, 'summary': {k: sum(r['status'] == k for r in rows) for k in STATUS},
            'options': dict(min_impressions=min_impressions, ctr_threshold=ctr_threshold, ctr_unit=ctr_unit,
                            current_days=current_days, previous_days=previous_days, same_scope=same_scope),
            'warnings': ['サンプルは架空データです。実績や成果予測ではありません。',
                         'ページ単位のCSV内だけを比較します。Search Console画面の表の出力は最大1000行で、サイト全体を網羅しない場合があります。',
                         '出力時に欠損の「~」「-」が0へ変換される場合があり、このCSVだけでは復元できません。元の画面を確認してください。',
                         '独自スコアは確認順序の目安です。Googleの評価指標・統計的有意性・改善効果を表すものではありません。']}


def export_csv(result):
    output = io.StringIO(newline='')
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(['URL', '判定', '改善スコア', 'クリック数', '表示回数', 'CTR(%)', '平均掲載順位', 'クリック数差', '日次クリック変化(%)', 'CTR差(pp)', '順位変化(正=悪化)', '理由', '比較注記'])
    def safe(value):
        # スプレッドシートで式として実行されないよう文字列だけを保護する。
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
            return "'" + value
        return '' if value is None else value
    for row in result['rows']:
        m = row['current'] or {}
        c = row['comparison'] or {}
        writer.writerow([safe(v) for v in [row['url'], STATUS[row['status']], row['score'], m.get('clicks'), m.get('impressions'),
            round(m['ctr'] * 100, 4) if 'ctr' in m else None, m.get('position'), c.get('clicks_delta'), c.get('clicks_daily_change_pct'),
            c.get('ctr_change_pp'), c.get('position_change'), ' / '.join(row['reasons']), ' / '.join(row['notes'])]])
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description='Search ConsoleページCSVの改善候補を端末内で抽出します')
    parser.add_argument('current', type=Path)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--current-days', type=int)
    parser.add_argument('--previous-days', type=int)
    parser.add_argument('--same-scope', action='store_true')
    parser.add_argument('--ctr-unit', choices=['ratio', 'percent'], default='ratio')
    parser.add_argument('--min-impressions', type=int, default=100)
    parser.add_argument('--ctr-threshold', type=float, default=.02)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--format', choices=['csv', 'json'], default='csv')
    args = parser.parse_args()
    try:
        for source in (args.current,args.previous):
            if source and (args.output.resolve()==source.resolve() or args.output.exists() and source.exists() and args.output.samefile(source)):
                raise ValueError('出力先に入力CSVと同じファイルは指定できません')
        result = analyze(decode_csv(args.current.read_bytes()), decode_csv(args.previous.read_bytes()) if args.previous else None,
            current_days=args.current_days, previous_days=args.previous_days, same_scope=args.same_scope,
            ctr_unit=args.ctr_unit, min_impressions=args.min_impressions, ctr_threshold=args.ctr_threshold)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n' if args.format == 'json' else export_csv(result), encoding='utf-8')
        print('完了: ' + str(args.output) + ' / ' + json.dumps(result['summary'], ensure_ascii=False))
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(2, f'入力または保存先を確認してください: {error}\n')


if __name__ == '__main__':
    main()

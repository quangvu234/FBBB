"""Thống kê tác giả/nơi đăng theo kết quả AI hiện hành, không có điểm luật."""
from collections import Counter
import csv
import io
from urllib.parse import parse_qs, urlsplit
from fb_scraper.storage.files import csv_value
ANONYMOUS = {'người tham gia ẩn danh', 'anonymous participant', 'anonymous member'}
FB = 'https://www.facebook.com/'
RESERVED = {'groups', 'people', 'profile.php', 'permalink.php', 'story.php', 'photo', 'photo.php', 'photos', 'watch', 'share', 'hashtag', 'events', 'pages', 'search', 'reel', 'marketplace', 'login'}
TYPE_LABELS = {'group': 'Nhóm', 'page': 'Trang', 'profile': 'Hồ sơ/Trang', 'dataset': 'Dataset'}

def author_key(url, name=''):
    """Định danh ổn định của tác giả. Bỏ tham số theo dõi (__cft__, __tn__) vốn đổi theo mỗi lần tải trang,
    và quy link thành viên nhóm (/groups/X/user/Y/) về hồ sơ Y, để một người không bị tính thành nhiều."""
    name = (name or '').strip()
    if name.casefold() in ANONYMOUS:
        return None
    parts = urlsplit(url or '')
    if parts.netloc.endswith('facebook.com'):
        segments = [segment for segment in parts.path.split('/') if segment]
        query = parse_qs(parts.query)
        if segments[:1] in (['profile.php'], ['permalink.php']) and query.get('id'):
            return f"{FB}profile.php?id={query['id'][0]}"
        if len(segments) >= 4 and segments[0] == 'groups' and (segments[2] == 'user'):
            return f'{FB}profile.php?id={segments[3]}'
        if len(segments) >= 3 and segments[0] == 'people':
            return f'{FB}profile.php?id={segments[2]}'
        if segments and segments[0] not in RESERVED:
            return FB + segments[0]
    return f'name:{name.casefold()}' if name else None

def stats(db, *, min_posts=1, limit=200):
    from fb_scraper.web.dashboard.assessments import selected
    from fb_scraper.web.dashboard.scope import Scope
    cte, args = selected(Scope.parse({'period': ['all']}))
    cursor = db.execute(cte + """SELECT x.id,p.author,p.author_url,p.author_key,s.id,s.source_type,s.source_label,s.source_ref,
        x.ai_current,x.ai_label,json_extract(p.metadata,'$.source') FROM selected x JOIN posts p ON p.id=x.id
        JOIN sources s ON s.id=p.source_id ORDER BY p.id""", args)
    authors, places = ({}, {})

    def add(bucket, key, name, kind, url, identity, current, label, word, author):
        entry = bucket.setdefault(key, {'key': key, 'names': Counter(), 'type': kind, 'url': url, 'posts': 0, 'analyzed': 0, 'flagged': 0, 'uncertain': 0, 'legit': 0, 'post_ids': [], 'keywords': set(), 'phones': [], 'author_keys': set()})
        entry['names'][name] += 1
        entry['posts'] += 1
        entry['analyzed'] += bool(current)
        entry['flagged'] += bool(current and label == 'scam')
        entry['uncertain'] += bool(current and label == 'uncertain')
        entry['legit'] += bool(current and label == 'legit')
        entry['post_ids'].append(identity)
        if word and word.startswith('kw:'):
            entry['keywords'].add(word[3:])
        if author:
            entry['author_keys'].add(author)
    for identity, name, url, key, source_id, kind, source, ref, current, label, word in cursor:
        canonical = author_key(url, (name or '').strip())
        key = key or canonical
        if key:
            add(authors, key, name or 'Chưa rõ tác giả', 'author', url, identity, current, label, word, key)
        add(places, 'source:' + str(source_id), source, kind, ref, identity, current, label, word, key)

    def finish(bucket):
        rows = []
        for value in bucket.values():
            value['label'] = value.pop('names').most_common(1)[0][0]
            value['type_label'] = TYPE_LABELS.get(value['type'], 'Tác giả')
            value['keywords'] = sorted(value['keywords'])[:3]
            value['authors'] = len(value.pop('author_keys'))
            value['flag_rate'] = round(value['flagged'] / value['posts'], 3)
            if value['posts'] >= min_posts:
                rows.append(value)
        return sorted(rows, key=lambda row: (-row['flagged'], -row['posts']))[:limit]
    author_rows, place_rows = (finish(authors), finish(places))
    return {'authors': author_rows, 'places': place_rows, 'summary': {'authors': len(author_rows), 'places': len(place_rows), 'repeat_authors': sum((row['flagged'] >= 2 for row in author_rows)), 'repeat_places': sum((row['flagged'] >= 2 for row in place_rows))}}

def export_csv(db, kind, min_posts=1):
    rows = stats(db, min_posts=min_posts, limit=100000)['places' if kind == 'places' else 'authors']
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(['name', 'type', 'url', 'posts', 'ai_analyzed', 'ai_scam', 'ai_uncertain', 'ai_legit', 'post_ids'])
    for row in rows:
        writer.writerow([csv_value(value) for value in [row['label'], row['type'], row['url'], row['posts'], row['analyzed'], row['flagged'], row['uncertain'], row['legit'], ' '.join(map(str, row['post_ids']))]])
    return ('\ufeff' + stream.getvalue()).encode('utf-8')

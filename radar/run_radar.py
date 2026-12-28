#!/usr/bin/env python3
"""Public-source, keyword-based market radar; no model or API key required."""
import argparse
import hashlib
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / 'logs'
LIMITATION = ('Keyword rules use titles and short summaries, miss context and may misclassify; '
              'check original sources and make human judgments. RSS coverage is not exhaustive; '
              'undated items are excluded. Page changes are observations, not publication dates.')


def canonical(url):
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip('/'), '', ''))


def classify(item):
    text = (item.get('title', '') + ' ' + item.get('summary', '')).lower()
    competitor = any(x in text for x in ('calcuquote', 'circuitbyte', 'bom connector'))
    if competitor:
        return 'ACT', 'Named competitor or product mentioned; review the original for relevance.', 'Hypothesis: a competitor announcement could change positioning in active EMS evaluations.'
    words = ('shortage', 'lead time', 'tariff', 'supply disruption', 'acquisition', 'factory closure')
    hits = [w for w in words if w in text]
    if hits:
        return 'ACT', 'Potential supply-chain or market trigger: ' + ', '.join(hits), 'Hypothesis: affected EMS or OEM buyers may revisit quoting or procurement tools, creating or delaying opportunities.'
    hits = [w for w in ('electronics', 'semiconductor', 'manufacturing', 'procurement', 'supply chain', 'ems', 'component') if re.search(r'\b' + re.escape(w) + r'\b', text)]
    if hits:
        return 'WATCH', 'Related market topic: ' + ', '.join(hits), None
    return 'IGNORE', 'No configured market or competitor keywords found.', None


def timestamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            dt = parsedate_to_datetime(value)
        except (ValueError, TypeError, IndexError, OverflowError):
            return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def fetch(url, timeout=12):
    request = urllib.request.Request(url, headers={'User-Agent': 'LuminovoMarketRadar/1.0 (+public research)'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(4_000_001)


class Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []; self.hidden = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript'): self.hidden += 1
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript') and self.hidden: self.hidden -= 1
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)


def plain(value):
    parser = Text(); parser.feed(value or '')
    return ' '.join(' '.join(parser.parts).split())


def parse_feed(data, source):
    root = ET.fromstring(data)
    entries = root.findall('.//item') + root.findall('.//{http://www.w3.org/2005/Atom}entry')
    items = []
    def val(e, *names):
        for name in names:
            node = e.find(name)
            if node is not None:
                value = node.get('href') or ''.join(node.itertext())
                if value: return value.strip()
        return ''
    for e in entries:
        title = plain(val(e, 'title', '{http://www.w3.org/2005/Atom}title'))
        url = urljoin(source['url'], val(e, 'link', '{http://www.w3.org/2005/Atom}link'))
        published = val(e, 'pubDate', '{http://www.w3.org/2005/Atom}published', '{http://www.w3.org/2005/Atom}updated')
        if title and url and url != source['url']:
            items.append({'title': title, 'url': url, 'published': published, 'summary': plain(val(e, 'description', '{http://www.w3.org/2005/Atom}summary'))[:500], 'source': source['name']})
    return items


def history(logs):
    seen, pages = set(), {}
    for path in sorted(logs.glob('????-??-??.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            seen.update(canonical(i['url']) for i in data.get('items', []) if i.get('url'))
            pages.update(data.get('page_hashes', {}))
        except (ValueError, OSError, KeyError) as exc:
            raise RuntimeError(f'Cannot safely read history {path}: {exc}') from exc
    return seen, pages


def collect(sources, now, prior_pages):
    items, statuses, pages = [], [], dict(prior_pages)
    for source in sources:
        try:
            data = fetch(source['url'])
            if len(data) > 4_000_000: raise ValueError('response exceeds 4 MB')
            if source['type'] == 'rss':
                parsed = parse_feed(data, source)
                today = [i for i in parsed if (timestamp(i['published']) and timestamp(i['published']).date() == now.date() and timestamp(i['published']) <= now)]
                items.extend(today)
                statuses.append({'source': source['name'], 'status': 'ok', 'entries': len(parsed), 'today': len(today), 'undated_or_invalid': sum(timestamp(i['published']) is None for i in parsed)})
            elif source['type'] == 'page':
                text = plain(data.decode('utf-8', errors='replace'))
                if len(text) < 100: raise ValueError('page has insufficient visible text')
                digest = hashlib.sha256(text.encode()).hexdigest()
                old = prior_pages.get(source['url'])
                pages[source['url']] = digest
                state = 'baseline' if old is None else ('changed' if old != digest else 'unchanged')
                statuses.append({'source': source['name'], 'status': 'ok', 'page_state': state})
                if state == 'changed':
                    items.append({'title': source['name'] + ' public page changed', 'url': source['url'], 'published': now.isoformat(), 'summary': 'Detected page text change; inspect original to establish what changed.', 'source': source['name'], 'observed_change': True})
            else: raise ValueError('unknown source type')
        except Exception as exc:
            statuses.append({'source': source['name'], 'status': 'error', 'error': f'{type(exc).__name__}: {exc}'})
    return items, statuses, pages


def render(report):
    lines = [f"# Market Radar — {report['date']} UTC", '', f"Run at: {report['run_at']}", '', LIMITATION, '', '## Source status', '']
    for status in report['sources']:
        lines.append('- ' + status['source'] + ': ' + ', '.join(f'{k}={v}' for k, v in status.items() if k != 'source'))
    lines += ['', '## Items', '']
    if not report['items']: lines.append('No new qualifying items found. Source failures may make this incomplete.')
    for item in report['items']:
        lines += [f"### {item['classification']}: {item['title']}", '', f"- Source: {item['source']} | Timestamp: {item['published']}", f"- URL: {item['url']}", f"- Reason: {item['reason']}"]
        if item.get('possible_effect'): lines.append('- Possible effect on leads or pipeline: ' + item['possible_effect'])
        lines.append('')
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, help='JSON array of test items; writes only to radar/test-runs')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    date = now.date().isoformat()
    if args.input:
        candidates = json.loads(args.input.read_text(encoding='utf-8'))
        if not isinstance(candidates, list): raise ValueError('input must be a JSON array')
        statuses, pages, seen = [{'source': 'custom input', 'status': 'test'}], {}, set()
        dest = ROOT / 'test-runs'; stem = now.strftime('%Y%m%dT%H%M%S.%fZ')
    else:
        dest = LOGS; stem = date
        if (dest / (stem + '.json')).exists() or (dest / (stem + '.md')).exists():
            print('A log already exists for today; preserving it.', file=sys.stderr); return 0
        seen, previous_pages = history(dest)
        candidates, statuses, pages = collect(json.loads((ROOT / 'sources.json').read_text()), now, previous_pages)
    items = []
    for item in candidates:
        if not all(item.get(k) for k in ('title', 'url', 'published')): raise ValueError('Each item needs title, url and published')
        dt = timestamp(item['published'])
        if dt is None or dt.date() != now.date() or dt > now: continue
        # A page may change more than once over time; its content hash, not URL, determines change.
        key = canonical(item['url'])
        if key in seen and not item.get('observed_change'): continue
        seen.add(key)
        item = dict(item); item.setdefault('source', 'custom input')
        item['classification'], item['reason'], item['possible_effect'] = classify(item)
        items.append(item)
    report = {'date': date, 'run_at': now.isoformat(), 'mode': 'test' if args.input else 'live', 'method': 'rule-based keywords; no LLM', 'limitations': LIMITATION, 'sources': statuses, 'items': items, 'page_hashes': pages}
    dest.mkdir(parents=True, exist_ok=True)
    json_path, md_path = dest / (stem + '.json'), dest / (stem + '.md')
    # Exclusive creation prevents a concurrent or later run from replacing history.
    with json_path.open('x', encoding='utf-8') as f: json.dump(report, f, indent=2, ensure_ascii=False); f.write('\n')
    with md_path.open('x', encoding='utf-8') as f: f.write(render(report))
    print(f'Created {json_path} and {md_path}; {len(items)} items')
    return 0


if __name__ == '__main__':
    sys.exit(main())

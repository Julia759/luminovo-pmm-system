#!/usr/bin/env python3
"""Public-source, keyword-based market radar; no model or API key required."""
import argparse
import hashlib
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / 'logs'
LIMITATION = ('Keyword rules use titles, short summaries and selected full-article context; may misclassify; '
              'check original sources and make human judgments. RSS coverage is not exhaustive; '
              'undated items are excluded. Page changes are observations, not publication dates.')


def canonical(url):
    p = urlsplit(url.strip())
    query = ''
    if p.netloc.lower() in ('www.youtube.com', 'youtube.com', 'm.youtube.com') and p.path == '/watch':
        video = parse_qs(p.query).get('v', [])
        if video:
            query = urlencode({'v': video[0]})
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip('/'), query, ''))


def matches(text, terms):
    # Unicode word boundaries keep SAP out of unrelated words; punctuation aliases still work.
    return [term for term in terms if re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text, re.IGNORECASE)]


def assess(item):
    rules = json.loads((ROOT / 'rules-v4.json').read_text(encoding='utf-8'))
    text = (item.get('title', '') + ' ' + item.get('summary', '')).casefold()
    context = matches(text, rules['context'])
    direct = matches(text, rules['competitors'])
    guarded = matches(text, rules['guarded_competitors']) if context else []
    ems = matches(text, rules['ems_buyers'])
    oem = matches(text, rules['oem_buyers'])
    guarded_buyers = matches(text, rules['guarded_buyers']) if context else []
    events = matches(text, rules['events'])
    global_terms = matches(text, rules['global_terms'])
    impact_terms = matches(text, rules['impact_terms'])
    ecosystem = matches(text, rules['ecosystem'])
    geography = [region for region, terms in rules['regions'].items() if matches(text, terms)]
    if re.search(r'(?<!\w)US(?!\w)', item.get('title', '') + ' ' + item.get('summary', '')) and 'US' not in geography:
        geography.append('US')
    geo_evidence = {region: matches(text, rules['regions'][region]) for region in geography}
    if 'US' in geography and not geo_evidence['US']:
        geo_evidence['US'] = ['US']
    evidence = {'competitors': direct + guarded, 'ems_buyer_terms': ems, 'oem_buyer_terms': oem,
                'contextual_buyer_terms': guarded_buyers, 'electronics_context': context,
                'ecosystem': ecosystem, 'triggers': events, 'geography': geo_evidence,
                'global_terms': global_terms, 'explicit_impact_terms': impact_terms}
    watch_context = matches(text, rules['watch_context'])
    watch_events = matches(text, rules['watch_events'])
    evidence['watch_context'] = watch_context
    evidence['watch_events'] = watch_events
    materials=matches(text,rules['watch_materials'])
    material_shocks=matches(text,rules['material_shocks'])
    evidence['watch_materials']=materials
    evidence['material_shocks']=material_shocks
    relevant = bool(direct or guarded or ems or oem or guarded_buyers)
    segment = 'EMS and OEM electronics buyers' if direct or guarded else ('EMS electronics manufacturers' if ems else 'OEM electronics hardware buyers')
    # Parent/group names need electronics context AND an event even to count as a competitor.
    if guarded and not direct and not events:
        relevant = bool(ems or oem or guarded_buyers)
    if item.get('observed_change'):
        label, reason, move, effect = 'WATCH', 'Page text changed; no substantive announcement has been verified.', None, None
    elif not relevant and materials and material_shocks and geography:
        label, reason, move, effect = 'WATCH', 'Upstream electronics material and cost/supply shock in a target region; verify actual pass-through to PCB/component costs.', None, None
    elif not relevant and watch_context and watch_events and (not matches(text, rules['guarded_watch_context']) or context or matches(text, rules['unguarded_watch_context'])):
        label, reason, move, effect = 'WATCH', 'Contextual hardware or supplier signal with a commercial or operational event; verify source.', None, None
    elif not relevant:
        label, reason, move, effect = 'IGNORE', 'No supported competitor or target-buyer signal; ecosystem names alone do not qualify.', None, None
    elif not events or not geography or (global_terms and not impact_terms):
        label, reason, move, effect = 'WATCH', 'Relevant signal lacks a concrete trigger, explicit target-market geography, or explicit impact language for a global event; review the original.', None, None
    else:
        label = 'ACT'
        reason = 'Target buyer or competitor, concrete trigger, and explicit target-market terms matched; verify their relationship in the original.'
        if direct or guarded:
            move = 'Within 7 days, review the announcement and update the EMS/OEM competitor battlecard and sales objection talk track.'
        elif ems:
            move = 'Within 7 days, review the affected EMS manufacturer and prepare a targeted outbound prospect brief about its quoting or costing needs.'
        else:
            move = 'Within 7 days, equip sales to ask affected OEM electronics buyers about the cited component, cost, or compliance risk.'
        effect = 'Hypothesis: a relevant follow-up could improve engagement with qualified prospects or influence pipeline; the source does not establish an outcome.'
    return {'classification': label, 'reason': reason, 'possible_effect': effect,
            'proposed_move': move, 'target_segment': segment if relevant else None,
            'rule_version': rules['version'], 'matched_signals': evidence}


ARTICLE_TRIGGER = re.compile(r"\b(acqui\w+|merger|factory|production|manufactur\w+|expansion|funding|financ\w+|tariffs?|shortage|scale[- ]up|kapazität\w*|fertigung\w*|übernahme|zölle|lieferengpass)\b", re.I)
ARTICLE_BUYER = re.compile(r"\b(electronic\w*|pcb(?:a|s)?|ems|bom|semiconductor\w*|hardware|hvac|heat pump\w*|contract manufactur\w*|robotic\w*|industrial automation|elektronik\w*|leiterplatten\w*|auftragsfertig\w*|copper|laminate\w*)\b", re.I)
MAX_ARTICLE_CHECKS = 8

class MainText(HTMLParser):
    """Extract normal content, ignoring shared UI and scripts; prefer article/main."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.all_blocks, self.main_blocks, self.article_blocks = [], [], []
        self.parts = []
        self.block_tags = {'p','h1','h2','h3','h4','li','td','th','a'}
        self.void = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
    def flush(self):
        value = ' '.join(' '.join(self.parts).split())
        self.parts = []
        if not value: return
        self.all_blocks.append(value)
        tags = {t for t,_ in self.stack}
        if 'main' in tags: self.main_blocks.append(value)
        if 'article' in tags: self.article_blocks.append(value)
    def handle_starttag(self, tag, attrs):
        if tag in self.block_tags: self.flush()
        if tag not in self.void:
            attr = dict(attrs)
            marker = (attr.get('class') or '') + ' ' + (attr.get('id') or '') + ' ' + (attr.get('role') or '')
            hidden = tag in {'script','style','noscript','nav','footer','header','aside','form','button','svg'} or bool(re.search(r'cookie|consent|navigation|breadcrumb|site-footer|site-header|social-share', marker, re.I))
            self.stack.append((tag,hidden))
    def handle_endtag(self, tag):
        if tag in self.block_tags or tag in {'main','article'}: self.flush()
        for idx in range(len(self.stack)-1,-1,-1):
            if self.stack[idx][0] == tag:
                del self.stack[idx:]; break
    def handle_data(self,data):
        if not any(hidden for _,hidden in self.stack):
            self.parts.append(data)
    def blocks(self):
        self.flush()
        return self.article_blocks or self.main_blocks or self.all_blocks

def content_blocks(data):
    parser = MainText()
    parser.feed(data.decode('utf-8',errors='replace') if isinstance(data,bytes) else data)
    return parser.blocks()

PAGE_TERMS = re.compile(r'\b(quote|quoting|pricing|purchase|purchasing|procurement|sourcing|supplier|partner|integration|integrations|erp|api|bom|rfq|electronics|calcuquote|circuitbyte|availability|lead time|feature|product|release|launch|customer|kosten|angebot|lieferant|stückliste|schnittstelle)\b',re.I)
def page_snapshot(data):
    blocks = content_blocks(data)
    out = {}
    for b in blocks:
        if len(b) < 12 or not PAGE_TERMS.search(b): continue
        normalized = ' '.join(b.casefold().split())
        digest = hashlib.sha256(normalized.encode()).hexdigest()
        # Store only fingerprints and matched generic topic labels; don't republish source copy.
        out[digest] = ', '.join(sorted({m.group(0).casefold() for m in PAGE_TERMS.finditer(b)}))[:100]
        if len(out) >= 300: break
    return out

def page_differences(old,new,data=None):
    added = sorted(set(new)-set(old))
    removed = sorted(set(old)-set(new))
    preview = {}
    if data is not None:
        for b in content_blocks(data):
            k=hashlib.sha256(' '.join(b.casefold().split()).encode()).hexdigest()
            if k in added:
                preview[k]=' '.join(b.split()[:8])
    return {'added_count':len(added),'removed_count':len(removed),
            'added_examples':[preview.get(k,new[k]) for k in added[:2]],
            'removed_topics':[old[k] for k in removed[:2]]}

def article_review(item):
    """Bounded public fetch. Never promote title/summary IGNORE or WATCH to ACT."""
    baseline = assess(item)
    text = item.get('title','') + ' ' + item.get('summary','')
    if baseline['classification'] == 'ACT' or not ARTICLE_TRIGGER.search(text) or not ARTICLE_BUYER.search(text):
        return baseline, 'not_shortlisted'
    try:
        # Restrict article fetches to configured public trade-news domains, not arbitrary URLs.
        if not public_article_url(item['url']):
            return baseline, 'unsupported_article_domain'
        body = fetch(item['url'], timeout=8)
        if len(body)>4_000_000: raise ValueError('article response too large')
        blocks=content_blocks(body)
        full=' '.join(blocks)[:16000]
        if len(full)<200: raise ValueError('insufficient article content')
        candidate=assess(dict(item,summary=item.get('summary','')+' '+full))
        if baseline['classification']=='IGNORE' and candidate['classification'] in ('WATCH','ACT'):
            # Broad event/sector terms are only a human-review cue, not proven buying intent.
            candidate.update(classification='WATCH',proposed_move=None,possible_effect=None,
                             reason='Full article adds relevant buyer/supplier and commercial context; verify ownership, electronics scope and buying intent.')
            return candidate,'enriched_watch'
        return baseline,'checked_no_upgrade'
    except Exception as exc:
        return baseline,'error: '+type(exc).__name__

EVENT_TYPES = {
    'acquisition':r'\b(acquisition|acquires|acquired|acquire|takeover|übernahme|przejęcie|przejęcia|przejecie|przejecia)\b',
    'funding':r'\b(raises|raised|secures|financing|funding|finanzierung|pozyskał|pozyskala)\b',
}
EVENT_STOP = set('the and from with for its its company companies completes closes finalizes finalized completion closing acquires acquired acquire acquisition takeover raises raised secures financing funding million billion announces announced agreement stake shares w in on of at by new germany german europe european poland польша sfinalizował przejęcie przejęcia przejecie przejecia übernahme'.split())
def event_signature(item):
    title=item.get('title','').casefold()
    family=next((k for k,v in EVENT_TYPES.items() if re.search(v,title,re.I)),None)
    if not family:return None
    words={w.casefold() for w in re.findall(r'[^\W\d_][\w-]*',item.get('title','')) if len(w)>=4 and w.casefold() not in EVENT_STOP and any(c.isupper() for c in w)}
    return family,words,timestamp(item.get('published',''))
def event_duplicate(item,prior):
    sig=event_signature(item)
    if not sig or not sig[2]: return None
    family,words,dt=sig
    for old in prior:
        if old.get('observed_change'):continue
        other=event_signature(old)
        if other and other[0]==family and other[2] and abs((dt-other[2]).total_seconds())<=14*86400 and len(words & other[1])>=2:
            # At least two distinctive headline words plus same event family and date range.
            return old.get('url')
    return None

def prior_details(logs):
    snapshots,events={},[]
    for path in sorted(logs.glob('????-??-??*.json')):
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('mode')!='live':continue
        snapshots.update(data.get('page_snapshots',{}))
        events.extend(data.get('items',[]))
    return snapshots,events

def group_page_changes(items):
    output=[]; groups=defaultdict(list)
    for i in items:
        if i.get('observed_change'):
            host=urlsplit(i['url']).hostname or i['url']
            groups[host].append(i)
        else:output.append(i)
    for group in groups.values():
        first=dict(group[0])
        if len(group)>1:
            first['title']=f"{len(group)} related competitor pages changed (one verification task)"
            first['related_pages']=[{'source':g['source'],'url':g['url'],'diff':g.get('page_diff')} for g in group]
            first['reason']='Related page observations; verify substantive competitive changes before treating them as market events.'
        output.append(first)
    return output


def classify(item):
    result = assess(item)
    return result['classification'], result['reason'], result['possible_effect']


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


NEWS_DOMAINS=('evertiq.com','emsnow.com','supplychaindive.com','elektronikpraxis.de')
def public_article_url(url):
    p=urlsplit(url)
    host=p.hostname or ''
    return p.scheme=='https' and not p.username and any(host==d or host.endswith('.'+d) for d in NEWS_DOMAINS)

class ArticleRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not public_article_url(newurl): raise ValueError('article redirect leaves public news domains')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url, timeout=12):
    request = urllib.request.Request(url, headers={'User-Agent': 'LuminovoMarketRadar/1.0 (+public research)'})
    opener = urllib.request.build_opener(ArticleRedirect()) if timeout==8 and public_article_url(url) else urllib.request.build_opener()
    with opener.open(request, timeout=timeout) as response:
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
    for path in sorted(logs.glob('????-??-??*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            seen.update(canonical(i['url']) for i in data.get('items', []) + data.get('duplicate_events', []) if i.get('url'))
            pages.update(data.get('page_hashes', {}))
        except (ValueError, OSError, KeyError) as exc:
            raise RuntimeError(f'Cannot safely read history {path}: {exc}') from exc
    return seen, pages


def source_windows(logs, now):
    latest = {}
    for path in sorted(logs.glob('????-??-??*.json')):
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('mode') != 'live': continue
        when = timestamp(data.get('run_at', ''))
        if not when or when > now: continue
        for status in data.get('sources', []):
            if status.get('status') == 'ok':
                name = status['source']
                latest[name] = max(latest.get(name, when), when)
    return {name: when - timedelta(hours=1) for name, when in latest.items()}


def collect(sources, now, prior_pages, windows=None, snapshots=None):
    items, statuses, pages = [], [], dict(prior_pages)
    for source in sources:
        try:
            data = fetch(source['url'])
            if len(data) > 4_000_000: raise ValueError('response exceeds 4 MB')
            if source['type'] == 'rss':
                parsed = parse_feed(data, source)
                start = (windows or {}).get(source['name'], now.replace(hour=0, minute=0, second=0, microsecond=0) if windows is None else now - timedelta(days=7))
                today = [i for i in parsed if (timestamp(i['published']) and start <= timestamp(i['published']) <= now)]
                items.extend(today)
                statuses.append({'source': source['name'], 'status': 'ok', 'entries': len(parsed), 'today': sum(timestamp(i['published']).date() == now.date() for i in today), 'window_start': start.isoformat(), 'in_window': len(today), 'undated_or_invalid': sum(timestamp(i['published']) is None for i in parsed)})
            elif source['type'] == 'page':
                text = plain(data.decode('utf-8', errors='replace'))
                if len(text) < 100: raise ValueError('page has insufficient visible text')
                digest = hashlib.sha256(text.encode()).hexdigest()
                old = prior_pages.get(source['url'])
                state = 'baseline' if old is None else ('changed' if old != digest else 'unchanged')
                diff = None
                if snapshots is not None:
                    snap = page_snapshot(data)
                    previous = snapshots.get(source['url'])
                    if not snap: raise ValueError('no relevant page sections extracted')
                    if previous is None:
                        state = 'content_baseline'
                    else:
                        diff = page_differences(previous,snap,data)
                        state = 'changed' if diff['added_count'] or diff['removed_count'] else 'unchanged'
                    snapshots[source['url']] = snap
                pages[source['url']] = digest
                statuses.append({'source': source['name'], 'status': 'ok', 'page_state': state, **({'content_diff':diff} if diff else {})})
                if state == 'changed':
                    items.append({'title': source['name'] + ' public page changed', 'url': source['url'], 'published': now.isoformat(), 'summary': 'Detected page content change; inspect original to establish competitive significance.', 'source': source['name'], 'observed_change': True, 'page_diff':diff})
            else: raise ValueError('unknown source type')
        except Exception as exc:
            statuses.append({'source': source['name'], 'status': 'error', 'error': f'{type(exc).__name__}: {exc}'})
    return items, statuses, pages


def render(report):
    lines = [f"# Market Radar — {report['date']} UTC", '', f"Run at: {report['run_at']}", '', f"Rule version: {report['rule_version']}", '', LIMITATION, '', '## Source status', '']
    for status in report['sources']:
        lines.append('- ' + status['source'] + ': ' + ', '.join(f'{k}={v}' for k, v in status.items() if k != 'source'))
    lines += ['', '## Items', '']
    if not report['items']: lines.append('No new qualifying items found. Source failures may make this incomplete.')
    for item in report['items']:
        lines += [f"### {item['classification']}: {item['title']}", '', f"- Source: {item['source']} | Timestamp: {item['published']}", f"- URL: {item['url']}", f"- Reason: {item['reason']}"]
        if item.get('article_review'): lines.append('- Article review: ' + item['article_review'])
        if item.get('page_diff'): lines.append('- Content diff: ' + json.dumps(item['page_diff'], ensure_ascii=False))
        for page in item.get('related_pages',[]): lines.append('- Related page: ' + page['url'] + ' | ' + json.dumps(page.get('diff'),ensure_ascii=False))
        if item.get('proposed_move'): lines.append('- Proposed move: ' + item['proposed_move'])
        if item.get('possible_effect'): lines.append('- Possible effect on leads or pipeline: ' + item['possible_effect'])
        lines.append('- Rules: ' + item['rule_version'] + ' | Matched evidence: ' + json.dumps(item['matched_signals'], ensure_ascii=False))
        lines.append('')
    if report.get('duplicate_events'):
        lines += ['', '## Duplicate event observations', '']
        for d in report['duplicate_events']: lines.append(f"- {d['title']} ({d['url']}) — likely duplicate of {d['duplicate_of']}")
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--followup', action='store_true', help='Save an additional immutable live run for today')
    parser.add_argument('--input', type=Path, help='JSON array of test items; writes only to radar/test-runs')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    date = now.date().isoformat()
    if args.input and args.followup: parser.error('--input and --followup cannot be combined')
    if args.input:
        candidates = json.loads(args.input.read_text(encoding='utf-8'))
        if not isinstance(candidates, list): raise ValueError('input must be a JSON array')
        statuses, pages, seen = [{'source': 'custom input', 'status': 'test'}], {}, set()
        snapshots, prior_events = {}, []
        dest = ROOT / 'test-runs'; stem = now.strftime('%Y%m%dT%H%M%S.%fZ')
    else:
        dest = LOGS; stem = date if not args.followup else date + now.strftime('-followup-%H%M%S-%f')
        if not args.followup and ((dest / (stem + '.json')).exists() or (dest / (stem + '.md')).exists()):
            print('A log already exists for today; preserving it.', file=sys.stderr); return 0
        seen, previous_pages = history(dest)
        snapshots, prior_events = prior_details(dest)
        candidates, statuses, pages = collect(json.loads((ROOT / 'sources.json').read_text()), now, previous_pages, source_windows(dest, now), snapshots)
    items = []; duplicate_events = []; checked = 0
    for item in candidates:
        if not all(item.get(k) for k in ('title', 'url', 'published')): raise ValueError('Each item needs title, url and published')
        dt = timestamp(item['published'])
        if dt is None or dt > now or (args.input and dt.date() != now.date()): continue
        # A page may change more than once over time; its content hash, not URL, determines change.
        key = canonical(item['url'])
        if key in seen and not item.get('observed_change'): continue
        seen.add(key)
        item = dict(item); item.setdefault('source', 'custom input')
        duplicate = None if item.get('observed_change') else event_duplicate(item,prior_events)
        if duplicate:
            duplicate_events.append({'title':item['title'],'url':item['url'],'duplicate_of':duplicate})
            continue
        result=assess(item)
        if not args.input and not item.get('observed_change') and checked<MAX_ARTICLE_CHECKS:
            result,status=article_review(item)
            if status!='not_shortlisted':
                checked+=1; item['article_review']=status
        item.update(result)
        items.append(item)
        prior_events.append(item)
    items=group_page_changes(items)
    report = {'date': date, 'run_at': now.isoformat(), 'mode': 'test' if args.input else 'live', 'method': 'rule-based keywords; no LLM', 'rule_version': '4.0', 'run_kind': 'followup' if args.followup else ('test' if args.input else 'daily'), 'limitations': LIMITATION, 'sources': statuses, 'items': items, 'page_hashes': pages, 'page_snapshots':snapshots, 'duplicate_events':duplicate_events}
    dest.mkdir(parents=True, exist_ok=True)
    json_path, md_path = dest / (stem + '.json'), dest / (stem + '.md')
    # Exclusive creation prevents a concurrent or later run from replacing history.
    with json_path.open('x', encoding='utf-8') as f: json.dump(report, f, indent=2, ensure_ascii=False); f.write('\n')
    with md_path.open('x', encoding='utf-8') as f: f.write(render(report))
    print(f'Created {json_path} and {md_path}; {len(items)} items')
    return 0


if __name__ == '__main__':
    sys.exit(main())



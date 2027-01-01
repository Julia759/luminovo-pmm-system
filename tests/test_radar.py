import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'radar'))
import run_radar as r

class RadarTests(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(r.classify({'title': 'CalcuQuote launch'})[0], 'WATCH')
        self.assertIn('Hypothesis', r.classify({'title': 'Germany electronics manufacturing services factory expansion'})[2])
        self.assertEqual(r.classify({'title': 'electronics manufacturing services news'})[0], 'WATCH')
        self.assertEqual(r.classify({'title': 'Local weather'})[0], 'IGNORE')

    def test_fixture_and_chronology(self):
        source = {'name': 'Fixture', 'url': 'https://example.com/feed', 'type': 'rss'}
        xml = (Path(__file__).parent / 'fixtures/feed.xml').read_bytes()
        with patch.object(r, 'fetch', return_value=xml):
            items, statuses, _ = r.collect([source], datetime(2026, 12, 28, 8, tzinfo=timezone.utc), {})
        self.assertEqual(len(items), 1)
        self.assertEqual(statuses[0]['undated_or_invalid'], 1)
        with patch.object(r, 'fetch', return_value=xml):
            items, _, _ = r.collect([source], datetime(2026, 12, 28, 7, tzinfo=timezone.utc), {})
        self.assertFalse(items)
        self.assertIsNone(r.timestamp('2026-12-28T07:30:00'))

    def test_timeout_does_not_break_other_sources(self):
        sources = [{'name': 'bad', 'url': 'https://bad', 'type': 'rss'}, {'name': 'good', 'url': 'https://good', 'type': 'rss'}]
        xml = (Path(__file__).parent / 'fixtures/feed.xml').read_bytes()
        with patch.object(r, 'fetch', side_effect=[TimeoutError('timed out'), xml]):
            items, status, _ = r.collect(sources, datetime(2026, 12, 28, 8, tzinfo=timezone.utc), {})
        self.assertEqual([x['status'] for x in status], ['error', 'ok'])
        self.assertEqual(len(items), 1)

    def test_history_dedup_and_invalid_history(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / '2026-12-27.json'
            path.write_text(json.dumps({'items': [{'url':'https://example.com/a?x=1'}], 'page_hashes': {'a':'hash'}}))
            seen, pages = r.history(Path(d))
            self.assertIn(r.canonical('https://example.com/a?x=2'), seen)
            self.assertEqual(pages['a'], 'hash')
            path.write_text('{')
            with self.assertRaises(RuntimeError): r.history(Path(d))

    def test_custom_cli_is_separate_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as d:
            temp = Path(d)
            script = temp / 'run_radar.py'
            script.write_text(Path(r.__file__).read_text())
            (temp / 'rules-v4.json').write_text((Path(r.__file__).parent / 'rules-v4.json').read_text())
            now = datetime.now(timezone.utc).isoformat()
            fixture = temp / 'input.json'
            fixture.write_text(json.dumps([{'title': 'CalcuQuote launch', 'url': 'https://example.com/a?x=1', 'published': now}, {'title': 'Duplicate', 'url': 'https://example.com/a?x=2', 'published': now}]))
            subprocess.run([sys.executable, str(script), '--input', str(fixture)], check=True, capture_output=True, text=True)
            logs = list((temp / 'test-runs').glob('*.json'))
            self.assertEqual(len(logs), 1)
            self.assertEqual(len(json.loads(logs[0].read_text())['items']), 1)
            self.assertFalse((temp / 'logs').exists())

if __name__ == '__main__': unittest.main()


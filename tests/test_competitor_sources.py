import json
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'radar'))
import run_radar as r

class CompetitorSources(unittest.TestCase):
    def test_atom_entry_and_failure_isolation(self):
        atom=b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Video</title><link href="https://www.youtube.com/watch?v=abc"/><published>2026-12-29T07:00:00Z</published></entry></feed>'''
        sources=[{'name':'blocked','type':'rss','url':'https://example.test/blocked'}, {'name':'YouTube','type':'rss','url':'https://example.test/feed'}]
        with patch.object(r,'fetch',side_effect=[TimeoutError('blocked'),atom]):
            items,status,_=r.collect(sources,datetime(2026,12,29,8,tzinfo=timezone.utc),{})
        self.assertEqual([s['status'] for s in status],['error','ok'])
        self.assertEqual(items[0]['url'],'https://www.youtube.com/watch?v=abc')
    def test_youtube_identity_preserved(self):
        a = r.canonical('https://www.youtube.com/watch?v=abc&feature=share')
        b = r.canonical('https://www.youtube.com/watch?v=xyz')
        self.assertNotEqual(a,b)
        self.assertEqual(a,'https://www.youtube.com/watch?v=abc')

    def test_page_change_remains_watch(self):
        source={'name':'Product','type':'page','url':'https://example.test'}
        with patch.object(r,'fetch',return_value=b'<p>'+b'new text '*30+b'</p>'):
            items,status,_=r.collect([source],datetime(2026,12,29,8,tzinfo=timezone.utc),{source['url']:'old'})
        self.assertEqual(status[0]['page_state'],'changed')
        self.assertEqual(r.assess(items[0])['classification'],'WATCH')

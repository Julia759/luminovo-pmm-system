import json, sys, unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'radar'))
import run_radar as r

class V4(unittest.TestCase):
    def test_hvac_and_noise(self):
        self.assertEqual(r.assess({'title':'LG Electronics launches heat pump production line in Poland','summary':'Mass production begins in January'})['classification'],'WATCH')
        self.assertEqual(r.assess({'title':'Local plumber launches heat pump production line'})['classification'],'IGNORE')
        self.assertEqual(r.assess({'title':'Nvidia AI stock earnings rise'})['classification'],'IGNORE')
    def test_fulltext_enrichment_soft_gate(self):
        i={'title':'Foundry secures funding for autonomous factory','summary':'More robotic cells and factory floor','url':'https://evertiq.com/news/foundry'}
        self.assertEqual(r.assess(i)['classification'],'IGNORE')
        text='<main><article><p>California contract manufacturing business expands production capacity, financing its factory with new equipment. It serves multiple industrial customers and is working on electronics assembly.</p><p>'+('Manufacturing expands. '*12)+'</p></article></main>'
        with patch.object(r,'fetch',return_value=text.encode()):
            result,status=r.article_review(i)
        self.assertEqual((result['classification'],status),('WATCH','enriched_watch'))
        self.assertIsNone(result['possible_effect'])
        with patch.object(r,'fetch',side_effect=TimeoutError()):
            result,status=r.article_review(i)
        self.assertEqual(result['classification'],'IGNORE'); self.assertIn('error',status)
    def test_legacy_baseline_and_diff(self):
        source={'name':'CalcuQuote','url':'https://example.test','type':'page'}
        first=b'<html><nav>All links</nav><main><p>CalcuQuote integrates with ERP platforms and suppliers for quoting. Electronics procurement teams access current supplier information through the integration.</p></main><footer>Copyright 2026</footer></html>'
        second=first.replace(b'2026',b'2027').replace(b'All links',b'New navigation')
        third=second.replace(b'ERP platforms',b'New named ERP integration')
        snap={}
        now=datetime(2027,1,1,tzinfo=timezone.utc)
        with patch.object(r,'fetch',return_value=first): items,status,pages=r.collect([source],now,{'https://example.test':'old'},snapshots=snap)
        self.assertEqual(status[0]['page_state'],'content_baseline'); self.assertFalse(items)
        with patch.object(r,'fetch',return_value=second): items,status,pages=r.collect([source],now,pages,snapshots=snap)
        self.assertEqual(status[0]['page_state'],'unchanged')
        with patch.object(r,'fetch',return_value=third): items,status,pages=r.collect([source],now,pages,snapshots=snap)
        self.assertEqual(status[0]['page_state'],'changed')
        self.assertEqual(items[0]['page_diff']['added_count'],1)
        self.assertEqual(r.assess(items[0])['classification'],'WATCH')
    def test_cross_language_event_duplicate(self):
        a={'title':'STMicroelectronics closes acquisition of PICadvanced','published':'2026-12-30T08:00:00Z','url':'https://evertiq.com/news/a'}
        b={'title':'STMicroelectronics sfinalizował przejęcie PICadvanced','published':'2026-12-31T15:00:00Z','url':'https://evertiq.com/news/b'}
        self.assertEqual(r.event_duplicate(b,[a]),a['url'])
        self.assertIsNone(r.event_duplicate(dict(b,title='Raymond acquires German aerospace manufacturer Deharde'),[a]))
    def test_group_pages(self):
        items=[{'title':'CalcuQuote page changed','source':'A','url':'https://example.com/a','observed_change':True},{'title':'CalcuQuote page changed','source':'B','url':'https://example.com/b','observed_change':True}]
        grouped=r.group_page_changes(items)
        self.assertEqual(len(grouped),1)
        self.assertEqual(len(grouped[0]['related_pages']),2)
    def test_upstream_material_is_watch_only(self):
        item={'title':'US to install 15% tariff on refined copper starting Jan. 1'}
        self.assertEqual(r.assess(item)['classification'],'WATCH')
        self.assertIsNone(r.assess(item)['proposed_move'])
        self.assertEqual(r.assess({'title':'US copper stocks rise'})['classification'],'IGNORE')
        self.assertEqual(r.assess({'title':'US tariff on cars'})['classification'],'IGNORE')

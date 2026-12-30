import json, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'radar'))
import run_radar as r

class V3(unittest.TestCase):
    def test_watch_and_negatives(self):
        for title in ['Optical interconnect commercialisation funding', 'Semiconductor supplier acquisition', 'Industrial automation production capacity', 'Auftragsfertigung Kapazitätsausbau']:
            self.assertEqual(r.assess({'title':title})['classification'],'WATCH',title)
        for title in ['AI stock funding', 'Academic award for AI research', 'Consumer phone launch']:
            self.assertEqual(r.assess({'title':title})['classification'],'IGNORE',title)
        self.assertEqual(r.assess({'title':'Germany electronics manufacturing services factory expansion'})['classification'],'ACT')
    def test_real_log_examples(self):
        examples = [
          {'title':'QphoX raises €25M to connect and scale quantum computers', 'summary':'The Dutch company is commercialising an optical interconnect product'},
          {'title':'STMicroelectronics closes acquisition of PICadvanced', 'summary':'Portugal-based PICadvanced works with photonic integrated circuits'},
        ]
        self.assertEqual([r.assess(i)['classification'] for i in examples], ['WATCH','WATCH'])

    def test_windows_failure_and_late_item(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); p.joinpath('2026-12-29.json').write_text(json.dumps({'mode':'live','run_at':'2026-12-29T08:17:00+00:00','sources':[{'source':'feed','status':'ok'}]}))
            p.joinpath('2026-12-30.json').write_text(json.dumps({'mode':'live','run_at':'2026-12-30T08:17:00+00:00','sources':[{'source':'feed','status':'error'}]}))
            now=datetime(2026,12,30,9,tzinfo=timezone.utc); windows=r.source_windows(p,now)
            self.assertEqual(windows['feed'].isoformat(),'2026-12-29T07:17:00+00:00')
            xml=b'<rss><channel><item><title>Late</title><link>https://example.test/a</link><pubDate>Tue, 29 Dec 2026 18:00:00 GMT</pubDate></item></channel></rss>'
            with patch.object(r,'fetch',return_value=xml): items,_,_=r.collect([{'name':'feed','type':'rss','url':'https://example.test'}],now,{},windows)
            self.assertEqual(len(items),1)
    def test_followup_and_default_immutable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); logs=root/'logs'; logs.mkdir(); day=datetime.now(timezone.utc).date().isoformat(); original=logs/(day+'.json'); original.write_text(json.dumps({'mode':'live','run_at':datetime.now(timezone.utc).isoformat(),'items':[],'sources':[]})); before=original.read_bytes()
            (root/'sources.json').write_text('[]')
            with patch.object(r,'ROOT',root),patch.object(r,'LOGS',logs),patch.object(sys,'argv',['run_radar.py']): self.assertEqual(r.main(),0)
            with patch.object(r,'ROOT',root),patch.object(r,'LOGS',logs),patch.object(sys,'argv',['run_radar.py','--followup']): self.assertEqual(r.main(),0)
            self.assertEqual(before,original.read_bytes()); self.assertEqual(len(list(logs.glob('*-followup-*.json'))),1)

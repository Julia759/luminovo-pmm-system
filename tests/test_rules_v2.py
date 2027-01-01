import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'radar'))
import run_radar as r

class RulesV2(unittest.TestCase):
    def assess(self, title, summary='', **extra):
        return r.assess(dict(title=title, summary=summary, **extra))

    def test_action_and_hypothesis(self):
        a = self.assess('Germany electronics manufacturing services factory expansion')
        self.assertEqual(a['classification'], 'ACT')
        self.assertIn('Within 7 days', a['proposed_move'])
        self.assertIn('Hypothesis', a['possible_effect'])
        self.assertEqual(a['matched_signals']['geography']['DACH'], ['germany'])
        self.assertEqual(a['rule_version'], '4.0')

    def test_unknown_geography_and_weak_trigger(self):
        self.assertEqual(self.assess('Electronics manufacturing services factory expansion')['classification'], 'WATCH')
        self.assertEqual(self.assess('Germany electronics manufacturing services conference')['classification'], 'WATCH')

    def test_page_change_is_watch(self):
        self.assertEqual(self.assess('CalcuQuote public page changed', observed_change=True)['classification'], 'WATCH')

    def test_us_oem(self):
        a = self.assess('US electronics hardware manufacturers face component shortage', 'United States electronics buyers affected')
        self.assertEqual(a['classification'], 'ACT')
        self.assertIn('US', a['matched_signals']['geography'])

    def test_german(self):
        a = self.assess('Deutschland Elektronikfertigung meldet Lieferengpass')
        self.assertEqual(a['classification'], 'ACT')
        self.assertIn('DACH', a['matched_signals']['geography'])

    def test_noise_and_ecosystem(self):
        for title in ['Nvidia AI chip stock earnings surge in US', 'US consumer smartphone launch', 'Mouser earnings in Germany', 'SAP stock gains in Germany', 'MCP and AI launch in Europe', 'BC-LINK launches in Germany', 'REACH expands in Germany', 'NPI launches in Germany']:
            with self.subTest(title=title): self.assertEqual(self.assess(title)['classification'], 'IGNORE')

    def test_aliases(self):
        for alias in ['CalcuQuote', 'QuoteCQ', 'CircuitByte', 'BOM Connector', 'BC-QUOTE', 'BC-LINK', 'znt-Richter', 'Elisa Industriq']:
            with self.subTest(alias=alias):
                result = self.assess(f'{alias} launches electronics integration in Germany')
                self.assertEqual(result['classification'], 'ACT')
                self.assertTrue(result['matched_signals']['competitors'])
        self.assertEqual(self.assess('Elisa Industriq launches in Germany')['classification'], 'IGNORE')
        self.assertEqual(self.assess('znt-Richter announces electronics conference in Germany')['classification'], 'IGNORE')

    def test_global_impact_guard(self):
        self.assertEqual(self.assess('Global component shortage: electronics hardware manufacturers in Germany')['classification'], 'WATCH')
        self.assertEqual(self.assess('Global component shortage impacts electronics hardware manufacturers in Germany')['classification'], 'ACT')

    def test_boundaries(self):
        self.assertEqual(self.assess('US sapling supply launch')['classification'], 'IGNORE')
        self.assertEqual(self.assess('Germany CALCUQUOTED launch')['classification'], 'IGNORE')

    def test_input_does_not_touch_real_logs(self):
        with tempfile.TemporaryDirectory() as d:
            import shutil
            root=Path(d); shutil.copytree(Path(r.__file__).parent,root/'radar',ignore=shutil.ignore_patterns('__pycache__','test-runs','logs'))
            logs=root/'radar/logs'; logs.mkdir(); original=logs/'2026-12-28.json'; original.write_bytes(b'original evidence')
            fixture=root/'fixture.json'; fixture.write_text(json.dumps([{'title':'Germany electronics manufacturing services factory expansion','url':'https://example.test/1','published':datetime.now(timezone.utc).isoformat()}]))
            subprocess.run([sys.executable,str(root/'radar/run_radar.py'),'--input',str(fixture)],check=True,capture_output=True)
            self.assertEqual(original.read_bytes(),b'original evidence')
            self.assertEqual(len(list(logs.iterdir())),1)
            output=json.loads(next((root/'radar/test-runs').glob('*.json')).read_text())
            self.assertEqual(output['mode'],'test'); self.assertEqual(output['items'][0]['classification'],'ACT')

if __name__ == '__main__': unittest.main()


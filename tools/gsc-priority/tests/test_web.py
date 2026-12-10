"""ローカル画面の同一オリジン制約と配布ファイルの範囲を検証する。"""
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class WebTests(unittest.TestCase):
    def setUp(self):
        from web import ToolApp
        self.app = ToolApp(8820)
        self.headers = {'Host':'127.0.0.1:8820', 'Origin':'http://127.0.0.1:8820', 'Content-Type':'application/json', 'X-CSRF-Token':self.app.csrf}

    def test_sample_analysis_and_download(self):
        status, _, sample = self.app.handle('GET', '/samples/current.csv', self.headers, b'')
        self.assertEqual(status, 200)
        status, _, raw = self.app.handle('POST', '/api/analyze', self.headers, json.dumps({'current_csv':sample.decode()}).encode())
        self.assertEqual(status, 200)
        self.assertIn('csv', json.loads(raw))

    def test_cross_origin_and_missing_token_rejected(self):
        for headers in ({'Host':'evil.example'}, {'Host':'127.0.0.1:8820'}, {**self.headers, 'Origin':'https://evil.example'}):
            self.assertEqual(self.app.handle('POST','/api/analyze',headers,b'{}')[0],403)

    def test_only_allowlisted_files(self):
        for path in ('/../gsc_priority.py', '/.env', '/samples/../../README.md'):
            self.assertEqual(self.app.handle('GET', path,self.headers,b'')[0],404)

    def test_unknown_json_options_and_oversize_are_rejected(self):
        self.assertEqual(self.app.handle('POST','/api/analyze',self.headers,b'{"current_csv":"", "command":"id"}')[0],400)
        self.assertEqual(self.app.handle('POST','/api/analyze',self.headers,b' '*(12*1024*1024))[0],413)


if __name__ == '__main__': unittest.main()

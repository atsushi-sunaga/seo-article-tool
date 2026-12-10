"""Public Vercel endpoint: processes CSV only in request memory, without DB or logs."""
from http.server import BaseHTTPRequestHandler
import json, csv, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gsc_priority import analyze, export_csv

MAX_BODY = 11 * 1024 * 1024

class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length','0'))
            if n <= 0 or n > MAX_BODY:
                self._send(413, {'error': 'CSVは各5 MiB以下にしてください'})
                return
            content_type = self.headers.get('Content-Type','').split(';')[0]
            if content_type != 'application/json':
                self._send(415, {'error':'JSON形式で送信してください'})
                return
            origin = self.headers.get('Origin','')
            # Protect against third-party page submission. Direct requests from CLI have no browser origin.
            if origin and origin != 'https://' + self.headers.get('Host',''):
                self._send(403, {'error':'元のサイトから操作してください'})
                return
            body = json.loads(self.rfile.read(n))
            if not isinstance(body,dict) or not isinstance(body.get('current_csv'),str) or (body.get('previous_csv') is not None and not isinstance(body.get('previous_csv'),str)):
                raise ValueError('CSV形式が不正です')
            result = analyze(**body)
            self._send(200, {'result':result,'csv':export_csv(result)})
        except (ValueError, TypeError, UnicodeError, csv.Error):
            self._send(400, {'error':'CSV列・CTRの単位・比較期間・集計条件をご確認ください'})
        except Exception:
            self._send(500, {'error':'分析処理に失敗しました。再読み込みしてお試しください'})

    def _send(self,code,value):
        data=json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

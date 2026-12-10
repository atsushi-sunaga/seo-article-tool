"""端末内だけで利用するCSV分析画面。入力内容を保存・送信しない。"""
import argparse
import csv
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit
from gsc_priority import analyze, export_csv, VERSION

ROOT = Path(__file__).resolve().parent
BODY_LIMIT = 11 * 1024 * 1024


class ToolApp:
    def __init__(self, port=8820, prefix=''):
        self.port = port
        self.prefix = prefix
        self.csrf = secrets.token_urlsafe(32)

    def handle(self, method, path, headers, body):
        common = {'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer',
                  'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}
        def reply(code, data, mime='application/json; charset=utf-8'):
            return code, {**common, 'Content-Type':mime}, json.dumps(data, ensure_ascii=False, allow_nan=False).encode() if isinstance(data, dict) else data
        host = headers.get('Host', '')
        if host not in {f'127.0.0.1:{self.port}', f'localhost:{self.port}'} or headers.get('Sec-Fetch-Site') == 'cross-site':
            return reply(403, {'error':'この端末から開いてください'})
        if method == 'GET':
            allowed = {'/':('ui/index.html','text/html'), '/app.js':('ui/app.js','text/javascript'), '/style.css':('ui/style.css','text/css'),
                       '/samples/current.csv':('samples/current.csv','text/csv'), '/samples/previous.csv':('samples/previous.csv','text/csv')}
            if path not in allowed:
                return reply(404, {'error':'見つかりません'})
            name, mime = allowed[path]
            raw = (ROOT / name).read_text().replace('__BASE__',self.prefix).replace('__CSRF__',self.csrf).replace('__VERSION__',VERSION).encode()
            return reply(200, raw, mime + '; charset=utf-8')
        if method != 'POST' or path != '/api/analyze':
            return reply(404, {'error':'見つかりません'})
        if headers.get('Origin') != 'http://' + host or not hmac.compare_digest(headers.get('X-CSRF-Token',''),self.csrf) or headers.get('Content-Type','').split(';')[0] != 'application/json':
            return reply(403, {'error':'画面を再読み込みしてください'})
        if len(body) > BODY_LIMIT:
            return reply(413, {'error':'CSVは各5 MiB以下にしてください'})
        try:
            data = json.loads(body)
            if not isinstance(data, dict) or not isinstance(data.get('current_csv'),str) or data.get('previous_csv') is not None and not isinstance(data['previous_csv'],str):
                raise ValueError('CSVの入力形式を確認してください')
            result = analyze(**data)
            return reply(200, {'result':result,'csv':export_csv(result)})
        except (ValueError, TypeError, csv.Error):
            return reply(400, {'error':'ページ単位のCSV・5列の見出し・CTRの単位・期間日数を確認してください。比較CSVは期間ごとに分けてください。'})


def serve(port):
    if not 1024 <= port <= 65535:
        raise ValueError('ポートは1024〜65535です')
    app = ToolApp(port)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self): self.dispatch()
        def do_POST(self): self.dispatch()
        def dispatch(self):
            try: length = int(self.headers.get('Content-Length','0'))
            except ValueError: length = BODY_LIMIT + 1
            if not 0 <= length <= BODY_LIMIT:
                self.send_error(413); return
            status, headers, body = app.handle(self.command,urlsplit(self.path).path,self.headers,self.rfile.read(length))
            self.send_response(status)
            for key, value in headers.items(): self.send_header(key,value)
            self.send_header('Content-Length',str(len(body)))
            self.end_headers(); self.wfile.write(body)
    server = ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.daemon_threads = True
    print(f'http://127.0.0.1:{port} / 終了: Ctrl+C / 入力はメモリ内で処理・外部送信なし',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Search Console CSVのローカル画面')
    parser.add_argument('--port',type=int,default=8820)
    serve(parser.parse_args().port)

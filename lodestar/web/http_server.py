"""Local HTTP transport: authentication, framing, error mapping and safe binding."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
from urllib.parse import parse_qs, urlparse

from lodestar.project_sources import RepositoryError
from lodestar.web import memory, http_routes as routes

Conflict = memory.MemoryBusy

def make_server(app, port=8123):
    class Handler(BaseHTTPRequestHandler):
        timeout = 5  # Bound partial headers/bodies, including rejected local clients.

        def log_message(self, *_):
            pass

        def deny(self, message):
            # Closing with an unread POST body can reset the TCP connection
            # before Windows clients observe the 403. Drain only a bounded,
            # declared body; never parse it or call application/model tools.
            self.close_connection = True
            if self.command == 'POST' and not self.headers.get('Transfer-Encoding'):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if 0 < length <= 100000:
                        self.rfile.read(length)
                except (OSError, ValueError):
                    pass
            return self.respond({'error': message}, 403)

        def respond(self, data, status=200, mime='application/json; charset=utf-8', *, headers=None, csp=None):
            body = data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode() if mime.startswith('application/json') else data
            self.send_response(status)
            self.send_header('Content-Type',mime)
            if status != 304:
                self.send_header('Content-Length',str(len(body)))
            # Only allowlisted static assets have validators. Never cache pages, tokens or API data.
            static = headers and 'ETag' in headers
            self.send_header('Cache-Control','private, no-cache' if static else 'no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','same-origin')
            policy = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; frame-ancestors 'self'"
                      if urlparse(self.path).path == '/diagram.html' else
                      "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header('Content-Security-Policy', csp or policy)
            for key,value in (headers or {}).items():self.send_header(key,value)
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The page went away. A second error response cannot reach it.
                self.close_connection = True

        def dispatch(self, write=False):
            app = self.server.app
            expected = {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
            if self.headers.get('Host') not in expected:
                return self.deny('仅支持本机访问')
            if write and self.headers.get('Origin') not in (None,*('http://'+h for h in expected)):
                return self.deny('请求来源无效，请在 lolo 页面内操作')
            if write and self.headers.get('X-Lodestar-Token') != app.token:
                return self.deny('页面已过期，请刷新后再试。')
            parsed = urlparse(self.path)
            path, query = parsed.path, parse_qs(parsed.query)
            try:
                if not write:
                    return routes.get(self, path, query)
                length = int(self.headers.get('Content-Length','0'))
                if not 0 < length <= (350000 if path in ('/api/vault-note','/api/local-file','/api/engineering-document','/api/engineering-preview') else 100000):
                    return self.respond({'error':'请求大小无效'},413)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data,dict):
                    raise ValueError('请求格式无效')
                return routes.post(self, path, data)
            except RepositoryError as error:
                return self.respond({'error':str(error),'project_id':getattr(error,'project_id',None)},502)
            except (Conflict, memory.MemoryBusy) as error:
                return self.respond({'error':str(error)},409)
            except LookupError as error:
                return self.respond({'error':str(error)},404)
            except (ValueError,TypeError):
                return self.respond({'error':'请求参数无效，请检查输入与模型设置'},400)
            except TimeoutError:
                return self.respond({'error':'请求正文读取超时，请重新提交完整请求'},408)
            except Exception:
                return self.respond({'error':'本地服务暂时无法完成此操作'},500)

        def do_GET(self):
            self.dispatch()

        def do_POST(self):
            self.dispatch(True)

    class LocalHTTPServer(ThreadingHTTPServer):
        # Windows SO_REUSEADDR can bind over a live listener, unlike Unix.
        allow_reuse_address = os.name != 'nt'

        def server_bind(self):
            if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    server = LocalHTTPServer(('127.0.0.1',port),Handler)
    server.app = app
    return server


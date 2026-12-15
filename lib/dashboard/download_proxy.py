"""Ephemeral checked HTTP/CONNECT proxy for optional aria2c; no open LAN proxy."""
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import secrets
import select
import threading
from urllib.parse import urlsplit
import download_security as security


@contextmanager
def proxy():
    token=secrets.token_hex(24);password=secrets.token_hex(24)
    expected='Basic '+base64.b64encode((token+':'+password).encode()).decode()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def relay(self,remote):
            remote.settimeout(30)
            try:
                while True:
                    ready,_,_=select.select([remote,self.connection],[],[],30)
                    if not ready:return
                    for source in ready:
                        data=source.recv(65536)
                        if not data:return
                        (self.connection if source is remote else remote).sendall(data)
            finally:remote.close()
        def do_CONNECT(self):
            if self.headers.get('Proxy-Authorization')!=expected:return self.send_error(407)
            try:
                p=urlsplit('https://'+self.path)
                security.check_url('https://'+self.path)
                remote=security.connect((p.hostname,p.port or 443),timeout=30)
                self.send_response(200,'Connection established');self.end_headers();self.relay(remote)
            except Exception:self.close_connection=True
        def do_GET(self):
            if self.headers.get('Proxy-Authorization')!=expected:return self.send_error(407)
            try:
                url=security.check_url(self.path);p=urlsplit(url)
                if p.scheme!='http':return self.send_error(400)
                remote=security.connect((p.hostname,p.port or 80),timeout=30)
                path=p.path or '/'
                if p.query:path+='?'+p.query
                headers={k:v for k,v in self.headers.items() if k.lower() not in ('proxy-authorization','proxy-connection','connection','host')}
                headers.update(Host=p.netloc,Connection='close')
                request=self.command+' '+path+' HTTP/1.1\r\n'+''.join(k+': '+v+'\r\n' for k,v in headers.items())+'\r\n'
                remote.sendall(request.encode('latin1'));self.relay(remote)
            except Exception:self.close_connection=True
        do_HEAD=do_GET
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://{token}:{password}@127.0.0.1:{server.server_port}'
    finally:server.shutdown();server.server_close();thread.join()

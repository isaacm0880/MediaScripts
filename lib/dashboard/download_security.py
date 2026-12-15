"""Downloader URL guards, redacted diagnostics and opt-in desktop-secret storage."""

import http.client
import ipaddress
import json
import os
import re
import socket
from urllib.parse import urlsplit,urlunsplit

SENSITIVE=re.compile(r'(?i)(password|passwd|secret|token|cookie|authorization|signature|api.?key|session|credential)')


def display_url(value):
    try:
        p=urlsplit(value)
        return urlunsplit((p.scheme,p.hostname or '',p.path,'',''))
    except ValueError:return '[invalid URL]'


def redact(value,secrets=()):
    text=str(value)
    for secret in sorted((str(s) for s in secrets if s and len(str(s))>=3),key=len,reverse=True):text=text.replace(secret,'[redacted]')
    text=re.sub(r'https?://[^\s<>"\']+','[URL]',text,flags=re.I)
    text=re.sub(r'(?i)(authorization|cookie|password|token|secret)\s*[:=]\s*[^\r\n,;]+',r'\1=[redacted]',text)
    return text[-6000:]


def basic_url(value):
    value=str(value).strip()
    if not value or len(value)>8192 or any(ord(c)<32 for c in value):raise ValueError('Enter a valid HTTP(S) URL')
    p=urlsplit(value)
    if p.scheme.lower() not in ('http','https') or not p.hostname:raise ValueError('Only HTTP and HTTPS links are supported')
    if p.username or p.password:raise ValueError('Use a named credential profile instead of credentials in a URL')
    if p.fragment:value=urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
    return value


def test_origin(host,port):
    # Test harness only: exact loopback origin/port, never a browser preference.
    allowed=os.getenv('MEDIA_DOWNLOADER_TEST_ORIGIN','')
    if not allowed:return False
    p=urlsplit(allowed)
    return host==p.hostname and port==(p.port or (443 if p.scheme=='https' else 80)) and host in ('127.0.0.1','::1')


def addresses(host,port):
    records=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    if not records:raise ValueError('Could not resolve download host')
    if not test_origin(host,port) and any(not ipaddress.ip_address(row[4][0].split('%',1)[0]).is_global for row in records):
        raise ValueError('Private, loopback, link-local and reserved network destinations are blocked')
    return records


def check_url(value,resolve=True):
    value=basic_url(value);p=urlsplit(value);port=p.port or (443 if p.scheme=='https' else 80)
    if resolve:addresses(p.hostname,port)
    else:
        try:
            address=ipaddress.ip_address(p.hostname)
            if not address.is_global and not test_origin(p.hostname,port):raise ValueError('Private network destinations are blocked')
        except ValueError as e:
            if 'blocked' in str(e):raise
    return value


def connect(address,timeout=socket._GLOBAL_DEFAULT_TIMEOUT,source_address=None,**kwargs):
    # Resolve, validate every address, then connect directly to that pinned
    # address. TLS retains its original hostname/SNI and certificate checking.
    host,port=address;records=addresses(host,port);failure=None
    for family,kind,protocol,_,target in records:
        sock=socket.socket(family,kind,protocol)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:sock.settimeout(timeout)
            if source_address:sock.bind(source_address)
            sock.connect(target);return sock
        except OSError as exc:failure=exc;sock.close()
    raise failure or OSError('Connection failed')


def guarded_ydl(options):
    """Use yt-dlp's native urllib transport with checked redirects and pinned DNS."""
    from yt_dlp import YoutubeDL
    from yt_dlp.networking import _urllib
    class PinnedHTTP(http.client.HTTPConnection):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs);self._create_connection=connect
    class PinnedHTTPS(http.client.HTTPSConnection):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs);self._create_connection=connect
    class Handler(_urllib.HTTPHandler):
        @staticmethod
        def _make_conn_class(base,request):
            if request.headers.get('Ytdl-socks-proxy'):raise ValueError('Unrestricted proxies are not enabled')
            return PinnedHTTPS if issubclass(base,http.client.HTTPSConnection) else PinnedHTTP
        def http_request(self,request):
            check_url(request.full_url)
            return super().http_request(request)
        https_request=http_request
    class Redirect(_urllib.RedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            check_url(newurl)
            result=super().redirect_request(req,fp,code,msg,headers,newurl)
            if urlsplit(req.full_url).netloc!=urlsplit(newurl).netloc:
                result.remove_header('Authorization')
            return result
    class TransportRH(_urllib.UrllibRH):
        def _create_instance(self,proxies,cookiejar,legacy_ssl_support=None):
            import urllib.request
            base=super()._create_instance({},cookiejar,legacy_ssl_support)
            opener=urllib.request.OpenerDirector()
            for handler in base.handlers:
                if isinstance(handler,_urllib.HTTPHandler):
                    handler=Handler(context=self._make_sslcontext(legacy_ssl_support=legacy_ssl_support),source_address=self.source_address)
                elif isinstance(handler,_urllib.RedirectHandler):handler=Redirect()
                opener.add_handler(handler)
            opener.addheaders=[]
            return opener
    class Guarded(YoutubeDL):
        def urlopen(self,request):
            check_url(request if isinstance(request,str) else getattr(request,'url',getattr(request,'full_url','')))
            return super().urlopen(request)
    ydl=Guarded(dict(options,proxy='',enable_file_urls=False,hls_prefer_native=True,usenetrc=False))
    director=ydl._request_director
    original=director.handlers['Urllib']
    director.handlers.clear()
    director.add_handler(TransportRH(logger=original._logger,headers=ydl.params.get('http_headers',{}),cookiejar=ydl.cookiejar,timeout=float(options.get('socket_timeout',20))))
    return ydl


def secret_backend():
    try:
        import keyring
        backend=keyring.get_keyring()
        def secure(candidate):
            name=(type(candidate).__module__+'.'+type(candidate).__name__).lower()
            return any(word in name for word in ('secretservice','kwallet','libsecret')) and not any(word in name for word in ('plaintext','fail','null','chainer'))
        if secure(backend):return backend
        # Select only a secure desktop backend inside a default Chainer. Never
        # delegate writes to a Chainer that could choose a plaintext backend.
        for candidate in getattr(backend,'backends',[]):
            if secure(candidate) and candidate.priority>0:return candidate
        raise ValueError('A secure Secret Service/KWallet backend is required; plaintext fallback is disabled')
    except ImportError:raise ValueError('Install python-keyring with Secret Service/KWallet support to save credentials') from None


def put_secret(key,value):
    try:secret_backend().set_password('MediaScripts Downloader',key,json.dumps(value))
    except Exception as exc:raise ValueError('Could not save to the desktop keyring; no plaintext credential fallback was used') from exc


def get_secret(key):
    try:raw=secret_backend().get_password('MediaScripts Downloader',key)
    except Exception as exc:raise ValueError('Desktop keyring is locked or unavailable') from exc
    if raw is None:raise ValueError('Credential is unavailable in the desktop keyring')
    return json.loads(raw)


def delete_secret(key):
    try:secret_backend().delete_password('MediaScripts Downloader',key)
    except Exception:pass


def cookie_fd(text):
    if not hasattr(os,'memfd_create'):raise ValueError('Memory-only cookie import requires Linux memfd support')
    if len(text.encode())>4*1024*1024:raise ValueError('Cookies file exceeds 4 MiB')
    if not text.lstrip().startswith(('# Netscape HTTP Cookie File','# HTTP Cookie File')):raise ValueError('Import a Netscape cookies.txt export')
    fd=os.memfd_create('media-downloader-cookies',os.MFD_CLOEXEC);os.fchmod(fd,0o600);os.write(fd,text.encode());os.lseek(fd,0,0)
    return fd,'/proc/self/fd/'+str(fd)

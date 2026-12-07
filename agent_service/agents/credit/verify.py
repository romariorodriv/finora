"""Read-only public HTML verification. DNS pinning prevents private-network fetches."""
import asyncio
import http.client
import ipaddress
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import urlsplit
from datetime import datetime, timezone
from .evidence import extract_evidence

MAX_BYTES=524288
class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template","noscript"): self.hidden+=1
        if tag in ("p","div","li","br","section","h1","h2","h3","tr"): self.parts.append("\n")
    def handle_endtag(self,tag):
        if tag in ("script","style","template","noscript") and self.hidden: self.hidden-=1
        if tag in ("p","div","li","section","tr"): self.parts.append("\n")
    def handle_data(self,data):
        if not self.hidden: self.parts.append(data)

def target(url):
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443) or p.query or p.fragment:
        raise ValueError("Unsafe URL")
    host=p.hostname
    try: ipaddress.ip_address(host)
    except ValueError: pass
    else: raise ValueError("IP literal")
    if "." not in host or not host.isascii() or len(host)>253:
        raise ValueError("Invalid host")
    path=p.path or "/"
    from urllib.parse import unquote
    if any(x in unquote(path).lower() for x in ("login","registro","register","solicitud","apply","submit","auth","otp","pago","contrat","signup","session","logout","confirm","acept","consent","delete","reset")):
        raise ValueError("Non-public product path")
    return host,path

def public_addresses(host):
    addresses={x[4][0] for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in addresses):
        raise ValueError("Non-public address")
    return sorted(addresses)

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,ip):
        super().__init__(host,443,timeout=5,context=ssl.create_default_context())
        self.ip=ip
    def connect(self):
        raw=socket.create_connection((self.ip,443),timeout=self.timeout)
        try: self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except BaseException:
            raw.close()
            raise

def fetch(url):
    host,path=target(url)
    ip=public_addresses(host)[0]
    conn=PinnedHTTPS(host,ip)
    try:
        conn.request("GET",path,headers={"User-Agent":"Sarela public credit research","Accept":"text/html","Accept-Encoding":"identity"})
        response=conn.getresponse()
        if response.status!=200 or "text/html" not in response.getheader("Content-Type","").lower() or response.getheader("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Unsupported response")
        # Never follow redirects, execute scripts or submit forms.
        data=response.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES: raise ValueError("Response too large")
        parser=Text()
        parser.feed(data.decode("utf-8",errors="replace"))
        return extract_evidence(" ".join(parser.parts)[:60000],url)
    finally: conn.close()

async def verify(lead):
    url=lead["url"]
    host=lead.get("host") or urlsplit(url).hostname
    result={"bank":host,"url":url,"status":"ERROR","fields":[]}
    try:
        evidence=await asyncio.wait_for(asyncio.to_thread(fetch,url),timeout=9)
        result.update(status="CHANNEL_REVIEW_REQUIRED",public_evidence=evidence,observed_at=datetime.now(timezone.utc).isoformat())
    except Exception:
        pass
    return result

"""One policy for public browser destinations and direct HTTPS transport."""
import http.client
import ipaddress
import re
import socket
import ssl
from time import monotonic
from .institution_domains import same_institution
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_SENSITIVE_PATH = re.compile(
    r"login|registro|register|solicitud|apply|submit|auth|otp|pago|contrat|signup|"
    r"session|logout|confirm|acept|consent|delete|reset", re.I
)
_UNSAFE_RESOURCE = re.compile(
    r"(?:^|/)(?:crear|create|enviar|send|save|guardar|update|actualizar|remove|eliminar|"
    r"execute|ejecutar|activate|activar|unsubscribe|download|descarga)(?:[/._-]|$)|"
    r"\.(?:pdf|zip|exe|msi|dmg|docx?|xlsx?|csv)(?:$|/)|(?<!\d)\d{8,}(?!\d)", re.I
)


def target(url):
    if not isinstance(url, str) or len(url) > 1000 or re.search(r"[\\\x00-\x20\x7f]", url):
        raise ValueError("Invalid URL")
    parts = urlsplit(url)
    host, path = parts.hostname, parts.path or "/"
    if (parts.scheme != "https" or not host or not _HOST.fullmatch(host)
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or parts.query or parts.fragment):
        raise ValueError("Unsafe URL")
    decoded = unquote(path)
    if ("%" in decoded or _SENSITIVE_PATH.search(decoded) or _UNSAFE_RESOURCE.search(decoded)
            or re.search(r"[\\\x00-\x1f]", decoded)):
        raise ValueError("Restricted path")
    return host, path


def public_request_allowed(url, origin, method):
    try:
        return method in ("GET", "HEAD") and target(url)[0] == target(origin)[0]
    except ValueError:
        return False


def allowed_link(url, origin):
    try:
        return url != origin and same_institution(target(url)[0], target(origin)[0])
    except ValueError:
        return False


def public_citation(url):
    """Discard fragment and opt-in marketing parameters, never send their values."""
    if not isinstance(url, str) or len(url) > 1000 or re.search(r"[\\\x00-\x20\x7f]", url):
        raise ValueError("DESTINATION_REJECTED")
    parts = urlsplit(url)
    params = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=24)
    if any(not (key.lower().startswith("utm_") or key.lower() in {"gclid", "fbclid", "msclkid"})
           for key, _ in params) or (parts.query and not params):
        raise ValueError("UNSUPPORTED_QUERY")
    host, path = target(parts._replace(query="", fragment="").geturl())
    return f"https://{host}{path}"


def redirect_target(source, location, origin):
    if not location:
        raise ValueError("REDIRECT_BLOCKED")
    destination = public_citation(urljoin(source, location))
    left, right = target(destination)[0], target(origin)[0]
    if not (same_institution(left, right) or left.removeprefix("www.") == right.removeprefix("www.")):
        raise ValueError("REDIRECT_BLOCKED")
    return destination


def public_addresses(host):
    addresses = {answer[4][0] for answer in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    for value in addresses:
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast:
            raise ValueError("Non-public address")
    if not addresses:
        raise ValueError("No address")
    return sorted(addresses, key=lambda value: (ipaddress.ip_address(value).version, value))


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, 443, timeout=4, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        raw = socket.create_connection((self.ip, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def fetch_public(url, origin, method, ip):
    """Do not forward browser headers, credentials, cookies or request bodies."""
    if not public_request_allowed(url, origin, method):
        raise ValueError("Destination outside policy")
    host, path = target(url)
    connection = PinnedHTTPS(host, ip)
    try:
        connection.request(method, path, headers={
            "User-Agent": "Sarela public research",
            "Accept-Encoding": "identity",
            "Connection": "close",
        })
        response = connection.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return response.status, {"location": response.getheader("Location", "")}, b""
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("UNSUPPORTED_ENCODING")
        deadline = monotonic() + 6
        body = bytearray()
        while len(body) <= 1_000_000:
            if monotonic() >= deadline:
                raise TimeoutError("Response time limit")
            block = response.read1(min(64_000, 1_000_001 - len(body)))
            if not block:
                break
            body.extend(block)
        if len(body) > 1_000_000:
            raise ValueError("RESOURCE_TOO_LARGE")
        headers = {
            key.lower(): value for key, value in response.getheaders() if key.lower() in {
                "content-type", "content-security-policy", "x-content-type-options", "x-frame-options"
            }
        }
        return response.status, headers, bytes(body)
    finally:
        connection.close()

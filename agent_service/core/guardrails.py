"""Read-only link policy. New destinations require explicit review."""
from urllib.parse import urlsplit, unquote

def allowed_link(url, origin):
    try:
        a,b=urlsplit(url),urlsplit(origin)
        path=unquote(a.path).lower()
        return (a.scheme=="https" and a.netloc==b.netloc and not a.username
            and not a.query and not a.fragment and a.path!=b.path
            and any(word in path for word in ("prestam","credit","crédit","requisit"))
            and not any(word in path for word in
                ("login","registro","register","solicitud","apply","submit","auth","otp","pago","contrat","signup","session","logout","confirm","acept","consent","delete","reset")))
    except ValueError:
        return False

def public_request_allowed(url, origin, method):
    """Strict HTTPS host allowlist, no writes, no IP literals or custom ports."""
    try:
        a,b=urlsplit(url),urlsplit(origin)
        return (method.upper() in ("GET","HEAD") and a.scheme=="https"
                and a.hostname==b.hostname and a.hostname is not None
                and a.port in (None,443) and not a.username and not a.password)
    except (ValueError,AttributeError):
        return False

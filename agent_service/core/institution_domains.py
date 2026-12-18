"""Technical public-site grouping, not proof of a legal institution's identity.

Use the packaged Public Suffix List (including private hosting suffixes), without
network updates. No lender allowlist. A common site only permits bounded public
read-only navigation; it never authorizes personal data disclosure.
"""
import re

from tldextract import TLDExtract

_extract = TLDExtract(cache_dir=None, suffix_list_urls=(), include_psl_private_domains=True)
_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def site_key(host):
    if not isinstance(host, str) or not _HOST.fullmatch(host.lower()):
        return None
    host = host.lower()
    parts = _extract(host)
    if parts.suffix:
        return f"{parts.domain}.{parts.suffix}" if parts.domain else None
    # Unknown/test suffix: allow exact DNS host (and www alias), not siblings.
    return host.removeprefix("www.")


def same_public_site(left, right):
    root = site_key(left)
    return bool(root and root == site_key(right))

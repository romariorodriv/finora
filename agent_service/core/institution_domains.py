"""Reviewed institution DNS roots; not a permit to transmit personal data.

Keep this list explicit: never infer ownership from a public suffix or a
similar-looking hostname. Public discovery can visit observed subdomain links.
"""
ROOTS = frozenset({"viabcp.com", "interbank.pe", "bbva.pe", "scotiabank.com.pe",
                   "mibanco.com.pe", "cajaarequipa.pe"})


def institution_root(host):
    return next((root for root in ROOTS if host == root or host.endswith("." + root)), None)


def same_institution(left, right):
    root = institution_root(left)
    return left == right or bool(root and institution_root(right) == root)

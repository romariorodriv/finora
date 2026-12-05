"""Search Console API adapter. Credentials are provided externally through ADC."""
from urllib.parse import quote
from datetime import date

PROPERTY = "sc-domain:sarelaapp.com"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

class SearchConsole:
    def __init__(self, session=None):
        if session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            credentials, _ = google.auth.default(scopes=[SCOPE])
            session = AuthorizedSession(credentials)
        self.session = session

    def query(self, start, end, dimensions=()):
        if date.fromisoformat(start) > date.fromisoformat(end):
            raise ValueError("Invalid date range")
        url = "https://www.googleapis.com/webmasters/v3/sites/" + quote(PROPERTY, safe="") + "/searchAnalytics/query"
        body = {"startDate": start, "endDate": end, "dimensions": list(dimensions),
                "type": "web", "dataState": "final", "rowLimit": 25000}
        # Cap work and explicitly report possible incomplete coverage.
        rows = []
        for offset in (0, 25000):
            response = self.session.post(url, json={**body, "startRow": offset}, timeout=30)
            response.raise_for_status()
            batch = response.json().get("rows", [])
            rows.extend(batch)
            if len(batch) < body["rowLimit"]:
                return {"rows": rows, "row_cap_reached": False}
        return {"rows": rows, "row_cap_reached": True}

"""One API URL controls both the client and repository links."""

import os
from urllib.parse import urlsplit, urlunsplit


def api_url():
    default = "https://zenodo.org" if os.getenv("FLASK_ENV") == "production" else "https://sandbox.zenodo.org"
    value = (os.getenv("ZENODO_API_URL") or f"{default}/api/deposit/depositions").strip().rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("ZENODO_API_URL must be an HTTP(S) base URL without query or fragment")
    return value


def record_url(deposition_id):
    base = api_url()
    parsed = urlsplit(base)
    if parsed.hostname in ("zenodo.org", "sandbox.zenodo.org") and parsed.path == "/api/deposit/depositions":
        return urlunsplit((parsed.scheme, parsed.netloc, f"/records/{int(deposition_id)}", "", ""))
    path = f"{parsed.path}/{int(deposition_id)}"
    # The Docker client's loopback address is not the browser's address.
    # Local Fakenodo lives in this same app, exposed through nginx or Flask.
    if parsed.hostname in ("127.0.0.1", "localhost", "web") and parsed.path.startswith("/fakenodo/"):
        return path
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))

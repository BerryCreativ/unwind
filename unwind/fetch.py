"""HTTP access with an evidence ledger. In mock mode, recorded responses in fixtures/ are replayed."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fixture_key(source, path, params=None, body=None):
    raw = json.dumps([source, path, sorted((params or {}).items()), body], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


class FetchError(Exception):
    pass


class Fetcher:
    """source is 'coingecko', 'solana-rpc' or 'jupiter'. path is the logical endpoint (no host, no key)."""

    def __init__(self, settings, record=False, fixtures_dir=FIXTURES):
        self.s = settings
        self.record = record
        self.dir = fixtures_dir
        self.ledger = []

    def _log(self, source, label, status, fetched_at, digest):
        eid = f"E{len(self.ledger) + 1}"
        self.ledger.append({"id": eid, "source": source, "endpoint": label, "status": status,
                            "fetched_at": fetched_at, "mode": self.s.mode, "sha256": digest})
        return eid

    def get(self, source, path, params=None, body=None):
        """Returns (json, evidence_id)."""
        key = fixture_key(source, path, params, body)
        label = path + ("?" + urllib.parse.urlencode(sorted(params.items())) if params else "")
        if source == "solana-rpc" and body:
            label = "rpc " + body.get("method", "") + " " + json.dumps(body.get("params", [])[:1])
        fpath = os.path.join(self.dir, key + ".json")
        if self.s.mode == "mock":
            if not os.path.exists(fpath):
                raise FetchError(f"no recorded response for {label} (mock mode covers sample_positions.csv only)")
            with open(fpath, encoding="utf-8") as fh:
                rec = json.load(fh)
            eid = self._log(source, label, rec["status"], rec["recorded_at"] + " (recorded)", rec["sha256"])
            if rec["status"] != 200:
                raise FetchError(f"{label}: HTTP {rec['status']}")
            return rec["data"], eid
        if source == "coingecko":
            url = self.s.cg_base + path
            headers = self.s.cg_headers()
        elif source == "coingecko-core":
            if self.s.mode == "public":
                raise FetchError("aggregated prices need a CoinGecko key (public mode uses onchain prices)")
            url = self.s.cg_base.replace("/onchain", "") + path
            headers = self.s.cg_headers()
        elif source == "solana-rpc":
            url = self.s.rpc_url
            headers = {"content-type": "application/json", "user-agent": "unwind/0.1"}
        else:
            url = self.s.jupiter_url
            headers = {"accept": "application/json", "user-agent": "unwind/0.1"}
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        status, payload = None, None
        for attempt in range(4):
            req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    status, payload = r.status, json.loads(r.read().decode())
                break
            except urllib.error.HTTPError as e:
                status = e.code
                try:
                    payload = json.loads(e.read().decode())
                except Exception:
                    payload = None
                if e.code in (429, 500, 502, 503) and attempt < 3:
                    time.sleep(2 + attempt * 4)
                    continue
                break
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 3:
                    time.sleep(2)
                    continue
                raise FetchError(self.s.redact(f"{label}: {e}"))
        fetched = _now()
        text = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        if self.record:
            os.makedirs(self.dir, exist_ok=True)
            with open(fpath, "w", encoding="utf-8") as fh:
                json.dump({"source": source, "endpoint": label, "status": status, "recorded_at": fetched,
                           "sha256": digest, "data": payload}, fh)
        eid = self._log(source, label, status, fetched, digest)
        if status != 200:
            raise FetchError(f"{label}: HTTP {status}")
        return payload, eid

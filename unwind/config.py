"""Settings from the environment (and an optional .env file). Keys are never printed or written to disk."""
import os
import re
from dataclasses import dataclass, field


def _load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _read_file(path):
    path = os.path.expanduser(path)
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


@dataclass
class Settings:
    mode: str = "mock"            # mock | live | public
    tier: str = "pro"             # pro | demo (live mode only)
    api_key: str = field(default="", repr=False)
    rpc_url: str = field(default="", repr=False)
    jupiter_url: str = "https://lite-api.jup.ag/swap/v1/quote"

    @property
    def cg_base(self):
        if self.mode == "public":
            return "https://api.geckoterminal.com/api/v2"
        if self.tier == "demo":
            return "https://api.coingecko.com/api/v3/onchain"
        return "https://pro-api.coingecko.com/api/v3/onchain"

    def cg_headers(self):
        h = {"accept": "application/json", "user-agent": "unwind/0.1"}
        if self.mode == "live" and self.api_key:
            h["x-cg-demo-api-key" if self.tier == "demo" else "x-cg-pro-api-key"] = self.api_key
        return h

    def redact(self, text):
        text = str(text)
        for secret in (self.api_key, self.rpc_url):
            if secret:
                text = text.replace(secret, "[redacted]")
        return re.sub(r"(api-key=)[^&\s]+", r"\1[redacted]", text)


def load_settings(mode=None):
    _load_dotenv()
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    key_file = os.environ.get("COINGECKO_API_KEY_FILE", "").strip()
    if not key and key_file:
        key = _read_file(key_file)
    tier = os.environ.get("COINGECKO_API_TIER", "pro").strip().lower() or "pro"
    if tier == "analyst":
        tier = "pro"
    forced = (mode or os.environ.get("UNWIND_MODE", "")).strip().lower()
    if forced in ("mock", "live", "public"):
        m = forced
    else:
        m = "live" if key else "mock"
    if m == "live" and not key:
        raise SystemExit("live mode needs COINGECKO_API_KEY or COINGECKO_API_KEY_FILE (or use --mode public)")
    rpc = os.environ.get("SOLANA_RPC_URL", "").strip()
    rpc_key_file = os.environ.get("SOLANA_RPC_KEY_FILE", "").strip()
    if not rpc and rpc_key_file:
        rpc = "https://mainnet.helius-rpc.com/?api-key=" + _read_file(rpc_key_file)
    if not rpc:
        rpc = "https://api.mainnet-beta.solana.com"
    return Settings(mode=m, tier=tier, api_key=key, rpc_url=rpc)

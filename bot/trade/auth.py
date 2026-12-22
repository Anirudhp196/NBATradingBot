"""API credentials and request signing for real venues.

Keys never live in the project folder, which gets copied, synced and shared. Keep them
in ~/.prop-edge/ with owner-only permissions (chmod 700 the folder, 600 the files):

  ~/.prop-edge/kalshi-demo.json          {"key_id": "<key id>", "private_key": "~/.prop-edge/kalshi-demo.pem"}
  ~/.prop-edge/kalshi-prod.json          the same for the real-money account
  ~/.prop-edge/polymarket_us-prod.json   {"key_id": "<key id>", "secret": "<base64 secret key>"}

or set environment variables {VENUE}_{ENV}_KEY_ID plus {VENUE}_{ENV}_PRIVATE_KEY (a path)
or {VENUE}_{ENV}_SECRET, e.g. KALSHI_DEMO_KEY_ID, POLYMARKET_US_PROD_SECRET.

Kalshi gives a PEM private key file (Ed25519 by default, or RSA). Polymarket US gives a
base64 Ed25519 secret, shown once; its first 32 bytes are the signing seed.

Signing needs the `cryptography` package, imported only here and only when a real
venue is used; research, paper trading and the UI keep to the standard library.
"""
import base64
import json
import os
import stat
from dataclasses import dataclass

from ..net import ROOT

CRED_DIR = os.path.expanduser("~/.prop-edge")


class CredentialError(Exception):
    pass


@dataclass
class Creds:
    venue: str
    env: str
    key_id: str
    key_path: str = ""     # PEM file (Kalshi)
    secret: str = ""       # base64 seed (Polymarket US)

    def __repr__(self):    # never print a secret by accident
        return f"Creds({self.venue}, {self.env}, key_id={self.key_id[:6]}..., path={self.key_path or '-'})"


def _check_file(path):
    path = os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise CredentialError(f"key file not found: {path}")
    if os.path.commonpath([path, os.path.realpath(ROOT)]) == os.path.realpath(ROOT):
        raise CredentialError(f"{path} is inside the project folder; move it to {CRED_DIR}")
    if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise CredentialError(f"{path} is readable by other users; run: chmod 600 '{path}'")
    return path


def load(venue, env):
    """Credentials for venue ("kalshi") and env ("demo" | "prod"), or a CredentialError saying what is missing."""
    pre = f"{venue.upper()}_{env.upper()}_"
    key_id, key_path, secret = (os.environ.get(pre + k) for k in ("KEY_ID", "PRIVATE_KEY", "SECRET"))
    cfg = os.path.join(CRED_DIR, f"{venue}-{env}.json")
    if not (key_id and (key_path or secret)) and os.path.exists(cfg):
        with open(_check_file(cfg)) as f:
            d = json.load(f)
        key_id, key_path, secret = d.get("key_id"), d.get("private_key"), d.get("secret")
    if not (key_id and (key_path or secret)):
        raise CredentialError(f"no {venue} {env} credentials: create {cfg} or set {pre}KEY_ID and "
                              f"{pre}PRIVATE_KEY or {pre}SECRET (see bot/trade/auth.py)")
    return Creds(venue, env, key_id, _check_file(key_path) if key_path else "", secret or "")


def _crypto():
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
    except ImportError:
        raise CredentialError("signing needs the cryptography package: python3 -m pip install cryptography")
    return hashes, serialization, padding, rsa, ed25519


def private_key(creds):
    """Signing key from a PEM file (Kalshi: Ed25519 or RSA) or a base64 Ed25519 seed (Polymarket US)."""
    _, serialization, _, _, ed25519 = _crypto()
    if creds.secret:
        return ed25519.Ed25519PrivateKey.from_private_bytes(base64.b64decode(creds.secret)[:32])
    with open(creds.key_path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def sign(key, message: bytes) -> str:
    """Base64 signature: RSA-PSS with SHA-256 (salt = digest length) for RSA keys, plain Ed25519 otherwise."""
    hashes, _, padding, rsa, ed25519 = _crypto()
    if isinstance(key, rsa.RSAPrivateKey):
        sig = key.sign(message, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                       hashes.SHA256())
    elif isinstance(key, ed25519.Ed25519PrivateKey):
        sig = key.sign(message)
    else:
        raise CredentialError(f"unsupported key type {type(key).__name__}")
    return base64.b64encode(sig).decode()

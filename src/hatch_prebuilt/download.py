"""Downloading files and checking that they are the files we expect."""

from __future__ import annotations

import base64
import hashlib
import re
import sys
import time
import urllib.request
from pathlib import Path

USER_AGENT = "hatch-prebuilt (https://github.com/cpp-linter/hatch-prebuilt)"


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def http_get(url: str, *, attempts: int = 4) -> bytes:
    """Download url, retrying network errors with a growing pause."""
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as resp:
                return resp.read()
        except OSError as exc:  # URLError, timeouts, resets
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"failed to download {url}: {last_error}")


def cached_download(url: str, path: Path) -> bytes:
    """Download url to path once; later calls read path."""
    if not path.is_file():
        log(f"downloading {url}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(http_get(url))
    return path.read_bytes()


def check_sha512(data: bytes, expected: str, label: str) -> None:
    digest = hashlib.sha512(data).hexdigest()
    if digest != expected.lower():
        raise ValueError(f"{label}: SHA-512 {digest} does not match {expected}")
    log(f"  SHA-512 OK: {label}")


def verify_minisign(data: bytes, file_name: str, minisig: bytes, public_key: str) -> str:
    """Check a minisign signature of data; return its trusted comment.

    Needs the `cryptography` package (the `minisign` extra).
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = base64.b64decode(public_key)
    if len(key) != 42 or key[:2] != b"Ed":
        raise ValueError("bad minisign public key")
    key_id, verifier = key[2:10], Ed25519PublicKey.from_public_bytes(key[10:])

    lines = minisig.decode("utf-8").splitlines()
    if len(lines) < 4 or not lines[2].startswith("trusted comment: "):
        raise ValueError(f"{file_name}: malformed .minisig file")
    sig = base64.b64decode(lines[1])
    if len(sig) != 74:
        raise ValueError(f"{file_name}: malformed signature")
    algorithm, sig_key_id, signature = sig[:2], sig[2:10], sig[10:]
    if sig_key_id != key_id:
        raise ValueError(f"{file_name}: signed with an unknown key")
    if algorithm == b"ED":  # prehashed, the minisign default since 0.11
        message = hashlib.blake2b(data, digest_size=64).digest()
    elif algorithm == b"Ed":
        message = data
    else:
        raise ValueError(f"{file_name}: unknown signature algorithm")

    trusted_comment = lines[2][len("trusted comment: ") :]
    global_signature = base64.b64decode(lines[3])
    try:
        verifier.verify(signature, message)
        verifier.verify(global_signature, signature + trusted_comment.encode())
    except InvalidSignature:
        raise ValueError(f"{file_name}: BAD SIGNATURE") from None

    # The trusted comment names the signed file; make sure it was not swapped.
    match = re.search(r"(?:^|\t)file:([^\t]+)", trusted_comment)
    if match and match.group(1) != file_name:
        raise ValueError(f"{file_name}: signature is for {match.group(1)!r}, not this file")
    log(f"  signature OK: {file_name}")
    return trusted_comment

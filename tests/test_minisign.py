import base64
import hashlib

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hatch_prebuilt import verify_minisign

KEY_ID = b"12345678"


def keypair():
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return private, base64.b64encode(b"Ed" + KEY_ID + raw).decode()


def sign(private, data: bytes, file_name: str, *, prehashed: bool = True) -> bytes:
    message = hashlib.blake2b(data, digest_size=64).digest() if prehashed else data
    signature = private.sign(message)
    trusted = f"timestamp:1700000000\tfile:{file_name}\thashed"
    global_signature = private.sign(signature + trusted.encode())
    algorithm = b"ED" if prehashed else b"Ed"
    return (
        "untrusted comment: signature from minisign secret key\n"
        f"{base64.b64encode(algorithm + KEY_ID + signature).decode()}\n"
        f"trusted comment: {trusted}\n"
        f"{base64.b64encode(global_signature).decode()}\n"
    ).encode()


@pytest.mark.parametrize("prehashed", [True, False])
def test_good_signature(prehashed):
    private, public = keypair()
    sig = sign(private, b"data", "tool.tar.gz", prehashed=prehashed)
    assert "file:tool.tar.gz" in verify_minisign(b"data", "tool.tar.gz", sig, public)


def test_bad_signature():
    private, public = keypair()
    sig = sign(private, b"data", "tool.tar.gz")
    with pytest.raises(ValueError, match="BAD SIGNATURE"):
        verify_minisign(b"other data", "tool.tar.gz", sig, public)


def test_other_key():
    private, _ = keypair()
    _, other_public = keypair()
    sig = sign(private, b"data", "tool.tar.gz")
    with pytest.raises(ValueError, match="BAD SIGNATURE"):
        verify_minisign(b"data", "tool.tar.gz", sig, other_public)


def test_swapped_file():
    private, public = keypair()
    sig = sign(private, b"data", "old.tar.gz")
    with pytest.raises(ValueError, match="signature is for 'old.tar.gz'"):
        verify_minisign(b"data", "new.tar.gz", sig, public)


def test_malformed(tmp_path):
    private, public = keypair()
    good = sign(private, b"data", "tool.tar.gz").decode().splitlines()
    with pytest.raises(ValueError, match="bad minisign public key"):
        verify_minisign(b"data", "tool.tar.gz", b"", base64.b64encode(b"xx").decode())
    with pytest.raises(ValueError, match="malformed .minisig"):
        verify_minisign(b"data", "tool.tar.gz", b"untrusted comment: x\n", public)
    short = "\n".join([good[0], base64.b64encode(b"ED1234").decode(), *good[2:]]).encode()
    with pytest.raises(ValueError, match="malformed signature"):
        verify_minisign(b"data", "tool.tar.gz", short, public)
    raw = base64.b64decode(good[1])
    for sig, error in (
        (raw[:2] + b"87654321" + raw[10:], "unknown key"),
        (b"XX" + raw[2:], "unknown signature algorithm"),
    ):
        lines = "\n".join([good[0], base64.b64encode(sig).decode(), *good[2:]]).encode()
        with pytest.raises(ValueError, match=error):
            verify_minisign(b"data", "tool.tar.gz", lines, public)

"""Generate a *new* installation's credentials outside the checkout, without echoing secrets."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets

from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec


def init(dest: Path):
    dest = dest.expanduser().resolve()
    if os.name != "posix":
        raise SystemExit("Run on a trusted Linux machine with POSIX permissions.")
    if dest.is_relative_to(Path(__file__).resolve().parents[1]):
        raise SystemExit("Choose a new, private directory outside this checkout.")
    dest.mkdir(mode=0o700, exist_ok=False)
    net = dest / "server" / "vesta-net"
    client = dest / "client"
    net.mkdir(mode=0o700, parents=True)
    client.mkdir(mode=0o700)

    def save(path, body):
        with open(
            path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)
        ) as f:
            f.write(body if isinstance(body, bytes) else body.encode())

    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(
        ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption()
    )
    public = key.public_key().public_bytes(
        ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
    )
    save(net / "web-admin.pub", public)
    save(
        client / "web-admin.txt",
        "vesta-admin-v1." + base64.urlsafe_b64encode(private).decode().rstrip("="),
    )
    owner = "vesta-iphone-v1." + secrets.token_urlsafe(32)
    save(client / "iphone-admin.txt", owner)
    save(net / "iphone-owner.sha256", hashlib.sha256(owner.encode()).hexdigest())
    phone, worker, pc = (secrets.token_urlsafe(32) for _ in range(3))
    save(net / "worker", worker)
    save(net / "pc", pc)
    save(net.parent / "vesta-voice-auth", json.dumps(dict(phone=phone, worker=worker)))
    save(client / "phone.txt", phone)
    save(client / "pc-token.txt", pc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    init(parser.parse_args().directory)
    print("Created separate server and client files. Keep both private.")

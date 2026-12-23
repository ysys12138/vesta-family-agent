import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
import webadmin
from init_identity import init


class Identity(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            init(site)
            with self.assertRaises(FileExistsError):
                init(site)
            private = site / "client"
            net = site / "server/vesta-net"
            for f in site.rglob("*"):
                if f.is_file():
                    self.assertEqual(f.stat().st_mode & 0o077, 0)
            mobile = (private / "iphone-admin.txt").read_bytes()
            self.assertEqual(
                (net / "iphone-owner.sha256").read_text(),
                hashlib.sha256(mobile).hexdigest(),
            )
            auth = json.loads((net.parent / "vesta-voice-auth").read_text())
            self.assertEqual(auth["worker"], (net / "worker").read_text())
            self.assertNotEqual(auth["phone"], mobile.decode())
            self.assertEqual(
                (private / "pc-token.txt").read_bytes(), (net / "pc").read_bytes()
            )
            a = webadmin.Admin(net / "web-admin.pub", site / "sessions.db")
            raw = (private / "web-admin.txt").read_text().split(".")[1]
            key = serialization.load_der_private_key(
                base64.urlsafe_b64decode(raw + "==="), None
            )
            nonce = a.issue()
            proof = f"VESTA-ADMIN-V1\n{webadmin.ORIGIN}\n{nonce}\n0".encode()
            sig = key.sign(proof, ec.ECDSA(hashes.SHA256()))
            r, s = utils.decode_dss_signature(sig)
            wire = base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
            msg = dict(challenge=nonce, signature=wire.decode(), remember=False)
            self.assertTrue(a.login(msg))
            self.assertIsNone(a.login(msg))

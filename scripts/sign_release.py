"""Sign SHA256SUMS.txt with the Ed25519 release key from ED25519_PRIVATE_KEY_HEX.

Usage (CI):  python scripts/sign_release.py dist/SHA256SUMS.txt dist/SHA256SUMS.txt.sig
The matching public key (hex) must be embedded in stoic_overseer/updater.py as
RELEASE_PUBLIC_KEY_HEX before building the release.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: sign_release.py <data-file> <signature-file>", file=sys.stderr)
        return 2
    key_hex = os.environ.get("ED25519_PRIVATE_KEY_HEX", "").strip()
    if not key_hex:
        print("ED25519_PRIVATE_KEY_HEX is not set; skipping signature.", file=sys.stderr)
        return 1
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(key_hex))
    data = Path(sys.argv[1]).read_bytes()
    sig = key.sign(data)
    Path(sys.argv[2]).write_bytes(sig)
    print(f"Signed {sys.argv[1]} -> {sys.argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

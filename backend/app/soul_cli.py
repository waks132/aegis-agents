"""Offline designer tool to seal a private soul prompt into an encrypted vault.

The plaintext soul never enters the repository. The designer runs this locally:

    python -m app.soul_cli seal --in my_kairos_soul.txt --out ~/.aegis/soul.vault
    # (prompts for a passphrase; or pass --passphrase)

Then point the app at it:  SOUL_VAULT_PATH=~/.aegis/soul.vault

Honesty note: see app/core/soul.py — on a user-controlled machine the decrypted text is
recoverable by a determined attacker. This protects against casual inspection, not the
device owner.
"""
from __future__ import annotations

import argparse
import getpass
from pathlib import Path

from app.core.soul import seal


def main() -> None:
    parser = argparse.ArgumentParser(description="Seal a soul prompt into an encrypted vault.")
    sub = parser.add_subparsers(dest="command", required=True)

    seal_cmd = sub.add_parser("seal", help="Encrypt a plaintext soul file into a vault.")
    seal_cmd.add_argument("--in", dest="infile", required=True, help="Plaintext soul prompt file")
    seal_cmd.add_argument("--out", dest="outfile", required=True, help="Destination .vault file")
    seal_cmd.add_argument("--passphrase", default=None, help="Designer passphrase (prompted if omitted)")

    args = parser.parse_args()
    if args.command == "seal":
        plaintext = Path(args.infile).read_text(encoding="utf-8")
        passphrase = args.passphrase or getpass.getpass("Designer passphrase: ")
        blob = seal(plaintext, passphrase=passphrase)
        out = Path(args.outfile).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(blob)
        print(f"Sealed soul -> {out}  ({len(blob)} bytes). Keep the passphrase safe.")


if __name__ == "__main__":
    main()

"""Make the Ed25519 key pair for licences. Prints the two values to paste into the service's secret settings.

Run once on the owner's machine: python3 tools/make_licence_keys.py
Never commit the output. LICENCE_SIGNING_KEY stays secret; LICENCE_PUBLIC_KEY can be shipped in SDKs.
"""

import secrets

from yq_platform.licence import new_keypair

if __name__ == "__main__":
    priv, pub = new_keypair()
    print("LICENCE_SIGNING_KEY=" + priv)
    print("LICENCE_PUBLIC_KEY=" + pub)
    print("TOKEN_SECRET=" + secrets.token_urlsafe(48))
    print("GAS_SECRET=" + secrets.token_urlsafe(32))

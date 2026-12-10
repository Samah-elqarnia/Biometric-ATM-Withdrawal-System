"""Sonde executee DANS le conteneur backend (python - '<json>' < backend_probe.py).

Elle permet aux tests d'integration d'envoyer au backend des requetes DAB forgees
(signature invalide, nonce rejoue, horodatage expire...) sans que le secret du DAB
ne quitte le conteneur : il est lu dans l'environnement du conteneur (ATM_KEYS) et
n'est jamais affiche. Aucune dependance hors du depot ; donnees de TEST uniquement.
"""
import json
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request

spec = json.loads(sys.argv[1])
cmd = spec["cmd"]

if cmd == "mint":
    # Jeton du personnel (ttl negatif = deja expire) signe avec JWT_SECRET du conteneur.
    from security.authentication.jwt_handler import create_token

    print(create_token(spec["sub"], spec["role"], ttl_seconds=int(spec["ttl"])))
    sys.exit(0)

from security.authentication.atm_auth import sign_request  # noqa: E402
from security.config import atm_secrets  # noqa: E402
from security.transaction_security.transaction_integrity import (  # noqa: E402
    sign_digest, transaction_digest,
)

atm_id, atm_secret = next(iter(atm_secrets().items()))
path = spec["path"]
body = spec.get("body", "").encode()
ts = str(int(time.time()) + int(spec.get("ts_offset", 0)))
nonce = spec.get("nonce") or secrets.token_hex(24)
headers = {"Content-Type": spec.get("content_type", "application/json")}
mode = spec.get("sig", "valid")
if mode != "absent":
    signature = sign_request(atm_secret, atm_id, ts, nonce, "POST", path, body)
    if mode == "invalid":
        signature = ("0" if signature[0] != "0" else "1") + signature[1:]
    headers.update({
        "X-ATM-ID": atm_id, "X-ATM-Timestamp": ts, "X-ATM-Nonce": nonce,
        "X-ATM-Signature": signature,
    })
tx = spec.get("tx_sign")
if tx:
    digest = transaction_digest(kind="withdrawal", atm_id=atm_id, **tx)
    headers["X-Transaction-Signature"] = sign_digest(atm_secret, digest)

# Le backend ne sert plus que du HTTPS (TLS interne) : certificat verifie contre l'AC interne
# (nom de service « backend »), jamais sans verification.
context = ssl.create_default_context(cafile="/tls/ca.crt")
results = []
for _ in range(int(spec.get("repeat", 1))):
    request = urllib.request.Request(
        "https://backend:8000" + path, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20, context=context) as response:
            results.append({"status": response.status, "body": response.read().decode()})
    except urllib.error.HTTPError as exc:
        results.append({"status": exc.code, "body": exc.read().decode()})
print(json.dumps(results))

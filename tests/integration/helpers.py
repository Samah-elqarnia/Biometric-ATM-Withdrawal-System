"""Outils communs des tests d'integration (pile Docker Compose reelle, donnees FICTIVES).

Tout passe par https://localhost:8443 avec le certificat de TEST (deploy/nginx/certs/ca.crt) :
jamais verify=False. PostgreSQL et le backend ne sont atteints que par `docker compose exec`
(projet atmdemo), pour les etats de base et les requetes DAB forgees. Aucun secret n'est
affiche : ils sont lus dans .env (ou restent dans les conteneurs).
"""
from __future__ import annotations

import io
import json
import re
import secrets
import subprocess
import time
import urllib.parse
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
PROBE = Path(__file__).with_name("backend_probe.py")
PROJECT = "atmdemo"


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        values[key.strip()] = raw.strip().strip("'")
    return values


@lru_cache(maxsize=None)
def capture(identity: int, capture_no: int, modality: str) -> bytes:
    """Capture SYNTHETIQUE reproductible (texture, pas un vrai visage ni une vraie empreinte)."""
    from biometrics.evaluation.experiments import generate_capture
    return generate_capture(identity, capture_no, modality)


def flat_png(level: int = 128) -> bytes:
    """Image uniforme : contraste nul, donc qualite insuffisante."""
    from PIL import Image
    out = io.BytesIO()
    Image.new("L", (128, 128), level).save(out, format="PNG")
    return out.getvalue()


@dataclass
class Client:
    client_id: str
    cnie: str
    identity: int
    totp_secret: str
    totp_digits: int
    totp_period: int
    account_id: str = ""
    template_id: str = ""
    emails: list[str] = field(default_factory=list)

    def enroll_images(self) -> tuple[bytes, bytes]:
        return capture(self.identity, 1000, "face"), capture(self.identity, 1000, "fingerprint")

    def probe_images(self, cap: int = 1001) -> tuple[bytes, bytes]:
        return capture(self.identity, cap, "face"), capture(self.identity, cap, "fingerprint")

    def impostor_face(self) -> bytes:
        return capture(self.identity + 7000, 1, "face")

    def impostor_fp(self) -> bytes:
        return capture(self.identity + 7000, 1, "fingerprint")


class Stack:
    def __init__(self) -> None:
        env_path = ROOT / ".env"
        if not env_path.is_file():
            raise RuntimeError(".env absent : lancer deploy/gen-env.sh puis docker compose up -d --build")
        self.env = read_env(env_path)
        host = self.env.get("PUBLIC_HOST", "localhost")
        port = self.env.get("PUBLIC_HTTPS_PORT", "8443")
        self.base = f"https://{host}:{port}"
        self.ca = ROOT / "deploy" / "nginx" / "certs" / "ca.crt"
        if not self.ca.is_file():
            raise RuntimeError("ca.crt absent : lancer deploy/nginx/gen-certs.sh")
        self.http = requests.Session()
        self.http.trust_env = False          # pas de proxy d'environnement
        self.http.verify = str(self.ca)      # certificat verifie, jamais verify=False
        self.staff_password = self.env["SEED_STAFF_PASSWORD"]
        self._tokens: dict[str, str] = {}
        self._seq = 0
        self._last_atm = 0.0
        self._login_tokens = 6.0
        self._login_at = time.monotonic()
        self.secret_values: dict[str, str] = {}   # nom -> valeur, pour les recherches de fuite
        self.runtime_secrets: list[str] = []      # jetons, secrets TOTP, CNIE des tests
        for name in ("JWT_SECRET", "AUDIT_HMAC_KEY", "ATM_SECRET", "POSTGRES_PASSWORD",
                     "SEED_STAFF_PASSWORD"):
            if self.env.get(name):
                self.secret_values[name] = self.env[name]
        template_keys = self.env.get("TEMPLATE_ENCRYPTION_KEYS", "")
        if template_keys:
            try:
                for version, value in json.loads(template_keys).items():
                    self.secret_values[f"TEMPLATE_KEY_{version}"] = value
            except ValueError:
                pass

    # --- HTTP -----------------------------------------------------------------------
    def req(self, method: str, path: str, token: str | None = None, **kw) -> requests.Response:
        headers = dict(kw.pop("headers", {}) or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        kw.setdefault("timeout", 60)
        if path.startswith("/api/atm/"):
            # Cadence : la zone nginx « atm » est limitee a 10 requetes/s par IP (burst 30) ;
            # on reste en dessous pour ne tester que les refus voulus (pas le limiteur nginx).
            wait = 0.12 - (time.monotonic() - self._last_atm)
            if wait > 0:
                time.sleep(wait)
            self._last_atm = time.monotonic()
        if path == "/api/auth/login":
            # Cadence : zone nginx « login » = 30 requetes/min (burst 10). Seau de 6 jetons,
            # recharge 0,4/s (24/min) : on teste les refus de l'application, pas ceux de nginx.
            now = time.monotonic()
            self._login_tokens = min(6.0, self._login_tokens + (now - self._login_at) * 0.4)
            if self._login_tokens < 1.0:
                time.sleep((1.0 - self._login_tokens) / 0.4)
                self._login_tokens = 1.0
            self._login_tokens -= 1.0
            self._login_at = time.monotonic()
        return self.http.request(method, self.base + path, headers=headers, **kw)

    def login(self, username: str, password: str | None = None) -> requests.Response:
        return self.req("POST", "/api/auth/login", json={
            "username": username, "password": password or self.staff_password})

    def token(self, role_user: str) -> str:
        """Jeton du compte fictif (agent1, supervisor1, auditor1, admin1), mis en cache."""
        if role_user not in self._tokens:
            response = self.login(role_user)
            assert response.status_code == 200, f"login {role_user} : {response.status_code}"
            self._tokens[role_user] = response.json()["access_token"]
            self.runtime_secrets.append(self._tokens[role_user])
        return self._tokens[role_user]

    def fresh_token(self, role_user: str) -> str:
        token = self.login(role_user).json()["access_token"]
        self.runtime_secrets.append(token)
        return token

    # --- Clients ----------------------------------------------------------------------
    def next_identity(self) -> int:
        self._seq += 1
        return 3000 + self._seq * 17      # graines deterministes : captures reproductibles

    def enroll_raw(self, cnie: str, face: bytes, fp: bytes, *, consent: str = "true",
                   token: str | None = None, omit: tuple[str, ...] = ()) -> requests.Response:
        data = {"first_name": "Test", "last_name": "Integration", "cnie": cnie,
                "phone": "000000000", "email": "fake@example.test", "consent": consent}
        files = {"face_image": ("face.png", face, "image/png"),
                 "fingerprint_image": ("fp.png", fp, "image/png")}
        for name in omit:
            files.pop(name, None)
            data.pop(name, None)
        return self.req("POST", "/api/enroll", token or self.token("agent1"), data=data, files=files)

    def enroll(self, *, identity: int | None = None) -> Client:
        identity = identity if identity is not None else self.next_identity()
        cnie = f"ITEST-{secrets.token_hex(5).upper()}"
        face = capture(identity, 1000, "face")
        fp = capture(identity, 1000, "fingerprint")
        response = self.enroll_raw(cnie, face, fp)
        assert response.status_code == 201, f"enrolement : {response.status_code} {response.text[:200]}"
        body = response.json()
        query = urllib.parse.parse_qs(urllib.parse.urlparse(body["totp_uri"]).query)
        client = Client(
            client_id=body["client_id"], cnie=cnie, identity=identity,
            totp_secret=query["secret"][0], totp_digits=int(query["digits"][0]),
            totp_period=int(query["period"][0]),
        )
        detail = self.req("GET", f"/api/clients/{client.client_id}", self.token("agent1")).json()
        client.account_id = detail["account_id"]
        client.template_id = detail["template_id"]
        self.runtime_secrets += [client.totp_secret, cnie]
        return client

    def client_detail(self, client: Client) -> dict:
        return self.req("GET", f"/api/clients/{client.client_id}", self.token("agent1")).json()

    def balance(self, client: Client) -> Decimal:
        return Decimal(self.client_detail(client)["balance"])

    def transactions(self, client: Client) -> list[dict]:
        return self.req("GET", f"/api/clients/{client.client_id}/transactions",
                        self.token("agent1")).json()

    # --- DAB (nginx -> signer -> backend) -------------------------------------------------
    def challenge(self, client: Client, amount: str) -> requests.Response:
        return self.req("POST", "/api/atm/auth/challenge",
                        json={"identifier": client.client_id, "amount": amount})

    def verify(self, client: Client, challenge_id: str, face: bytes | None = None,
               fp: bytes | None = None) -> requests.Response:
        if face is None or fp is None:
            pf, pp = client.probe_images()
            face, fp = face or pf, fp or pp
        return self.req("POST", "/api/atm/verify",
                        data={"client_id": client.client_id, "challenge_id": challenge_id},
                        files={"face_image": ("face.png", face, "image/png"),
                               "fingerprint_image": ("fp.png", fp, "image/png")})

    def totp_code(self, client: Client, step_offset: int = 0) -> str:
        from security.totp.totp_service import totp
        return totp(client.totp_secret, timestamp=time.time() + step_offset * client.totp_period,
                    period=client.totp_period, digits=client.totp_digits)

    def totp_verify(self, session_id: str, code: str) -> requests.Response:
        return self.req("POST", "/api/atm/auth/totp/verify",
                        json={"session_id": session_id, "code": code})

    def authorize(self, client: Client, amount: str, challenge_id: str, session_id: str,
                  idem: str | None = None, account_id: str | None = None) -> requests.Response:
        return self.req("POST", "/api/atm/withdrawals/authorize", json={
            "client_id": client.client_id, "account_id": account_id or client.account_id,
            "amount": amount, "challenge_id": challenge_id, "session_id": session_id,
            "idempotency_key": idem or f"itest-{secrets.token_hex(8)}"})

    def accepted_session(self, client: Client, amount: str) -> tuple[str, str, bool]:
        """Defi + verification reussie ; renvoie (challenge_id, session_id, totp_required)."""
        c = self.challenge(client, amount)
        assert c.status_code == 200, f"defi : {c.status_code} {c.text[:200]}"
        cid = c.json()["challenge_id"]
        v = self.verify(client, cid)
        assert v.status_code == 200 and v.json()["decision"] == "accepted", \
            f"verification : {v.status_code} {v.text[:200]}"
        return cid, v.json()["verification_id"], v.json()["totp_required"]

    def withdraw(self, client: Client, amount: str, *, idem: str | None = None) -> requests.Response:
        """Parcours complet (avec TOTP si le serveur l'exige) ; renvoie la reponse d'authorize."""
        cid, sid, totp_required = self.accepted_session(client, amount)
        if totp_required:
            t = self.totp_verify(sid, self.totp_code(client))
            assert t.status_code == 200, f"totp : {t.status_code} {t.text[:200]}"
        return self.authorize(client, amount, cid, sid, idem)

    # --- Approbation / secours --------------------------------------------------------
    def approval_body(self, client: Client, amount: str, idem: str, cnie_checked: bool = True,
                      account_id: str | None = None) -> dict:
        return {"client_id": client.client_id, "account_id": account_id or client.account_id,
                "amount": amount, "idempotency_key": idem, "cnie_checked": cnie_checked}

    def approval_token(self, body: dict, supervisor: str = "supervisor1") -> requests.Response:
        return self.req("POST", "/api/auth/approval", self.token(supervisor), json=body)

    def alternative(self, body: dict, approval: str | None, agent: str = "agent1") -> requests.Response:
        headers = {"X-Supervisor-Approval": approval} if approval else {}
        return self.req("POST", "/api/withdrawals/alternative", self.token(agent),
                        json=body, headers=headers)

    # --- Audit -------------------------------------------------------------------------
    def integrity(self) -> dict:
        return self.req("GET", "/api/audit/integrity", self.token("auditor1")).json()

    def events(self, last: int = 200) -> list[dict]:
        total = self.integrity()["checked"]
        offset = max(0, total - last)
        r = self.req("GET", f"/api/audit/events?limit=200&offset={offset}", self.token("auditor1"))
        assert r.status_code == 200
        return r.json()

    # --- Conteneurs ---------------------------------------------------------------------
    def compose(self, *args: str, input: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(["docker", "compose", "-p", PROJECT, *args], cwd=ROOT, input=input,
                              capture_output=True, text=True, timeout=timeout)

    def sql(self, query: str) -> str:
        done = self.compose("exec", "-T", "db", "sh", "-c",
                            'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At',
                            input=query)
        assert done.returncode == 0, f"psql : {done.stderr.strip()[:300]}"
        return done.stdout.strip()

    def probe(self, spec: dict) -> list[dict] | str:
        done = self.compose("exec", "-T", "backend", "python", "-", json.dumps(spec),
                            input=PROBE.read_text())
        assert done.returncode == 0, f"sonde : {done.stderr.strip()[-300:]}"
        out = done.stdout.strip()
        return out if spec["cmd"] == "mint" else json.loads(out)

    def atm_direct(self, path: str, **spec) -> list[dict]:
        return self.probe({"cmd": "atm", "path": path, **spec})

    def logs(self, service: str) -> str:
        done = self.compose("logs", "--no-color", "--no-log-prefix", service, timeout=180)
        return done.stdout + done.stderr


def code_of(response: requests.Response) -> str | None:
    try:
        return response.json()["detail"]["code"]
    except Exception:
        return None


def find_event(events: list[dict], event_type: str, *, subject: str | None = None,
               detail_prefix: str | None = None) -> dict | None:
    for event in reversed(events):
        if event["event_type"] != event_type:
            continue
        if subject is not None and event["subject_id"] != subject:
            continue
        if detail_prefix is not None and not event["detail"].startswith(detail_prefix):
            continue
        return event
    return None


SCORE_WORDS = re.compile(r"score|similar|threshold|seuil|distance|fusion", re.I)

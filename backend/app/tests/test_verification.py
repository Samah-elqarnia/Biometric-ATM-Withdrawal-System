from datetime import datetime, timedelta, timezone
from decimal import Decimal

from backend.app.models import AuthChallenge
from biometrics.evaluation.experiments import generate_capture


def challenge(context, enrolled, amount="100.00"):
    result = context["http"].post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": amount},
    )
    assert result.status_code == 200, result.text
    return result.json()


def verify(context, enrolled, issued, face=None, fingerprint=None):
    return context["http"].post(
        "/verify",
        data={"client_id": enrolled["id"], "challenge_id": issued["challenge_id"]},
        files={
            "face_image": ("face.png", face or enrolled["face"], "image/png"),
            "fingerprint_image": (
                "finger.png", fingerprint or enrolled["fingerprint"], "image/png",
            ),
        },
    )


def test_both_modalities_required_and_scores_private(context, enrolled):
    wrong_face = generate_capture(155, 1, "face")
    wrong_finger = generate_capture(155, 1, "fingerprint")
    # Accepted case first: after 3 refusals the client is sent to a branch (E2-3).
    issued = challenge(context, enrolled)
    result = verify(context, enrolled, issued)
    assert result.json()["decision"] == "accepted"
    assert result.json()["totp_required"] is False
    assert result.json()["verification_id"]
    assert verify(context, enrolled, issued).status_code == 409
    for face, finger in [
        (wrong_face, enrolled["fingerprint"]),
        (enrolled["face"], wrong_finger),
        (wrong_face, wrong_finger),
    ]:
        issued = challenge(context, enrolled)
        result = verify(context, enrolled, issued, face, finger)
        assert result.status_code == 200
        assert result.json()["decision"] == "rejected"
        assert "face_score" not in result.text
        assert "fingerprint_score" not in result.text


def test_three_failed_attempts_and_expiration(context, enrolled):
    # Issued before the refusals: the per-client limit (E2-3) refuses new challenges after them.
    expired = challenge(context, enrolled)
    issued = challenge(context, enrolled)
    wrong_face = generate_capture(155, 1, "face")
    for _ in range(3):
        assert verify(context, enrolled, issued, wrong_face).json()["decision"] == "rejected"
    assert verify(context, enrolled, issued).status_code == 409

    record = context["db"].get(AuthChallenge, expired["challenge_id"])
    record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    context["db"].commit()
    assert verify(context, enrolled, expired).status_code == 409


def test_totp_required_blocks_authorize_until_second_factor(context, enrolled, sign):
    # E2-10: the daily limit is checked when the challenge is created.
    enrolled["account"].daily_limit = Decimal("2000.00")
    context["db"].commit()
    issued = challenge(context, enrolled, "1000.00")
    result = verify(context, enrolled, issued)
    assert result.json()["totp_required"] is True
    request = {
        "client_id": enrolled["id"], "account_id": issued["account_id"],
        "challenge_id": issued["challenge_id"],
        "session_id": result.json()["verification_id"],
        "amount": "1000.00", "idempotency_key": "totp-test-key",
    }
    response = context["http"].post(
        "/withdrawals/authorize", json=request,
        headers={"X-Transaction-Signature": sign(request)},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "totp_required"

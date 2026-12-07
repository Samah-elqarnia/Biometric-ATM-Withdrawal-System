from backend.app.security_boundary import Actor, get_actor
from backend.app.main import app
from backend.app.tests.test_verification import challenge, verify


def test_suspend_reactivate_and_revoke(context, enrolled):
    http = context["http"]
    account_id = enrolled["account"].id
    template_id = enrolled["template"].id
    assert http.post(f"/accounts/{account_id}/suspend").status_code == 403
    app.dependency_overrides[get_actor] = lambda: Actor(id="supervisor", role="supervisor")
    assert http.post(f"/accounts/{account_id}/suspend").json()["status"] == "suspended"
    assert http.post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "100"},
    ).status_code == 404
    assert http.post(f"/accounts/{account_id}/reactivate").status_code == 200
    issued = challenge(context, enrolled)
    assert verify(context, enrolled, issued).json()["decision"] == "accepted"
    assert http.delete(f"/templates/{template_id}").json()["status"] == "revoked"
    context["db"].refresh(enrolled["template"])
    assert enrolled["template"].face_template == b""
    assert enrolled["template"].fingerprint_template == b""
    assert http.post(
        "/auth/challenge", json={"identifier": enrolled["id"], "amount": "100"},
    ).status_code == 404
    assert http.post(f"/accounts/{account_id}/reactivate").status_code == 409


def test_template_update_requires_supervisor(context, enrolled):
    http = context["http"]
    files = {
        "face_image": ("face.png", enrolled["face"], "image/png"),
        "fingerprint_image": ("finger.png", enrolled["fingerprint"], "image/png"),
    }
    url = f"/templates/{enrolled['template'].id}"
    assert http.put(url, files=files).status_code == 403
    app.dependency_overrides[get_actor] = lambda: Actor(id="supervisor", role="supervisor")
    assert http.put(url, files=files).json()["status"] == "updated"

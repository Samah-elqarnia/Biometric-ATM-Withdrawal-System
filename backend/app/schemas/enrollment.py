from pydantic import BaseModel


class EnrollmentOut(BaseModel):
    status: str = "success"
    message: str = "Client enrolled successfully"
    client_id: str
    # Shown once at enrolment; the client turns it into a QR code locally.
    totp_uri: str

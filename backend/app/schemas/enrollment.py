from pydantic import BaseModel


class EnrollmentOut(BaseModel):
    status: str = "success"
    message: str = "Client enrolled successfully"
    client_id: str

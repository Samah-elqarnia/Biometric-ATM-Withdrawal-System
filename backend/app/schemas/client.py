from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    first_name: str
    last_name: str
    cnie: str
    phone: str
    email: str
    status: str
    consent_at: datetime
    created_at: datetime

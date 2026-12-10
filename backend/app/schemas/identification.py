from pydantic import BaseModel


class IdentificationOut(BaseModel):
    """Only the pseudonym and the fused score: never a name, a CNIE or a ranked list."""

    pseudonym: str
    score: float

from pydantic import BaseModel, Field

class ClaimGuardRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)

class ClaimGuardResponse(BaseModel):
    model: str = "setfit_v2_final"
    label: str
    status: str
    category: str
    evidence: str
    reason: str
    human_validation_required: bool

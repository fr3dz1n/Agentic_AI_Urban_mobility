"""Structured inputs and outputs used by the company and regulator agents."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


CompanyName = Literal["VeloGrid", "MetroMove"]


class NodeAllocation(BaseModel):
    node_id: int
    vehicles: float = Field(ge=0, allow_inf_nan=False)


class FleetProposal(BaseModel):
    company: CompanyName
    allocations: list[NodeAllocation]
    rationale: str

    @model_validator(mode="after")
    def require_unique_nodes(self):
        node_ids = [allocation.node_id for allocation in self.allocations]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("A proposal must contain at most one allocation per node")
        return self


class RegulatorReview(BaseModel):
    assessment: str

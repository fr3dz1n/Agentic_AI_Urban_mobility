"""schemas.py: Pydantic schemas for typed inter-agent memory"""
from pydantic import BaseModel, Field

class NodelAllocation(BaseModel):
    node_id: int
    q1_fleet: float = Field(..., description='VeloGrid units allocated')
    projected_price: float = Field(..., description='Projected monthly price in EUR')

class NetworkStrategy(BaseModel):
    allocations: list[NodelAllocation]
    total_q1_fleet: float
    total_projected_profit_eur: float
    rationale: str

class SDGAuditReport(BaseModel):
    sdgs_addressed: list[str] = Field(default=['SDG 10', 'SDG 11'])
    peripheral_equity_ratio: float
    guardrail_breached: bool
    rebalancing_adjustment_needed: str
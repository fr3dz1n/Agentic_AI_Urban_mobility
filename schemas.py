"""schemas.py: Flattened Pydantic schemas for fast, low-token structured handoffs."""
from pydantic import BaseModel, Field


class NetworkStrategy(BaseModel):
    hub_q1_allocations: dict[str, float] = Field(
        ...,
        description="VeloGrid fleet per hub ID as strings '0' through '7', e.g. {'0': 108.3, '1': 100.0, ...}",
    )
    hub_q2_allocations: dict[str, float] = Field(
        ...,
        description="Predicted MetroMove fleet per hub ID as strings '0' through '7'",
    )
    total_q1_fleet: float = Field(..., description="Sum of VeloGrid units across all 8 hubs")
    total_q2_fleet: float = Field(..., description="Sum of MetroMove units across all 8 hubs")
    total_projected_profit_eur: float = Field(..., description="Total VeloGrid monthly profit in EUR")
    rationale: str = Field(
        default="Cournot-Nash equilibrium allocation across all 8 hubs.",
        description="Brief 1-2 sentence summary of the strategy",
    )


class SDGAuditReport(BaseModel):
    sdgs_addressed: list[str] = Field(default=["SDG 10", "SDG 11"])
    peripheral_equity_ratio: float = Field(..., description="Mean peripheral fleet / mean core fleet")
    guardrail_breached: bool = Field(..., description="True if equity ratio < 0.40 or total_q1 > 750")
    rebalancing_adjustment_needed: str = Field(
        default="Rebalance fleet to meet SDG equity >= 0.40 and total_q1 <= 750.",
        description="Short summary of required adjustment",
    )


class ExecutiveDeploymentPlan(BaseModel):
    final_hub_q1_allocations: dict[str, float] = Field(
        ...,
        description="Final risk- and SDG-adjusted VeloGrid fleet per hub ID ('0' through '7')",
    )
    sdg_guardrail_applied: bool = Field(
        ..., description="True if unconstrained allocations were overridden for SDG equity or fleet cap"
    )
    board_memo: str = Field(..., description="Executive board deployment memo (max 150 words)")

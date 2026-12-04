"""tools.py: Deterministic game-theoretic and regulatory tools"""
from crewai.tools import tool

@tool('solve_node_cournot')
def solve_node_cournot(a: float, b: float, c1: float, c2: float) -> dict:
    """
    Solves uncostrained asymetric Cournot-Nash equilibrium for a single transit hub:
    P = a - b*(q1 + q2). Entrat cost c1, Incumbent cost c2.
    """
    q1_star = max(0.0, (a - 2 * c1 + c2) / (3 * b))
    q2_star = max(0.0, (a - 2 * c2 + c1) / (3 * b))
    total_q = q1_star + q2_star
    price = max(0.0, a - b * total_q)
    profit_1 = (price - c1) * q1_star
    profit_2 = (price - c2) * q2_star

    return {
        'q1_optimal': round(q1_star, 1),
        'q2_optimal': round(q2_star, 1),
        'price_eur': round(price, 2),
        'incumbent_profit_eur': round(profit_2, 2)
    }

@tool('audit_regulatory_constraints')
def audit_regulatory_constraints(total_q1: float, total_q2: float, municipal_cap: int = 1400, discount_threshold: int = 750) -> dict:
    """
    Audits city-wide regulations:
    1) Total fleet cap (q1 + q2 <= municipal_cap)
    2) Mandatory 15% social discount cliff if q1 > discount_threshold
    """
    cap_violated = (total_q1 + total_q2) > municipal_cap
    discount_triggered = total_q1 > discount_threshold

    return {
        'cap_violated': cap_violated,
        'social_discount_triggered': discount_triggered,
        'recommendation': 'Cap fleet at 750 to avoid 15% revenue cliff' if discount_triggered else 'Compliant'
    }

@tool('calculate_sdg_equity_ratio')
def calculate_sdg_equity_ratio(peripheral_fleets: list[float], core_fleets: list[float]) -> dict:
    """
    Operationalizes SDG 10 (reduced inequalities) & SDG 11 (sustainable communities):
    Calculates the peripheral access equity ratio (mean peripheral fleet / mean core fleet)
    Threshold >= 0.40 is required to prevent urban transit deserts
    """
    avg_periph = sum(peripheral_fleets) / max(1, len(peripheral_fleets))
    avg_core = sum(core_fleets) / max (1, len(core_fleets))
    ratio = round(avg_periph / max(0.01, avg_core), 3)
    breached = ratio < 0.40

    return {
        'equity_ratio': ratio,
        'threshold': 0.40,
        'guardrail_breached': breached,
        'status': 'FAIL: Transit Desert Risk' if breached else "PASS: Equitable access"
    }

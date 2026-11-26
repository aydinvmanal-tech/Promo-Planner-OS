"""
promo_math.py: the math behind Promo Planner.

This module contains only plain functions: no Streamlit, no I/O. That keeps the
math easy to test (see test_promo_math.py) and easy to read on its own.

Conventions used everywhere in this file
----------------------------------------
* Percentages are stored as DECIMALS: a 20% discount is 0.20, a 40% lift is 0.40.
  The UI converts to and from "human" percentages.
* "Weekly" numbers are per week; totals multiply by the promo length in weeks.
* Elasticity is a negative number (e.g. -2.0): price goes down, units go up.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Inputs and outputs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PromoInputs:
    """Everything the model needs to evaluate one promotion."""

    regular_price: float          # shelf price the shopper normally pays, $
    baseline_units: float         # units sold per week with NO promo
    unit_cost: float              # cost to make one unit (COGS), $
    retailer_margin: float        # share of shelf price the retailer keeps (0.25 = 25%)
    discount: float               # promo discount off shelf price (0.20 = 20% off)
    weeks: float                  # how many weeks the promo runs
    elasticity: float             # price elasticity of demand (negative, e.g. -2.0)
    fixed_cost: float = 0.0       # one-off promo costs: display fee, ads, etc., $
    post_promo_dip: float = 0.0   # share of EXTRA promo units that are "borrowed"
                                  # from future weeks (0.20 = 20% of the extra units
                                  # simply would have been bought later anyway)
    cannibalization: float = 0.0  # share of EXTRA promo units that are shoppers
                                  # switching from our OTHER full-price products
                                  # (0.25 = a quarter of the lift isn't new sales)
    cannibalized_profit_per_unit: Optional[float] = None
                                  # profit we lose on each of those switched sales, $.
                                  # None = assume it equals this product's
                                  # regular profit per unit.


@dataclass(frozen=True)
class PromoResult:
    """Everything the UI shows for one promotion."""

    promo_price: float
    lift: float                         # projected sales lift, decimal
    regular_net_price: float            # what the brand receives per unit, no promo
    promo_net_price: float              # what the brand receives per unit, on promo
    regular_profit_per_unit: float
    promo_profit_per_unit: float
    baseline_units_total: float         # units over the period with no promo
    promo_units_total: float            # units over the period with the promo
    incremental_units: float            # promo units minus baseline units
    dip_units: float                    # units lost after the promo (stock-up effect)
    cannibalized_units: float           # extra units that just moved from our other products
    cannibalization_cost: float         # profit lost on those other products, $
    promo_revenue: float                # brand's net revenue during the promo
    promo_gross_profit: float           # promo units × promo profit/unit (before fixed cost & dip)
    baseline_profit: float              # profit if we did nothing
    promo_profit: float                 # profit if we run the promo (all costs included)
    incremental_profit: float           # promo_profit − baseline_profit  ← THE key number
    break_even_lift: Optional[float]    # lift needed for incremental profit = 0 (None = impossible)
    negative_promo_margin: bool         # True if every promo unit sold loses money


# ---------------------------------------------------------------------------
# Building blocks: each is one line of the "How this is calculated" section
# ---------------------------------------------------------------------------

def promo_price(regular_price: float, discount: float) -> float:
    """Promo price = regular price × (1 − discount).

    A $20 item at 25% off sells for $20 × 0.75 = $15.
    """
    return regular_price * (1 - discount)


def projected_lift(elasticity: float, discount: float) -> float:
    """Projected lift = elasticity × (−discount).

    Elasticity says "for every 1% the price drops, units rise by |elasticity|%".
    With elasticity −2 and a 20% discount: −2 × −0.20 = +0.40, a 40% lift.

    Limitation: this is a straight-line approximation. Real demand curves bend,
    so it gets less reliable for deep discounts (say, beyond 30–40%).
    """
    return elasticity * (-discount)


def net_price(price: float, retailer_margin: float) -> float:
    """Net price to brand = price × (1 − retailer margin).

    If the shopper pays $10 and the retailer keeps 30%, the brand gets $7.
    """
    return price * (1 - retailer_margin)


def profit_per_unit(net: float, unit_cost: float) -> float:
    """Profit per unit = net price − unit cost."""
    return net - unit_cost


# ---------------------------------------------------------------------------
# Per-unit profits, shared by everything below
# ---------------------------------------------------------------------------

def _unit_profits(inp: PromoInputs) -> tuple:
    """Return (ur, up, k):
    ur = regular profit per unit, up = promo profit per unit,
    k  = profit lost per cannibalized unit (defaults to ur)."""
    ur = profit_per_unit(net_price(inp.regular_price, inp.retailer_margin), inp.unit_cost)
    up = profit_per_unit(
        net_price(promo_price(inp.regular_price, inp.discount), inp.retailer_margin),
        inp.unit_cost,
    )
    k = ur if inp.cannibalized_profit_per_unit is None else inp.cannibalized_profit_per_unit
    return ur, up, k


# ---------------------------------------------------------------------------
# Profit at any lift. The chart and break-even both use this.
# ---------------------------------------------------------------------------

def incremental_profit_at_lift(inp: PromoInputs, lift: float) -> float:
    """Incremental profit (promo profit − baseline profit) for a GIVEN lift.

    The main model predicts the lift from elasticity. This function lets you ask
    "what if the lift were actually X?", which is what the chart plots.
    """
    ur, up, k = _unit_profits(inp)
    base_units = inp.baseline_units * inp.weeks
    promo_units = base_units * (1 + lift)
    extra_units = promo_units - base_units
    dip_units = inp.post_promo_dip * extra_units
    cannibalized_units = inp.cannibalization * extra_units

    baseline_profit = base_units * ur
    promo_profit = (promo_units * up - inp.fixed_cost
                    - dip_units * ur - cannibalized_units * k)
    return promo_profit - baseline_profit


def break_even_lift(inp: PromoInputs) -> Optional[float]:
    """The lift at which the promo exactly matches doing nothing.

    Derivation (U = baseline units over the period, L = lift, d = dip share,
    c = cannibalization share, ur / up = regular / promo profit per unit,
    k = profit per cannibalized unit, F = fixed cost):

        extra units     = U·L
        promo profit    = U(1+L)·up − F − d·(U·L)·ur − c·(U·L)·k
        baseline profit = U·ur

    Set them equal and solve for L:

        U·up + U·L·up − F − d·U·L·ur − c·U·L·k = U·ur
        U·L·(up − d·ur − c·k)                  = U·(ur − up) + F
        L*                                     = [U·(ur − up) + F] / [U·(up − d·ur − c·k)]

    Returns None when no lift can ever break even:
      * no baseline sales (U = 0): a % lift on zero is still zero, or
      * (up − d·ur − c·k) ≤ 0: each extra unit loses money once the dip and
        cannibalization are counted, so selling more only makes things worse.
    """
    ur, up, k = _unit_profits(inp)
    U = inp.baseline_units * inp.weeks

    gain_per_extra_unit = up - inp.post_promo_dip * ur - inp.cannibalization * k
    if U <= 0 or gain_per_extra_unit <= 0:
        return None

    return (U * (ur - up) + inp.fixed_cost) / (U * gain_per_extra_unit)


# ---------------------------------------------------------------------------
# The full evaluation
# ---------------------------------------------------------------------------

def evaluate_promo(inp: PromoInputs) -> PromoResult:
    """Run every calculation for one promo and bundle the results."""
    p_price = promo_price(inp.regular_price, inp.discount)
    lift = projected_lift(inp.elasticity, inp.discount)

    reg_net = net_price(inp.regular_price, inp.retailer_margin)
    promo_net = net_price(p_price, inp.retailer_margin)
    ur, up, k = _unit_profits(inp)

    base_units = inp.baseline_units * inp.weeks
    promo_units = base_units * (1 + lift)
    incremental_units = promo_units - base_units
    dip_units = inp.post_promo_dip * incremental_units
    cannibalized_units = inp.cannibalization * incremental_units
    cannibalization_cost = cannibalized_units * k

    baseline_profit = base_units * ur
    promo_gross_profit = promo_units * up
    promo_profit = (promo_gross_profit - inp.fixed_cost
                    - dip_units * ur - cannibalization_cost)

    return PromoResult(
        promo_price=p_price,
        lift=lift,
        regular_net_price=reg_net,
        promo_net_price=promo_net,
        regular_profit_per_unit=ur,
        promo_profit_per_unit=up,
        baseline_units_total=base_units,
        promo_units_total=promo_units,
        incremental_units=incremental_units,
        dip_units=dip_units,
        cannibalized_units=cannibalized_units,
        cannibalization_cost=cannibalization_cost,
        promo_revenue=promo_units * promo_net,
        promo_gross_profit=promo_gross_profit,
        baseline_profit=baseline_profit,
        promo_profit=promo_profit,
        incremental_profit=promo_profit - baseline_profit,
        break_even_lift=break_even_lift(inp),
        negative_promo_margin=up < 0,
    )

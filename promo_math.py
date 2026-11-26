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

import math
from dataclasses import dataclass, replace
from typing import List, Optional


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


# ---------------------------------------------------------------------------
# Best discount finder
# ---------------------------------------------------------------------------
# Question: holding everything else fixed, which discount earns the most
# profit vs. no promo?
#
# The chart uses a simple sweep: try 0%, 1%, 2%, ... 60% and run the EXISTING
# profit function at each one. No new profit math.
#
# Because lift is a straight line in the discount (lift = |e| × discount),
# profit turns out to be a quadratic, a "hill", in the discount. Writing it
# out gives an exact formula for the top of the hill and for where the hill
# crosses $0. That exact version gives the precise break-even discounts and
# double-checks the sweep in the tests.

MAX_DISCOUNT = 0.60   # the finder sweeps 0% … 60%
DISCOUNT_STEP = 0.01  # in 1% steps


@dataclass(frozen=True)
class DiscountSweep:
    """Everything the 'What discount should we run?' section needs."""

    discounts: List[float]               # 0.00, 0.01, … 0.60
    profits: List[float]                 # profit vs. no promo at each discount
    best_discount: float                 # grid discount with the highest profit
    best_profit: float                   # that profit
    any_profitable: bool                 # does any discount beat running no promo?
    break_even_low: Optional[float]      # lowest discount that breaks even (None if none)
    break_even_high: Optional[float]     # highest discount that breaks even (None if none)
    exact_best_discount: float           # the exact top of the hill (from the formula)
    negative_margin_from: Optional[float]  # discount at which each unit starts losing money


def discount_profit_curve(inp: PromoInputs) -> tuple:
    """Profit vs. no promo, written as a quadratic in the discount δ:

        profit(δ) = A·δ² + B·δ + C

    Start from the same pieces as break_even_lift (U, ur, d, c, k, F), with
    n = regular net price and E = |elasticity|. Two facts do the work:

        lift L      = E·δ               (more discount → more extra units)
        promo profit/unit = ur − n·δ    (each 1% off costs n/100 per unit)

    Substitute both into  U(1+L)·up − F − d·U·L·ur − c·U·L·k − U·ur  and
    collect terms:

        A = −U·E·n                       (discount also given on the extra units)
        B =  U·[E·(ur·(1 − d) − c·k) − n] (extra units earned − discount on base units)
        C = −F

    Returns (A, B, C). Tests check this matches the full model at many discounts.
    """
    ur, _, k = _unit_profits(inp)
    n = net_price(inp.regular_price, inp.retailer_margin)
    E = -inp.elasticity
    U = inp.baseline_units * inp.weeks
    A = -U * E * n
    B = U * (E * (ur * (1 - inp.post_promo_dip) - inp.cannibalization * k) - n)
    C = -inp.fixed_cost
    return A, B, C


def exact_best_discount(inp: PromoInputs, max_discount: float = MAX_DISCOUNT) -> float:
    """Top of the hill: profit'(δ) = 2Aδ + B = 0  →  δ* = −B / (2A), kept in [0, max].

    If A = 0 (no elasticity or no baseline sales), the "hill" is a straight line:
    the best discount is then whichever end of the range is higher.
    """
    A, B, _ = discount_profit_curve(inp)
    if A < 0:
        return min(max(-B / (2 * A), 0.0), max_discount)
    return max_discount if B > 0 else 0.0


def _break_even_discounts(inp: PromoInputs, max_discount: float) -> tuple:
    """Lowest and highest discount in [0, max] where profit vs. no promo ≥ 0.

    Solves A·δ² + B·δ + C = 0 with the quadratic formula. Only meaningful when
    some discount is profitable (the caller checks), so the roots exist.
    """
    A, B, C = discount_profit_curve(inp)
    if A < 0:
        disc = B * B - 4 * A * C
        if disc < 0:
            return None, None
        r1 = (-B + math.sqrt(disc)) / (2 * A)
        r2 = (-B - math.sqrt(disc)) / (2 * A)
        lo, hi = min(r1, r2), max(r1, r2)
    elif B != 0:                       # straight line: one crossing
        root = -C / B
        lo, hi = (root, math.inf) if B > 0 else (-math.inf, root)
    else:                              # flat line
        return None, None
    # (0.0 if … avoids returning −0.0, which would display as "−0.0%")
    return (0.0 if lo <= 0 else lo), min(hi, max_discount)


def find_best_discount(
    inp: PromoInputs,
    max_discount: float = MAX_DISCOUNT,
    step: float = DISCOUNT_STEP,
) -> DiscountSweep:
    """Sweep the discount from 0 to max_discount, holding every other input fixed.

    Each point reuses the existing model: projected_lift() for the lift, then
    incremental_profit_at_lift() for the profit. inp.discount itself is ignored.
    """
    n_steps = int(round(max_discount / step))
    discounts = [round(i * step, 10) for i in range(n_steps + 1)]
    profits = []
    for dsc in discounts:
        at = replace(inp, discount=dsc)
        profits.append(incremental_profit_at_lift(at, projected_lift(at.elasticity, dsc)))

    # max() keeps the FIRST maximum, so ties go to the smaller discount.
    best_i = max(range(len(discounts)), key=lambda i: profits[i])
    best_profit = profits[best_i]
    any_profitable = best_profit > 0

    lo, hi = (None, None)
    if any_profitable:
        lo, hi = _break_even_discounts(inp, max_discount)

    # Promo profit/unit = ur − n·δ hits zero at δ = ur / n.
    ur, _, _ = _unit_profits(inp)
    n = net_price(inp.regular_price, inp.retailer_margin)
    neg_from = None
    if n > 0 and ur / n <= max_discount:
        neg_from = max(ur / n, 0.0)

    return DiscountSweep(
        discounts=discounts,
        profits=profits,
        best_discount=discounts[best_i],
        best_profit=best_profit,
        any_profitable=any_profitable,
        break_even_low=lo,
        break_even_high=hi,
        exact_best_discount=exact_best_discount(inp, max_discount),
        negative_margin_from=neg_from,
    )

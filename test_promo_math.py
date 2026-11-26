"""
Tests for promo_math.py. Run with:  pytest -q

Every expected number here was worked out by hand first, using a deliberately
simple "toy" product so the arithmetic is easy to follow:

    Price $10, cost $3, retailer keeps 30%, 100 units/week, 2-week promo,
    20% off, elasticity −2.

    Promo price         = 10 × 0.8           = $8.00
    Lift                = −2 × −0.20         = 0.40  (40%)
    Net price regular   = 10 × 0.7           = $7.00
    Net price promo     =  8 × 0.7           = $5.60
    Profit/unit regular = 7.00 − 3           = $4.00
    Profit/unit promo   = 5.60 − 3           = $2.60
    Baseline units      = 100 × 2            = 200
    Promo units         = 200 × 1.4          = 280
    Baseline profit     = 200 × 4.00         = $800
    Promo profit        = 280 × 2.60         = $728
    Incremental profit  = 728 − 800          = −$72
    Break-even lift     = 200×(4−2.6)/(200×2.6) = 280/520 ≈ 53.85%
"""

import pytest

from promo_math import (
    PromoInputs,
    break_even_lift,
    discount_profit_curve,
    exact_best_discount,
    find_best_discount,
    evaluate_promo,
    incremental_profit_at_lift,
    net_price,
    profit_per_unit,
    projected_lift,
    promo_price,
)


def toy(**overrides) -> PromoInputs:
    """The toy product above, with any field overridable."""
    base = dict(
        regular_price=10.0,
        baseline_units=100.0,
        unit_cost=3.0,
        retailer_margin=0.30,
        discount=0.20,
        weeks=2,
        elasticity=-2.0,
        fixed_cost=0.0,
        post_promo_dip=0.0,
        cannibalization=0.0,
        cannibalized_profit_per_unit=None,
    )
    base.update(overrides)
    return PromoInputs(**base)


# --- building blocks -------------------------------------------------------

def test_promo_price():
    assert promo_price(20.0, 0.25) == pytest.approx(15.0)


def test_projected_lift():
    assert projected_lift(-2.0, 0.20) == pytest.approx(0.40)
    assert projected_lift(-1.5, 0.10) == pytest.approx(0.15)


def test_net_price_and_profit_per_unit():
    assert net_price(10.0, 0.30) == pytest.approx(7.0)
    assert profit_per_unit(7.0, 3.0) == pytest.approx(4.0)


# --- full evaluation, simple case ------------------------------------------

def test_toy_promo_full_walkthrough():
    r = evaluate_promo(toy())
    assert r.promo_price == pytest.approx(8.0)
    assert r.lift == pytest.approx(0.40)
    assert r.regular_net_price == pytest.approx(7.0)
    assert r.promo_net_price == pytest.approx(5.6)
    assert r.regular_profit_per_unit == pytest.approx(4.0)
    assert r.promo_profit_per_unit == pytest.approx(2.6)
    assert r.baseline_units_total == pytest.approx(200)
    assert r.promo_units_total == pytest.approx(280)
    assert r.promo_revenue == pytest.approx(280 * 5.6)  # $1,568
    assert r.baseline_profit == pytest.approx(800)
    assert r.promo_profit == pytest.approx(728)
    assert r.incremental_profit == pytest.approx(-72)
    assert r.break_even_lift == pytest.approx(280 / 520)
    assert r.negative_promo_margin is False


# --- fixed cost and post-promo dip ------------------------------------------

def test_fixed_cost_and_dip():
    # Extra units = 280 − 200 = 80. Dip 50% → 40 units lost later, each worth $4.
    # Promo profit = 728 − 100 (fixed) − 40 × 4 (dip) = $468 → incremental −$332.
    # Break-even = (200×1.4 + 100) / (200 × (2.6 − 0.5×4)) = 380 / 120 ≈ 3.1667
    r = evaluate_promo(toy(fixed_cost=100, post_promo_dip=0.5))
    assert r.dip_units == pytest.approx(40)
    assert r.promo_profit == pytest.approx(468)
    assert r.incremental_profit == pytest.approx(-332)
    assert r.break_even_lift == pytest.approx(380 / 120)


def test_zero_discount_with_fixed_cost():
    # No discount → margins unchanged, so only the $100 fixed cost must be covered.
    # Each extra unit earns $4 → need 25 extra units on a 200 base = 12.5% lift.
    assert break_even_lift(toy(discount=0.0, fixed_cost=100)) == pytest.approx(0.125)


def test_profitable_promo():
    # Elasticity −5 → 100% lift → 400 units × $2.60 = $1,040 vs $800 → +$240.
    r = evaluate_promo(toy(elasticity=-5.0))
    assert r.lift == pytest.approx(1.0)
    assert r.incremental_profit == pytest.approx(240)


# --- cannibalization -------------------------------------------------------

def test_cannibalization_default_profit():
    # 80 extra units; 25% of them (20 units) are shoppers switching from our
    # other products. Default: each switch costs this product's regular profit, $4.
    # Cost = 20 × 4 = $80 → promo profit 728 − 80 = $648 → incremental −$152.
    # Break-even = 200×1.4 / (200 × (2.6 − 0.25×4)) = 280 / 320 = 0.875
    r = evaluate_promo(toy(cannibalization=0.25))
    assert r.cannibalized_units == pytest.approx(20)
    assert r.cannibalization_cost == pytest.approx(80)
    assert r.promo_profit == pytest.approx(648)
    assert r.incremental_profit == pytest.approx(-152)
    assert r.break_even_lift == pytest.approx(0.875)


def test_cannibalization_custom_profit():
    # Same 20 switched units, but the other products only earn $2 each.
    # Cost = $40 → incremental −72 − 40 = −$112.
    # Break-even = 280 / (200 × (2.6 − 0.25×2)) = 280 / 420 ≈ 0.6667
    r = evaluate_promo(toy(cannibalization=0.25, cannibalized_profit_per_unit=2.0))
    assert r.cannibalization_cost == pytest.approx(40)
    assert r.incremental_profit == pytest.approx(-112)
    assert r.break_even_lift == pytest.approx(280 / 420)


def test_cannibalization_with_fixed_cost_and_dip():
    # Fixed $100, dip 20%, cannibalization 10% at $3/unit.
    # Each extra unit nets 2.6 − 0.2×4 − 0.1×3 = $1.50.
    # Break-even = (280 + 100) / (200 × 1.5) = 380 / 300 ≈ 1.2667
    # At the projected 40% lift (80 extra units):
    #   728 − 100 − 16×4 − 8×3 = 728 − 100 − 64 − 24 = $540 → incremental −$260
    inp = toy(fixed_cost=100, post_promo_dip=0.2, cannibalization=0.1,
              cannibalized_profit_per_unit=3.0)
    r = evaluate_promo(inp)
    assert r.promo_profit == pytest.approx(540)
    assert r.incremental_profit == pytest.approx(-260)
    assert r.break_even_lift == pytest.approx(380 / 300)


def test_cannibalization_can_make_break_even_impossible():
    # Dip 50% (0.5×4 = $2) + cannibalization 25% (0.25×4 = $1) = $3 lost per
    # extra unit, more than the $2.60 it earns. More sales only lose more money.
    assert break_even_lift(toy(post_promo_dip=0.5, cannibalization=0.25)) is None


def test_zero_cannibalization_changes_nothing():
    a = evaluate_promo(toy(fixed_cost=100, post_promo_dip=0.5))
    b = evaluate_promo(toy(fixed_cost=100, post_promo_dip=0.5,
                           cannibalization=0.0, cannibalized_profit_per_unit=99.0))
    assert a.incremental_profit == pytest.approx(b.incremental_profit)
    assert a.break_even_lift == pytest.approx(b.break_even_lift)


# --- break-even consistency -------------------------------------------------

@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"fixed_cost": 250, "post_promo_dip": 0.3},
        {"discount": 0.35, "retailer_margin": 0.15, "weeks": 6},
        {"cannibalization": 0.25},
        {"fixed_cost": 100, "post_promo_dip": 0.2, "cannibalization": 0.1,
         "cannibalized_profit_per_unit": 3.0},
    ],
)
def test_break_even_really_breaks_even(overrides):
    inp = toy(**overrides)
    be = break_even_lift(inp)
    assert be is not None
    assert incremental_profit_at_lift(inp, be) == pytest.approx(0, abs=1e-9)


def test_profit_at_lift_matches_full_model():
    inp = toy(fixed_cost=50, post_promo_dip=0.2, cannibalization=0.3,
              cannibalized_profit_per_unit=5.0)
    r = evaluate_promo(inp)
    assert incremental_profit_at_lift(inp, r.lift) == pytest.approx(r.incremental_profit)


# --- edge cases -------------------------------------------------------------

def test_negative_promo_margin():
    # Cost $6 → promo net $5.60 − $6 = −$0.40 per unit. Every sale loses money.
    r = evaluate_promo(toy(unit_cost=6.0))
    assert r.promo_profit_per_unit == pytest.approx(-0.4)
    assert r.negative_promo_margin is True
    assert r.break_even_lift is None


def test_dip_can_make_break_even_impossible():
    # Promo margin $2.60, but a 70% dip costs 0.7 × $4 = $2.80 per extra unit.
    assert break_even_lift(toy(post_promo_dip=0.7)) is None


def test_hundred_percent_discount():
    r = evaluate_promo(toy(discount=1.0))
    assert r.promo_price == pytest.approx(0.0)
    assert r.promo_net_price == pytest.approx(0.0)
    assert r.promo_profit_per_unit == pytest.approx(-3.0)
    assert r.lift == pytest.approx(2.0)
    assert r.negative_promo_margin is True
    assert r.break_even_lift is None


def test_zero_baseline_units():
    r = evaluate_promo(toy(baseline_units=0, fixed_cost=100))
    assert r.promo_units_total == 0
    assert r.baseline_profit == 0
    assert r.incremental_profit == pytest.approx(-100)  # you just pay the fixed cost
    assert r.break_even_lift is None


# --- best discount finder ---------------------------------------------------
#
# Toy product with elasticity −4 (n = net price $7, ur = $4, U = 200 units):
#   profit(δ) = A·δ² + B·δ + C
#   A = −U·E·n            = −200 × 4 × 7          = −5,600
#   B =  U·(E·ur − n)     =  200 × (4×4 − 7)      =  1,800
#   C = −F                =  0
#   Exact best δ* = 1,800 / 11,200 ≈ 16.07%  → best 1% step is 16%
#   profit(16%) = −5,600×0.0256 + 1,800×0.16  = $144.64
#     (check with the full model: price $8.40, net $5.88, profit/unit $2.88,
#      lift 64% → 328 units × 2.88 = $944.64 − $800 baseline = $144.64)
#   Break-even: δ(1,800 − 5,600δ) = 0  →  0% and 1,800/5,600 ≈ 32.14%
#   Promo margin hits $0 at δ = ur/n = 4/7 ≈ 57.14%

def test_best_discount_hand_checked():
    r = find_best_discount(toy(elasticity=-4.0))
    assert len(r.discounts) == 61 and r.discounts[0] == 0 and r.discounts[-1] == 0.6
    assert r.best_discount == pytest.approx(0.16)
    assert r.best_profit == pytest.approx(144.64)
    assert r.exact_best_discount == pytest.approx(1800 / 11200)
    assert r.any_profitable is True
    assert r.break_even_low == 0.0
    assert r.break_even_high == pytest.approx(1800 / 5600)
    assert r.negative_margin_from == pytest.approx(4 / 7)


def test_sweep_ignores_sidebar_discount():
    a = find_best_discount(toy(elasticity=-4.0, discount=0.05))
    b = find_best_discount(toy(elasticity=-4.0, discount=0.45))
    assert a.profits == b.profits


@pytest.mark.parametrize(
    "overrides",
    [
        {"elasticity": -4.0},
        {"elasticity": -3.0, "fixed_cost": 50, "post_promo_dip": 0.2},
        {"elasticity": -5.0, "cannibalization": 0.25, "retailer_margin": 0.15},
        {"elasticity": -2.5, "cannibalization": 0.1, "cannibalized_profit_per_unit": 6.0,
         "weeks": 5, "unit_cost": 2.0},
    ],
)
def test_grid_matches_analytic_optimum(overrides):
    inp = toy(**overrides)
    r = find_best_discount(inp)
    # 1) The 1%-step sweep lands within 1 percentage point of the exact optimum.
    assert abs(r.best_discount - exact_best_discount(inp)) <= 0.01
    # 2) The quadratic formula agrees with the full model at every grid point.
    A, B, C = discount_profit_curve(inp)
    for dsc, profit in zip(r.discounts, r.profits):
        assert A * dsc ** 2 + B * dsc + C == pytest.approx(profit, abs=1e-6)


def test_fixed_cost_narrows_the_profitable_range():
    # F = $100: −5,600δ² + 1,800δ − 100 = 0  →  δ = (1,800 ± 1,000) / 11,200
    #   = 1/14 ≈ 7.14% and 25%. Small discounts can't cover the fixed cost either.
    r = find_best_discount(toy(elasticity=-4.0, fixed_cost=100))
    assert r.any_profitable is True
    assert r.break_even_low == pytest.approx(1 / 14)
    assert r.break_even_high == pytest.approx(0.25)


def test_fixed_cost_makes_every_discount_unprofitable():
    # The hill peaks at $144.64; a $200 fixed cost sinks the whole curve.
    r = find_best_discount(toy(elasticity=-4.0, fixed_cost=200))
    assert r.any_profitable is False
    assert r.best_profit == pytest.approx(144.64 - 200)
    assert r.break_even_low is None and r.break_even_high is None


def test_zero_elasticity():
    # No one reacts to price: every discount just gives money away.
    # profit(δ) = −U·n·δ − F → best is 0%, worth exactly −F.
    r = find_best_discount(toy(elasticity=0.0, fixed_cost=50))
    assert r.best_discount == 0.0
    assert r.best_profit == pytest.approx(-50)
    assert r.any_profitable is False
    assert exact_best_discount(toy(elasticity=0.0)) == 0.0


def test_negative_margin_at_high_discounts():
    # Cost $4.50 → ur = $2.50; margin turns negative at 2.5/7 ≈ 35.7% off.
    # Every discount past that point loses money and keeps getting worse.
    r = find_best_discount(toy(elasticity=-4.0, unit_cost=4.5))
    assert r.negative_margin_from == pytest.approx(2.5 / 7)
    tail = [p for dsc, p in zip(r.discounts, r.profits) if dsc > 2.5 / 7]
    assert all(p < 0 for p in tail)
    assert all(b < a for a, b in zip(tail, tail[1:]))


def test_already_unprofitable_product():
    # Cost above net price: margin is negative before any discount.
    r = find_best_discount(toy(elasticity=-4.0, unit_cost=8.0))
    assert r.negative_margin_from == 0.0
    assert r.any_profitable is False


def test_every_discount_in_range_profitable():
    # Elasticity −5, zero cost: hill crosses $0 at 80%, beyond the 60% range.
    r = find_best_discount(toy(elasticity=-5.0, unit_cost=0.0))
    assert r.break_even_high == pytest.approx(0.6)


def test_cannibalization_lowers_best_discount():
    # c = 25%: B = 200 × (4 × (4 − 0.25×4) − 7) = 1,000 → δ* = 1,000/11,200 ≈ 8.9%
    base = exact_best_discount(toy(elasticity=-4.0))
    cann = exact_best_discount(toy(elasticity=-4.0, cannibalization=0.25))
    assert cann == pytest.approx(1000 / 11200)
    assert cann < base


def test_more_elastic_raises_best_discount():
    best = [exact_best_discount(toy(elasticity=e)) for e in (-2.0, -3.0, -4.0, -5.0)]
    assert best == sorted(best) and best[0] < best[-1]

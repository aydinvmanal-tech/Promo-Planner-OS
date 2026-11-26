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

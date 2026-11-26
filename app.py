"""
app.py: the Promo Planner user interface.

This file is UI only. Every number comes from promo_math.py; this file just
collects inputs, calls those functions, and formats the results.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import json
from typing import Optional

import altair as alt
import pandas as pd
import streamlit as st

from promo_math import (
    MAX_DISCOUNT,
    PromoInputs,
    PromoResult,
    discount_profit_curve,
    evaluate_promo,
    find_best_discount,
    incremental_profit_at_lift,
)

# ---------------------------------------------------------------------------
# Constants: colors, example products, retailers
# ---------------------------------------------------------------------------

NAVY = "#0B1F3A"
ACCENT = "#2F80ED"
GREEN = "#1E9E6A"
RED = "#D64545"
MUTED = "#6B7A90"
GRID = "#E3E7EE"

# Illustrative defaults only, not real company data.
# (price $, baseline units per week, unit cost $)
PRODUCTS = {
    "Herbal supplement (60 ct)":     {"price": 19.99, "units": 1200, "cost": 5.50},
    "Face wash (150 ml)":            {"price": 6.99,  "units": 3000, "cost": 1.80},
    "Toothpaste (4 oz)":             {"price": 5.49,  "units": 2500, "cost": 1.40},
    "Baby lotion (200 ml)":          {"price": 8.49,  "units": 1500, "cost": 2.30},
    "Liver-support capsules (60 ct)": {"price": 24.99, "units": 800,  "cost": 6.50},
}
CUSTOM = "Custom"

# Typical share of the shelf price the retailer keeps (editable in the sidebar).
RETAILERS = {"Walmart": 25.0, "Target": 30.0, "CVS": 35.0, "Amazon": 15.0}

# Default promos for the A/B/C comparison: (discount %, weeks, fixed cost $)
SCENARIO_DEFAULTS = {
    "A": (20.0, 4, 3000.0),
    "B": (10.0, 2, 1000.0),
    "C": (30.0, 2, 3000.0),
}


# ---------------------------------------------------------------------------
# Formatting helpers: one place so every number looks the same
# ---------------------------------------------------------------------------

# Rules: totals in whole dollars, per-unit prices with cents, every percentage
# to 1 decimal, and a true minus sign (−) so text matches the chart axes.
MINUS = "\u2212"


def money(x: float, cents: bool = False) -> str:
    """$1,234 or −$1,234 (or $12.34 with cents=True)."""
    s = f"${abs(x):,.2f}" if cents else f"${abs(x):,.0f}"
    return f"{MINUS}{s}" if x < -0.005 else s


def signed_money(x: float) -> str:
    """+$1,234 / −$1,234, for 'vs. no promo' numbers."""
    return ("+" if x >= 0 else MINUS) + money(abs(x))


def pct(x: Optional[float]) -> str:
    """Decimal → '40.0%'. None → '—'."""
    return "—" if x is None else f"{x * 100:,.1f}%".replace("-", MINUS)


def num(x: float, decimals: int = 1) -> str:
    """Plain number with a true minus sign, e.g. elasticity −2.0."""
    return f"{x:,.{decimals}f}".replace("-", MINUS)


def weeks_text(w: float) -> str:
    """'1 week' / '4 weeks'."""
    return f"{w:.0f} week" + ("" if w == 1 else "s")


def units(x: float) -> str:
    return f"{x:,.0f}"


def esc(text: str) -> str:
    """Streamlit markdown treats $...$ as a math formula. Swap $ for its HTML
    entity so dollar amounts always show as plain text."""
    return text.replace("$", "&#36;")


def inline(df: pd.DataFrame) -> alt.Data:
    """Embed a table's rows directly inside the chart.

    By default Streamlit sends chart data separately from the chart's design.
    In this Streamlit version that separate data goes missing when an input
    changes, which leaves the chart blank. Inline data travels with the chart,
    so every update is complete. (Our charts are at most a few hundred points.)
    The JSON round-trip turns numpy numbers into plain Python numbers.
    """
    return alt.Data(values=json.loads(df.to_json(orient="records")))


def show_chart(target, chart) -> None:
    """Draw a chart full-width in the given place (page or column)."""
    target.altair_chart(chart, use_container_width=True)


# ---------------------------------------------------------------------------
# Page setup and light CSS polish
# ---------------------------------------------------------------------------

st.set_page_config(page_title="Promo Planner", page_icon="📈", layout="wide")

st.markdown(
    f"""
    <style>
      .block-container {{ padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1250px; }}
      h1, h2, h3 {{ color: {NAVY}; letter-spacing: -0.01em; }}
      section[data-testid="stSidebar"] {{ width: 320px !important; }}
      .pp-sub {{ color: {MUTED}; margin-top: -0.6rem; margin-bottom: 1.6rem; }}
      .pp-verdict {{ border-radius: 10px; padding: 1.3rem 1.6rem; margin-bottom: 1.4rem; }}
      .pp-verdict .big {{ font-size: 1.55rem; font-weight: 700; line-height: 1.3; }}
      .pp-verdict .small {{ font-size: 1rem; margin-top: 0.35rem; opacity: 0.9; }}
      .pp-verdict.compact {{ padding: 1rem 1.4rem; }}
      .pp-verdict.compact .big {{ font-size: 1.2rem; }}
      .pp-card {{ border: 1px solid {GRID}; border-radius: 10px; padding: 0.9rem 1rem;
                 background: #FFFFFF; min-height: 118px; }}
      .pp-card .lbl {{ font-size: 0.72rem; color: {MUTED}; text-transform: uppercase;
                      letter-spacing: 0.03em; white-space: nowrap; }}
      .pp-card .val {{ font-size: 1.45rem; font-weight: 700; color: {NAVY}; margin: 0.2rem 0; }}
      .pp-card .sub {{ font-size: 0.8rem; color: {MUTED}; }}
      .pp-card.key {{ border: 2px solid {ACCENT}; }}
      table.pp-table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
      table.pp-table th, table.pp-table td {{ padding: 0.5rem 0.8rem; text-align: right;
                                             border: none; border-bottom: 1px solid {GRID}; }}
      table.pp-table th:first-child, table.pp-table td:first-child {{ text-align: left; color: {MUTED}; }}
      table.pp-table th {{ color: {NAVY}; font-weight: 700; }}
      table.pp-table .best {{ background: #EAF2FD; }}
      table.pp-table th.best {{ color: {ACCENT}; }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Sidebar inputs
# ---------------------------------------------------------------------------
# Streamlit widgets remember their value in st.session_state under their `key`.
# When the product or retailer changes, a callback overwrites the related
# fields with that choice's defaults. The user can still edit them afterwards.

def init_state() -> None:
    first = next(iter(PRODUCTS))
    defaults = {
        "product": first,
        "price": PRODUCTS[first]["price"],
        "units": PRODUCTS[first]["units"],
        "cost": PRODUCTS[first]["cost"],
        "retailer": "Walmart",
        "margin": RETAILERS["Walmart"],
        "discount": 20.0,
        "weeks": 4,
        "elasticity": -2.0,
        "fixed_cost": 3000.0,
        "dip": 20.0,
        "cannib": 0.0,
        "cannib_ppu": None,   # None = use this product's regular profit per unit
    }
    for name, (d, w, f) in SCENARIO_DEFAULTS.items():
        defaults.update({f"sc_{name}_disc": d, f"sc_{name}_weeks": w, f"sc_{name}_fixed": f})
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def on_product_change() -> None:
    p = PRODUCTS.get(st.session_state.product)
    if p:  # "Custom" keeps whatever is already typed in
        st.session_state.price = p["price"]
        st.session_state.units = p["units"]
        st.session_state.cost = p["cost"]


def on_retailer_change() -> None:
    st.session_state.margin = RETAILERS[st.session_state.retailer]


init_state()

with st.sidebar:
    st.markdown("## Assumptions")

    st.markdown("#### Product")
    st.selectbox("Product", list(PRODUCTS) + [CUSTOM], key="product", on_change=on_product_change,
                 label_visibility="collapsed")
    st.number_input("Regular shelf price ($)", min_value=0.0, step=0.50, format="%.2f", key="price")
    st.number_input("Baseline units per week", min_value=0, step=100, key="units",
                    help="Units you normally sell in a week with no promotion.")
    st.number_input("Unit cost / COGS ($)", min_value=0.0, step=0.10, format="%.2f", key="cost")

    st.markdown("#### Retailer")
    st.selectbox("Retailer", list(RETAILERS), key="retailer", on_change=on_retailer_change,
                 label_visibility="collapsed")
    st.number_input("Retailer margin / fee (%)", min_value=0.0, max_value=99.0, step=1.0,
                    format="%.1f", key="margin",
                    help="Share of the shelf price the retailer keeps.")

    st.markdown("#### Promotion")
    st.slider("Discount (%)", 0.0, 100.0, step=1.0, format="%.0f%%", key="discount")
    st.slider("Promo length (weeks)", 1, 12, key="weeks")
    st.slider("Price elasticity", -5.0, 0.0, step=0.1, format="%.1f", key="elasticity",
              help="How strongly shoppers react to price: −2.0 means a 10% price cut "
                   "lifts units about 20%.")
    st.number_input("Fixed promo cost ($)", min_value=0.0, step=500.0, format="%.0f",
                    key="fixed_cost", help="One-off costs: display fees, ad spend, etc.")
    st.slider("Post-promo dip (%)", 0.0, 100.0, step=5.0, format="%.0f%%", key="dip",
              help="Share of the EXTRA promo units that are really future sales pulled "
                   "forward (customers stocked up), so they're lost after the promo.")
    st.slider("Cannibalization (%)", 0.0, 50.0, step=1.0, format="%.0f%%", key="cannib",
              help="Share of the EXTRA promo units that are shoppers switching from our "
                   "other full-price products, not new sales.")
    # Leave this box empty to use the promoted product's own regular profit per unit.
    _own_ppu = st.session_state.price * (1 - st.session_state.margin / 100) - st.session_state.cost
    st.number_input("Profit per cannibalized unit ($)", min_value=0.0, step=0.25,
                    format="%.2f", key="cannib_ppu",
                    placeholder=f"Default: {money(_own_ppu, cents=True)}",
                    help="Average profit we lose on each sale of another product that the "
                         "promo steals. Leave empty to use this product's regular profit "
                         "per unit.")


def build_inputs(discount_pct: float, weeks: int, fixed_cost: float) -> PromoInputs:
    """Combine sidebar values with a specific discount / length / fixed cost."""
    s = st.session_state
    return PromoInputs(
        regular_price=s.price,
        baseline_units=s.units,
        unit_cost=s.cost,
        retailer_margin=s.margin / 100,
        discount=discount_pct / 100,
        weeks=weeks,
        elasticity=s.elasticity,
        fixed_cost=fixed_cost,
        post_promo_dip=s.dip / 100,
        cannibalization=s.cannib / 100,
        cannibalized_profit_per_unit=s.cannib_ppu,  # None → promo_math uses regular profit/unit
    )


inp = build_inputs(st.session_state.discount, st.session_state.weeks, st.session_state.fixed_cost)
res = evaluate_promo(inp)


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

st.markdown("# Promo Planner")
st.markdown(
    f'<div class="pp-sub">{st.session_state.product} · {st.session_state.retailer} · '
    f'{pct(st.session_state.discount / 100)} off for {weeks_text(st.session_state.weeks)}</div>',
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# 1. Verdict card
# ---------------------------------------------------------------------------

def verdict_text(r: PromoResult, i: PromoInputs) -> tuple:
    """Return (headline, detail, status) where status is 'good', 'bad' or 'neutral'."""
    good = r.incremental_profit >= 0
    amount = money(abs(r.incremental_profit))
    if i.baseline_units <= 0:
        return ("Enter baseline sales to evaluate this promo.",
                "Baseline units per week is zero, and a % lift on zero sales is still zero.",
                "neutral")
    if good:
        head = f"This promo MAKES {amount} more than running no promo."
    else:
        head = f"This promo LOSES {amount} compared with running no promo."

    if r.break_even_lift is None and r.negative_promo_margin:
        detail = ("No amount of extra sales can make it pay off: every unit sold at the "
                  "promo price loses money.")
    elif r.break_even_lift is None:
        detail = ("No amount of extra sales can make it pay off: each extra unit loses money "
                  "once the dip and cannibalization are counted.")
    elif good:
        detail = (f"It breaks even at a {pct(r.break_even_lift)} sales lift, "
                  f"and we project {pct(r.lift)}.")
    else:
        detail = (f"It only breaks even if sales rise more than {pct(r.break_even_lift)}. "
                  f"We project {pct(r.lift)}.")
    return head, detail, "good" if good else "bad"


head, detail, status = verdict_text(res, inp)
good = status == "good"
color, tint = {"good": (GREEN, "#E8F6EF"), "bad": (RED, "#FCECEC"),
               "neutral": (MUTED, "#F3F5F9")}[status]
st.markdown(
    esc(f"""<div class="pp-verdict" style="background:{tint}; border-left:6px solid {color};">
          <div class="big" style="color:{color};">{head}</div>
          <div class="small" style="color:{NAVY};">{detail}</div>
        </div>"""),
    unsafe_allow_html=True,
)

# Edge-case warnings
if inp.discount >= 1.0:
    st.warning(esc(f"A 100% discount gives the product away: you lose the full "
                   f"{money(inp.unit_cost, cents=True)} unit cost on every unit."))
elif res.negative_promo_margin:
    st.warning(esc(
        f"At the promo price you lose money on every unit sold: the brand nets "
        f"{money(res.promo_net_price, cents=True)} per unit but it costs "
        f"{money(inp.unit_cost, cents=True)} to make."
    ))
if res.regular_profit_per_unit < 0:
    st.warning("Even at the regular price this product loses money on every unit. "
               "Check the price, unit cost, and retailer margin.")


# ---------------------------------------------------------------------------
# 2. Metric row
# ---------------------------------------------------------------------------

def card(col, label: str, value: str, sub: str = "", key: bool = False, value_color: str = NAVY):
    col.markdown(
        esc(f"""<div class="pp-card {'key' if key else ''}">
              <div class="lbl">{label}</div>
              <div class="val" style="color:{value_color};">{value}</div>
              <div class="sub">{sub}</div>
            </div>"""),
        unsafe_allow_html=True,
    )


cols = st.columns(6)
card(cols[0], "Projected lift", pct(res.lift), f"elasticity {num(inp.elasticity)}")
card(cols[1], "Promo units", units(res.promo_units_total), f"vs. {units(res.baseline_units_total)} baseline")
card(cols[2], "Net revenue", money(res.promo_revenue), "after retailer margin")
card(cols[3], "Gross profit", money(res.promo_gross_profit),
     f"at {money(res.promo_profit_per_unit, cents=True)} per unit")
card(cols[4], "Profit vs. no promo", signed_money(res.incremental_profit), "all costs included",
     key=True, value_color={"good": GREEN, "bad": RED, "neutral": NAVY}[status])
card(cols[5], "Break-even lift", pct(res.break_even_lift),
     "needed to pay off" if res.break_even_lift is not None else "not reachable")

st.write("")


# ---------------------------------------------------------------------------
# 3. Profit vs. lift chart
# ---------------------------------------------------------------------------

st.markdown("### How much lift does it need?")
st.caption(esc("Profit vs. no promo at any actual sales lift. Above the dashed $0 line, the promo pays off."))

# x-axis: 0–150%, stretched if the projected or break-even point falls beyond it.
x_max = 150.0
for v in (res.lift, res.break_even_lift):
    if v is not None and v * 100 <= 400:
        x_max = max(x_max, v * 100 * 1.1)

curve = pd.DataFrame({"lift_pct": [x * x_max / 300 for x in range(301)]})
curve["profit"] = [incremental_profit_at_lift(inp, x / 100) for x in curve.lift_pct]
curve["gain"] = curve.profit.clip(lower=0)
curve["loss"] = curve.profit.clip(upper=0)
curve["lift_label"] = [pct(x / 100) for x in curve.lift_pct]

x_enc = alt.X(
    "lift_pct:Q", title="Actual sales lift",
    scale=alt.Scale(domain=[0, x_max], nice=False),
    axis=alt.Axis(values=list(range(0, int(x_max) + 1, 25)), labelExpr="datum.value + '%'"),
)
y_axis = alt.Axis(format="$,.0f", title="Profit vs. no promo")

gain_area = alt.Chart(inline(curve)).mark_area(color=GREEN, opacity=0.10).encode(x=x_enc, y=alt.Y("gain:Q", axis=y_axis))
loss_area = alt.Chart(inline(curve)).mark_area(color=RED, opacity=0.10).encode(x=x_enc, y="loss:Q")
line = alt.Chart(inline(curve)).mark_line(color=NAVY, strokeWidth=2.5).encode(
    x=x_enc, y="profit:Q",
    tooltip=[alt.Tooltip("lift_label:N", title="Sales lift"),
             alt.Tooltip("profit:Q", title="Profit vs. no promo", format="$,.0f")],
)
zero = alt.Chart(inline(pd.DataFrame({"y": [0]}))).mark_rule(color=MUTED, strokeDash=[4, 4]).encode(y="y:Q")

markers = [{"lift_pct": res.lift * 100, "profit": res.incremental_profit,
            "label": f"Projected: {pct(res.lift)}", "color": GREEN if good else RED}]
if res.break_even_lift is not None and res.break_even_lift * 100 <= x_max:
    markers.append({"lift_pct": res.break_even_lift * 100, "profit": 0.0,
                    "label": f"Break-even: {pct(res.break_even_lift)}", "color": ACCENT})
mk = pd.DataFrame(markers)

points = alt.Chart(inline(mk)).mark_point(size=140, filled=True, opacity=1).encode(
    x="lift_pct:Q", y="profit:Q", color=alt.Color("color:N", scale=None))
labels = alt.Chart(inline(mk)).mark_text(align="right", dx=-10, dy=-14, fontSize=13, fontWeight="bold").encode(
    x="lift_pct:Q", y="profit:Q", text="label:N", color=alt.Color("color:N", scale=None))

chart = (
    (gain_area + loss_area + zero + line + points + labels)
    .properties(height=380)
    .configure_axis(gridColor=GRID, labelColor=MUTED, titleColor=NAVY, domainColor=GRID,
                    labelFontSize=12, titleFontSize=13)
    .configure_view(strokeWidth=0)
)
show_chart(st, chart)
if res.break_even_lift is not None and res.break_even_lift * 100 > x_max:
    st.caption(f"Break-even ({pct(res.break_even_lift)}) is beyond the right edge of the chart.")


# ---------------------------------------------------------------------------
# 3b. Best discount finder
# ---------------------------------------------------------------------------
# Try every discount from 0% to 60% with all other sidebar assumptions fixed.
# All the math is in promo_math.find_best_discount(); this only displays it.

st.markdown("### What discount should we run?")
st.caption("Profit vs. no promo at every discount from 0% to 60%, holding all other "
           "sidebar assumptions fixed.")

sweep = find_best_discount(inp)
cur_disc = inp.discount
lo, hi = sweep.break_even_low, sweep.break_even_high

# Headline: best discount and where profit runs out, or a plain "none".
if status == "neutral":
    f_head = "Enter baseline sales to find the best discount."
    f_detail = "Baseline units per week is zero, so no discount changes anything."
elif sweep.any_profitable:
    f_head = (f"Best discount: {pct(sweep.best_discount)} "
              f"({signed_money(sweep.best_profit)} vs. no promo).")
    below = lo is not None and lo > 0
    above = hi is not None and hi < MAX_DISCOUNT - 1e-9
    if below and above:
        f_head += f" Anything below {pct(lo)} or above {pct(hi)} loses money."
    elif below:
        f_head += f" Anything below {pct(lo)} loses money."
    elif above:
        f_head += f" Anything above {pct(hi)} loses money."
    else:
        f_head += f" Every discount up to {pct(MAX_DISCOUNT)} beats running no promo."
    f_detail = (f"Your current promo ({pct(cur_disc)} off) earns "
                f"{signed_money(res.incremental_profit)} vs. no promo.")
else:
    f_head = "At these assumptions, no discount beats running no promo."
    if inp.elasticity == 0:
        f_detail = ("Shoppers don't react to price (elasticity 0.0), so every discount "
                    "just gives money away.")
    elif inp.fixed_cost > 0 and sweep.best_profit + inp.fixed_cost > 0:
        f_detail = (f"The best discount ({pct(sweep.best_discount)}) earns "
                    f"{money(sweep.best_profit + inp.fixed_cost)} before the "
                    f"{money(inp.fixed_cost)} fixed promo cost, which isn't enough to cover it.")
    else:
        f_detail = "The extra sales never make up for the discount given away."

f_status = "neutral" if status == "neutral" else ("good" if sweep.any_profitable else "bad")
f_color, f_tint = {"good": (GREEN, "#E8F6EF"), "bad": (RED, "#FCECEC"),
                   "neutral": (MUTED, "#F3F5F9")}[f_status]
st.markdown(
    esc(f"""<div class="pp-verdict compact" style="background:{f_tint}; border-left:6px solid {f_color};">
          <div class="big" style="color:{f_color};">{f_head}</div>
          <div class="small" style="color:{NAVY};">{f_detail}</div>
        </div>"""),
    unsafe_allow_html=True,
)

# Chart: the profit "hill" across discounts, same styling as the lift chart.
dcurve = pd.DataFrame({"disc_pct": [d_ * 100 for d_ in sweep.discounts], "profit": sweep.profits})
dcurve["gain"] = dcurve.profit.clip(lower=0)
dcurve["loss"] = dcurve.profit.clip(upper=0)
dcurve["disc_label"] = [pct(d_) for d_ in sweep.discounts]

dx_enc = alt.X(
    "disc_pct:Q", title="Discount",
    scale=alt.Scale(domain=[0, MAX_DISCOUNT * 100], nice=False),
    axis=alt.Axis(values=list(range(0, int(MAX_DISCOUNT * 100) + 1, 10)),
                  labelExpr="datum.value + '%'"),
)
# Leave headroom above and below the curve so the point labels always fit.
_ys = sweep.profits + [0.0, res.incremental_profit]
_span = (max(_ys) - min(_ys)) or 1.0
d_ydomain = [min(_ys) - 0.12 * _span, max(_ys) + 0.15 * _span]
d_layers = [
    alt.Chart(inline(dcurve)).mark_area(color=GREEN, opacity=0.10).encode(
        x=dx_enc, y=alt.Y("gain:Q", axis=alt.Axis(format="$,.0f", title="Profit vs. no promo"),
                          scale=alt.Scale(domain=d_ydomain, nice=False))),
    alt.Chart(inline(dcurve)).mark_area(color=RED, opacity=0.10).encode(x=dx_enc, y="loss:Q"),
    alt.Chart(inline(pd.DataFrame({"y": [0]}))).mark_rule(color=MUTED, strokeDash=[4, 4]).encode(y="y:Q"),
    alt.Chart(inline(dcurve)).mark_line(color=NAVY, strokeWidth=2.5).encode(
        x=dx_enc, y="profit:Q",
        tooltip=[alt.Tooltip("disc_label:N", title="Discount"),
                 alt.Tooltip("profit:Q", title="Profit vs. no promo", format="$,.0f")]),
]


def marker(x_pct: float, y: float, label: str, color: str, filled: bool,
           dx: int, dy: int, align: str) -> list:
    """One labelled point: a dot (or ring) plus bold text offset from it."""
    m = pd.DataFrame({"x": [x_pct], "y": [y], "label": [label]})
    dot = alt.Chart(inline(m)).mark_point(size=150, filled=filled, opacity=1, color=color,
                                  strokeWidth=2.5).encode(x="x:Q", y="y:Q")
    txt = alt.Chart(inline(m)).mark_text(align=align, dx=dx, dy=dy, fontSize=13, fontWeight="bold",
                                 color=color).encode(x="x:Q", y="y:Q", text="label:N")
    return [dot, txt]


same_point = abs(cur_disc - sweep.best_discount) < 0.005
best_color = GREEN if sweep.any_profitable else MUTED
best_word = "Best" if sweep.any_profitable else "Least loss"
best_label = (f"{best_word} = your promo: {pct(sweep.best_discount)}" if same_point
              else f"{best_word}: {pct(sweep.best_discount)}")
# Best point: label above it. Your promo: label below it. Break-even: above-right.
# Near the chart's left or right edge, the label leans inward so it isn't cut off.
if sweep.best_discount < 0.05:
    b_dx, b_align = -4, "left"
elif sweep.best_discount > MAX_DISCOUNT - 0.05:
    b_dx, b_align = 4, "right"
else:
    b_dx, b_align = 0, "center"
# A winning point sits at the top of the hill, so its label goes above it. When nothing
# wins, the curve is entirely below the dashed $0 line, so the label goes underneath.
b_dy = -16 if sweep.any_profitable else 20
d_layers += marker(sweep.best_discount * 100, sweep.best_profit, best_label, best_color,
                   True, b_dx, b_dy, b_align)
if not same_point and cur_disc <= MAX_DISCOUNT + 1e-9:
    d_layers += marker(cur_disc * 100, res.incremental_profit, f"Your promo: {pct(cur_disc)}",
                       NAVY, False, 0, 22, "center")
if sweep.any_profitable and hi is not None and hi < MAX_DISCOUNT - 1e-9:
    d_layers += marker(hi * 100, 0.0, f"Break-even: {pct(hi)}", ACCENT, True, 10, -12, "left")

show_chart(
    st,
    alt.layer(*d_layers).properties(height=380)
    .configure_axis(gridColor=GRID, labelColor=MUTED, titleColor=NAVY, domainColor=GRID,
                    labelFontSize=12, titleFontSize=13)
    .configure_view(strokeWidth=0),
)
notes = []
if cur_disc > MAX_DISCOUNT + 1e-9:
    notes.append(f"Your current promo ({pct(cur_disc)} off) is beyond the "
                 f"{pct(MAX_DISCOUNT)} range shown.")
nm = sweep.negative_margin_from
if nm is not None and nm > 0:
    notes.append(f"Above {pct(nm)} off, each unit sold at the promo price loses money.")
if notes:
    st.caption(" ".join(notes))


# ---------------------------------------------------------------------------
# 4. Scenario comparison (A / B / C)
# ---------------------------------------------------------------------------

st.markdown("### Compare promos")
st.caption("Each promo uses the sidebar's product, retailer, elasticity, dip, and "
           "cannibalization. Only the deal terms change.")

n = st.radio("Promos to compare", [2, 3], index=1, horizontal=True)
names = list(SCENARIO_DEFAULTS)[:n]

input_cols = st.columns(3)
for name, col in zip(names, input_cols):
    with col.container(border=True):
        st.markdown(f"**Promo {name}**")
        st.slider("Discount (%)", 0.0, 100.0, step=1.0, format="%.0f%%", key=f"sc_{name}_disc")
        st.slider("Promo length (weeks)", 1, 12, key=f"sc_{name}_weeks")
        st.number_input("Fixed promo cost ($)", min_value=0.0, step=500.0, format="%.0f",
                        key=f"sc_{name}_fixed")

scen = {}
for name in names:
    s = st.session_state
    i = build_inputs(s[f"sc_{name}_disc"], s[f"sc_{name}_weeks"], s[f"sc_{name}_fixed"])
    scen[name] = (i, evaluate_promo(i))

best = max(scen, key=lambda k: scen[k][1].incremental_profit)
best_profitable = scen[best][1].incremental_profit >= 0

# Side-by-side table, rendered as HTML so the best column can be highlighted.
rows = [
    ("Discount",            lambda i, r: pct(i.discount)),
    ("Promo length",        lambda i, r: weeks_text(i.weeks)),
    ("Fixed promo cost",    lambda i, r: money(i.fixed_cost)),
    ("Promo shelf price",   lambda i, r: money(r.promo_price, cents=True)),
    ("Projected lift",      lambda i, r: pct(r.lift)),
    ("Break-even lift",     lambda i, r: pct(r.break_even_lift)),
    ("Promo units",         lambda i, r: units(r.promo_units_total)),
    ("Net revenue",         lambda i, r: money(r.promo_revenue)),
    ("Cannibalization cost", lambda i, r: money(r.cannibalization_cost)),
    ("Profit vs. no promo", lambda i, r: f"<b>{signed_money(r.incremental_profit)}</b>"),
]
best_tag = "★ Best" if best_profitable else "★ Least loss"
header = "".join(
    f'<th class="{"best" if k == best else ""}">Promo {k}{" · " + best_tag if k == best else ""}</th>'
    for k in names
)
body = ""
for label, fn in rows:
    cells = "".join(f'<td class="{"best" if k == best else ""}">{fn(*scen[k])}</td>' for k in names)
    body += f"<tr><td>{label}</td>{cells}</tr>"

tcol, ccol = st.columns([1.15, 1])
tcol.markdown(esc(f'<table class="pp-table"><tr><th></th>{header}</tr>{body}</table>'), unsafe_allow_html=True)

bars_df = pd.DataFrame({
    "promo": [f"Promo {k}" for k in names],
    "profit": [scen[k][1].incremental_profit for k in names],
    "color": [ACCENT if k == best else "#B7C2D3" for k in names],
    "label": [signed_money(scen[k][1].incremental_profit) for k in names],
})
bars = alt.Chart(inline(bars_df)).mark_bar(cornerRadius=3, size=46).encode(
    x=alt.X("promo:N", title=None, axis=alt.Axis(labelAngle=0)),
    y=alt.Y("profit:Q", title="Profit vs. no promo", axis=alt.Axis(format="$,.0f"),
            scale=alt.Scale(domain=[min(0, bars_df.profit.min() * 1.2), max(0, bars_df.profit.max() * 1.2)])),
    color=alt.Color("color:N", scale=None),
    tooltip=[alt.Tooltip("promo:N"), alt.Tooltip("profit:Q", format="$,.0f", title="Profit vs. no promo")],
)
# Value labels: above positive bars, below negative ones (two layers, one per side).
_text = alt.Chart(inline(bars_df)).encode(x="promo:N", y="profit:Q", text="label:N")
bar_text = (
    _text.mark_text(fontWeight="bold", fontSize=12, color=NAVY, dy=-10)
    .transform_filter(alt.datum.profit >= 0)
    + _text.mark_text(fontWeight="bold", fontSize=12, color=NAVY, dy=12)
    .transform_filter(alt.datum.profit < 0)
)
bar_zero = alt.Chart(inline(pd.DataFrame({"y": [0]}))).mark_rule(color=MUTED).encode(y="y:Q")
show_chart(
    ccol,
    (bars + bar_zero + bar_text).properties(height=320)
    .configure_axis(gridColor=GRID, labelColor=MUTED, titleColor=NAVY, domainColor=GRID)
    .configure_view(strokeWidth=0),
)


# ---------------------------------------------------------------------------
# 5. How this is calculated
# ---------------------------------------------------------------------------

with st.expander("How this is calculated"):
    U = res.baseline_units_total
    # Best-discount hill: profit(δ) = A·δ² + B·δ + C, so a = −A and b = B.
    _A, _B, _ = discount_profit_curve(inp)
    if -_A > 0:
        _best_text = (
            f"The top of the hill is at **δ\\* = b ÷ 2a**. With your numbers, a = {money(-_A)} "
            f"and b = {money(_B)}, so the exact best discount is "
            f"**{pct(sweep.exact_best_discount)}** (kept within {pct(0)} to {pct(MAX_DISCOUNT)}). "
            f"The chart tests every 1% step and picks **{pct(sweep.best_discount)}**. "
            f"The break-even discounts are where the hill crosses $0, found with the "
            f"quadratic formula."
        )
    else:
        _best_text = ("With your numbers, a = $0 (no elasticity or no baseline sales), so there "
                      "is no hill: profit only falls as the discount grows, and the best "
                      "discount is 0%.")
    # Profit lost per cannibalized unit: the user's number, or this product's own.
    k = inp.cannibalized_profit_per_unit
    if k is None:
        k = res.regular_profit_per_unit
    st.markdown(esc(
        f"""
Each step below shows the formula with the **current sidebar numbers** plugged in.

| Step | Formula | Your numbers |
|---|---|---|
| Promo price | regular price × (1 − discount) | {money(inp.regular_price, True)} × (1 − {pct(inp.discount)}) = **{money(res.promo_price, True)}** |
| Projected lift | elasticity × (−discount) | {num(inp.elasticity)} × −{pct(inp.discount)} = **{pct(res.lift)}** |
| Net price to brand | price × (1 − retailer margin) | regular **{money(res.regular_net_price, True)}**, promo **{money(res.promo_net_price, True)}** |
| Profit per unit | net price − unit cost | regular **{money(res.regular_profit_per_unit, True)}**, promo **{money(res.promo_profit_per_unit, True)}** |
| Baseline profit | baseline units × weeks × regular profit/unit | {units(U)} × {money(res.regular_profit_per_unit, True)} = **{money(res.baseline_profit)}** |
| Promo units | baseline units × weeks × (1 + lift) | {units(U)} × (1 + {pct(res.lift)}) = **{units(res.promo_units_total)}** |
| Post-promo dip units | dip % × (promo units − baseline units) | {pct(inp.post_promo_dip)} × {units(res.incremental_units)} = **{units(res.dip_units)}** |
| Cannibalized units | cannibalization % × (promo units − baseline units) | {pct(inp.cannibalization)} × {units(res.incremental_units)} = **{units(res.cannibalized_units)}** |
| Cannibalization cost | cannibalized units × profit per cannibalized unit | {units(res.cannibalized_units)} × {money(k, True)} = **{money(res.cannibalization_cost)}** |
| Promo profit | promo units × promo profit/unit − fixed cost − dip units × regular profit/unit − cannibalization cost | {money(res.promo_gross_profit)} − {money(inp.fixed_cost)} − {money(res.dip_units * res.regular_profit_per_unit)} − {money(res.cannibalization_cost)} = **{money(res.promo_profit)}** |
| **Profit vs. no promo** | promo profit − baseline profit | **{signed_money(res.incremental_profit)}** |

**Break-even lift.** Promo profit rises in a straight line with lift, so we can solve
for the lift *L* where promo profit equals baseline profit. With *U* = baseline units over
the promo period, *ur* / *up* = regular / promo profit per unit, *F* = fixed cost,
*d* = dip share, *c* = cannibalization share and *k* = profit per cannibalized unit:

> U·(1+L)·up − F − d·U·L·ur − c·U·L·k = U·ur  →  **L = [U·(ur − up) + F] ÷ [U·(up − d·ur − c·k)]**

In words: the top is the profit you **give away** (the discount on units you'd have sold
anyway, plus fixed costs). The bottom is what each extra unit **earns back**: its promo
profit, minus the share that's really a future sale (dip) and minus the share stolen
from our other products (cannibalization). With your numbers, each extra unit earns
{money(res.promo_profit_per_unit, True)} − {money(inp.post_promo_dip * res.regular_profit_per_unit, True)}
− {money(inp.cannibalization * k, True)} = **{money(res.promo_profit_per_unit - inp.post_promo_dip * res.regular_profit_per_unit - inp.cannibalization * k, True)}**.
If that is zero or negative, no lift can ever pay off.

**Best discount.** Two things change in a straight line as the discount *δ* grows: the
lift rises (lift = |e| × δ) and the promo profit per unit falls (ur − n × δ, where *n* =
regular net price to brand = {money(res.regular_net_price, True)}). Profit vs. no promo
multiplies the two, so it's a hill-shaped curve (a quadratic):

> profit vs. no promo = −a·δ² + b·δ − F, with **a = U·|e|·n** and **b = U·[|e|·(ur·(1 − d) − c·k) − n]**

{_best_text}

**Limitations to keep in mind**
- *Lift is a straight-line approximation.* Real shoppers don't respond linearly; deep
  discounts (roughly 30%+) are where this is least reliable.
- *Elasticity is an input, not a measurement.* The verdict is only as good as that number.
  Past promo results are the best way to estimate it.
- *Cannibalization is one flat %.* In reality it depends on which products shoppers
  switch from. It's also counted separately from the dip, so if both are high some
  lost sales may be counted twice.
- *Not modeled:* retailer co-funding of the discount, competitor reactions, and
  long-term brand effects.
        """
    ), unsafe_allow_html=True)

st.caption("Example products use illustrative numbers, not actual company data. "
           "Every number above is an estimate from the assumptions in the sidebar.")

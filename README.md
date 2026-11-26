# Promo Planner

**"If we run this discount, do we actually make money?"**

Promo Planner is a small offline tool for answering that question. You enter a
product, a retailer and a promotion (discount, length, costs). It tells you how
much profit the promo makes or loses **compared with not running it at all**, and
how big the sales lift would need to be to break even.

## What it shows

1. **Verdict.** One sentence: does this promo make or lose money, and what lift does
   it need to break even?
2. **Key numbers.** Projected lift, promo units, net revenue, gross profit,
   profit vs. no promo, and break-even lift.
3. **"What if" chart.** Profit vs. no promo for any actual lift from 0% to 150%, with
   the break-even and projected points marked. This is useful when you don't fully
   trust the elasticity number.
4. **Best discount finder.** Tries every discount from 0% to 60% with everything else
   held fixed. It names the most profitable discount and the point where discounts
   start losing money, and shows where your current promo sits on the curve. If no
   discount beats running no promo, it says so.
5. **Compare promos.** Set up 2–3 deals (A/B/C) side by side. The best one (or the
   least bad) is highlighted.
6. **How this is calculated.** Every formula, with your current numbers plugged in.

## How to run

Requires Python 3.9+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

streamlit run app.py      # opens in your browser
pytest -q                 # runs the math tests
```

Everything runs locally: no internet, APIs, or database needed.

## Deploy (Streamlit Community Cloud, free)

1. Push this folder to a GitHub repository (private is fine).
2. Sign in at share.streamlit.io with GitHub and click **Create app**.
3. Choose the repository, branch `main`, and main file `app.py`.
4. Under **Advanced settings**, pick Python **3.12**, then click **Deploy**.

The app has no secrets, API keys, or database, so nothing else needs configuring.

## Files

| File | What it does |
|---|---|
| `app.py` | The user interface only. It collects inputs and displays results. |
| `promo_math.py` | All the math, as plain Python functions. |
| `test_promo_math.py` | Tests whose expected answers were worked out by hand. |
| `.streamlit/config.toml` | Colors and theme. |

## The math in plain English

**1. The price drops.**
Promo price = regular price × (1 − discount). A $20 item at 20% off sells for $16.

**2. Sales go up, by how much?**
Projected lift = elasticity × (−discount). *Elasticity* measures how strongly shoppers
react to price. At −2, every 1% price cut adds about 2% more units, so 20% off gives
about a 40% lift.

**3. The retailer takes its share.**
Net price to brand = price × (1 − retailer margin). If the shopper pays $16 and Walmart
keeps 25%, the brand receives $12.

**4. What each unit earns.**
Profit per unit = net price − unit cost. Discounts hit this hard: a 20% discount can
easily cut per-unit profit by 30% or more, because the cost to make the product doesn't
go down.

**5. Compare two worlds.**
- *No promo:* baseline units × weeks × regular profit per unit.
- *Promo:* promo units × weeks × promo profit per unit − fixed costs (displays, ads)
  − post-promo dip − cannibalization.

The **post-promo dip** captures shoppers who stocked up. If the dip is 20%, then 20%
of the *extra* units sold during the promo are sales you'd have made later anyway, so
their regular profit is subtracted.

**Cannibalization** captures shoppers who would have bought one of *our other*
full-price products instead. If cannibalization is 25%, then a quarter of the extra
units aren't new sales at all, so we subtract the profit we lose on those other
products. By default that is assumed to equal the promoted product's own regular
profit per unit, and you can type in a different number.

**6. Profit vs. no promo = promo profit − baseline profit.** This is the key number.

**7. Break-even lift.** Promo profit rises in a straight line as lift increases, so we
can solve exactly for the lift where it equals baseline profit:

```
L* = [U × (ur − up) + F] ÷ [U × (up − d × ur − c × k)]

U  = baseline units over the promo period
ur = regular profit per unit      up = promo profit per unit
F  = fixed promo cost             d  = post-promo dip share
c  = cannibalization share        k  = profit per cannibalized unit
```

The top of the fraction is the money you **give away**: the discount on units you'd
have sold anyway, plus fixed costs. The bottom is what each extra unit **earns back**
after the dip and cannibalization take their share.
If the bottom is zero or negative, no lift can ever pay off, and the app says so.

**8. Best discount.** A bigger discount does two things at once. It brings in more
extra units (lift = |elasticity| × discount), and it shrinks the profit on *every*
unit, including the ones you'd have sold anyway. Multiply those together and profit
vs. no promo traces a **hill**:

```
profit vs. no promo = −a·δ² + b·δ − F

δ = discount                      n = regular net price per unit
a = U × |e| × n                   b = U × [ |e| × (ur × (1 − d) − c × k) − n ]
```

The top of the hill is at **δ\* = b ÷ 2a**. The app tries every 1% step from 0% to 60%
using the same profit formula as everything else, picks the highest point, and uses
the exact formula to find where the hill crosses $0. Those crossings are the lowest
and highest discounts that still break even. If *b* is zero or negative, the hill
never rises: every discount loses money, and the best choice is not to discount.

## Limitations

- **The lift is a straight-line estimate.** Real demand curves bend, so deep discounts
  (roughly 30%+) are where the estimate is weakest.
- **Elasticity is an assumption.** The answer is only as good as this number. The best
  source is your own past promo data.
- **Cannibalization is a single flat %.** It is counted separately from the dip, so if
  both are set high, some lost sales may be counted twice.
- **Not modeled:** retailer funding of part of the discount, competitor reactions, and
  long-term brand effects.
- Example products use **illustrative numbers**, not real company data.

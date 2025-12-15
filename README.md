# FX Regression

This note summarizes the modelling logic, core formulas, and takeaways, using only mid prices and the charts already produced in the notebooks.

However, this is just an analysis, this only works in environments with zero spread and almost instant execution.

## Data and Split

- Instrument: AUDUSD, 1-minute bars, `<CLOSE>` treated as mid.
- Split: first ~80% In-Sample (IS), last ~20% Out-of-Sample (OS).

## Model

### AR(p)

We model the price level directly as

$$
y_t = c + \sum_{i=1}^{p} \phi_i\, y_{t-i} + \varepsilon_t, \qquad \varepsilon_t \sim (0,\sigma^2).
$$

Final choice: AR(2). Forecast equation:

$$
\hat{y}_{t+1} = c + \phi_1 y_t + \phi_2 y_{t-1}.
$$

- **Near–unit-root**: the sum $ \phi_1 + \phi_2 \approx 0.998 $, which is very close to 1, implying strong persistence.

- **Intercept interpretation**:
  - If $ \sum_i \phi_i = 1 $ (unit root), the intercept $ c $ is the per-step drift.
  - If $ \sum_i \phi_i < 1 $ (near-stationary), the long-run mean is

  $$
  \mu = \frac{c}{1-\phi_1-\phi_2}.
  $$

A small positive $c$ with $\phi_1 + \phi_2 \lesssim 1$ implies a mildly upward long-run level; the per-step drift remains small.


### ARMA(2,0)

The ARMA grid selects ARMA(2,0), which is algebraically the same AR(2) form above; this corroborates the AR result.

## Signal and Returns

- One-step-ahead forecast at time $t$: $\hat{y}_{t+1}$.
- Position for bar $t$:
  $$
  s_t = \operatorname{sign}(\hat{y}_t - y_{t-1}) \in \{-1,0,1\},
  $$
  so we compare the forecast for the current bar to the last realized price (shifted by one bar to avoid look-ahead). The first usable bar uses $s_t=0$.
- Simple gross return for bar $t$: $r_t = \dfrac{y_t}{y_{t-1}} - 1$.
- Strategy return: $r_t^{\text{strat}} = s_{t-1} \cdot r_t$.

## Results (Charts)

#### Notebook: `AR_AUDUSD_1m.ipynb`
![AR(2) strategy — IS + OS](<results\AR(2)_AUDUSD_1m.png>)  
IS Sharpe: 5.1020, Max Drawdown: 3.08%
<br>
OS Sharpe: 6.7007, Max Drawdown: 1.23%
<br>
Entire Sharpe: 5.3881, Max Drawdown: 3.08%

#### Notebook: `ARMA_AUDUSD_1m.ipynb`
![ARMA(2,0) strategy — IS + OS](<results\ARMA(2,0)_AUDUSD_1m.png>)  
IS Sharpe = 3.11, Drawdown = 3.44%
<br>
OS Sharpe = 6.23, Drawdown = 1.84%
<br>
Combined Sharpe = 3.68, Drawdown = 3.44%

## Interpretation

- Near–unit-root AR(2) implies: today $\approx$ yesterday plus noise; pure price-only predictability is limited.
- A small positive $c$ with $\phi_1 + \phi_2 \lesssim 1$ yields a mild upward tendency in levels, not a large per-minute edge.
- Simple one-bar reversal/continuation rules derived from $\hat y$ can perform on recent samples but are fragile to costs.
- Sharpe is deceiving, as the data is limited, starting from only 3 months ago, this is prone to overfitting

## TODO
- VAR(p)
- State space models

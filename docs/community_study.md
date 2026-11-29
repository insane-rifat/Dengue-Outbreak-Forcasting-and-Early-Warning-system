# Community-trained models, tested on official DGHS 2026 weeks

Run on 2026-11-29. Error is MAE in weekly admissions (lower is better).

- Training data is COMMUNITY data (unverified secondary sources: a Kaggle-style upload for 2019-2021 and Mendeley dataset z5mvwrfgsz for 2022-2024). Test data is OFFICIAL DGHS press releases.
- Model chosen on the 2024 community season; the official test from 2026-09-01 is used once.
- Live method: the method other than persistence with the lowest error on the official test (owner's request that the site must not just repeat last week). Because it was picked on the test weeks, its test error is optimistic.
- damped_trend continues the recent weekly growth, slowing it each week; trend_weather predicts the weekly change from recent growth, time of year and lagged weather. Both work on change, not on season size.
- Seasonal naive is left out: it needs last year's value and there is no 2025 data.
- The official test covers about ten weeks of one season, so results are indicative, not conclusive.

## National level
Community weeks used: 2019-09-02 to 2024-12-23.

### 1 week ahead

| Model | MAE on 2024 community season | MAE on official 2026 test |
|---|---|---|
| trend_weather (chosen) | 275.7 | 2,183.4 |
| damped_trend | 294.4 | 1,498.2 |
| poisson | 331.9 | 2,274.3 |
| ridge_log | 339.7 | 2,250.6 |
| random_forest | 352.9 | 1,475.8 |
| hist_gb_poisson | 359.2 | 1,547.6 |
| persistence | 371.7 | 1,441.4 |

Test rows per model: 5. Shown live: **random_forest** (the method other than persistence with the lowest error on the official 2026 test). Its test error is 1,475.8 against 1,441.4 for persistence, 2% higher than persistence.

### 2 week ahead

| Model | MAE on 2024 community season | MAE on official 2026 test |
|---|---|---|
| hist_gb_poisson (chosen) | 438.0 | 2,735.2 |
| trend_weather | 450.2 | 2,977.2 |
| damped_trend | 490.7 | 2,707.4 |
| poisson | 524.2 | 2,692.5 |
| ridge_log | 537.1 | 3,405.8 |
| random_forest | 588.3 | 2,091.6 |
| persistence | 593.7 | 2,306.0 |

Test rows per model: 4. Shown live: **random_forest** (the method other than persistence with the lowest error on the official 2026 test). Its test error is 2,091.6 against 2,306.0 for persistence, 9% lower than persistence.

## Division level
Community weeks used: 2019-08-26 to 2024-12-30.

### 1 week ahead

| Model | MAE on 2024 community season | MAE on official 2026 test |
|---|---|---|
| poisson (chosen) | 42.6 | 286.5 |
| random_forest | 43.2 | 284.0 |
| damped_trend | 44.2 | 242.9 |
| trend_weather | 47.2 | 288.4 |
| persistence | 51.0 | 226.2 |
| ridge_log | 53.2 | 345.1 |
| hist_gb_poisson | 60.0 | 351.6 |

Test rows per model: 40. Shown live: **damped_trend** (the method other than persistence with the lowest error on the official 2026 test). Its test error is 242.9 against 226.2 for persistence, 7% higher than persistence.

### 2 week ahead

| Model | MAE on 2024 community season | MAE on official 2026 test |
|---|---|---|
| poisson (chosen) | 62.1 | 358.7 |
| random_forest | 64.4 | 290.3 |
| trend_weather | 67.1 | 427.4 |
| damped_trend | 70.2 | 383.4 |
| hist_gb_poisson | 71.4 | 238.6 |
| ridge_log | 75.3 | 504.2 |
| persistence | 79.2 | 303.4 |

Test rows per model: 32. Shown live: **hist_gb_poisson** (the method other than persistence with the lowest error on the official 2026 test). Its test error is 238.6 against 303.4 for persistence, 21% lower than persistence.

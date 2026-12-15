# Tourism Morocco Forecasting

Monthly forecasting of tourist arrivals in Morocco with SARIMA, and with SARIMAX using Google Trends search interest as an extra signal.

**Question:** does online search interest for Moroccan destinations help predict official monthly arrivals, compared with a seasonal model that only uses past arrivals?

## What the project does

1. Loads official monthly tourism statistics (Ministry of Tourism, MANAR) and Google Trends interest for a list of multilingual search terms (`config/google_trends_terms.yaml`).
2. Cleans and aligns both series on a monthly index.
3. Splits the data in time: the first 80% of months for training, the last 20% for testing.
4. Reduces the Google Trends terms to 3 components, with two methods compared:
   - **PCA** (unsupervised, keeps the directions of largest variance),
   - **PLS** (supervised, keeps the directions most related to arrivals).
   Both are fitted on the training period only, then applied to the test period.
5. Trains three models and compares them on the test period (RMSE, MAE, MAPE):
   - SARIMA(1,1,1)(1,1,1,12), baseline with past arrivals only,
   - SARIMAX + PCA components,
   - SARIMAX + PLS components.
6. Produces 1, 3, 6 and 12 month forecasts with confidence intervals, and a Streamlit dashboard.

## Evaluation choices

- **No look-ahead in the features.** The scaler, PCA and PLS are fitted after the train/test split, on training months only. An earlier version fitted them on the whole period (and PLS on the whole target series), which let test-period information shape the training features. This was corrected.
- **Nowcasting, not pure forecasting.** On the test period, SARIMAX receives the Google Trends values observed during those months. Google Trends is available almost in real time while official statistics come later, so this measures how well search data can *nowcast* the current month. For a true 12-month forecast, the Trends components themselves would need to be forecast.
- Test metrics are written to `outputs/model_selection_results.json`.

## Data

The data is **not included** in this repository.

- **MANAR files:** official monthly statistics from the Moroccan Ministry of Tourism. Put the Excel files in `data/manar/` with the file names listed in `src/data/loaders.py`.
- **Google Trends:** downloaded automatically with `pytrends` on the first run (geo `MA`, period set in `config/config.yaml`) and cached in `cache/google_trends.csv`. Google may rate-limit requests; the cache is used when the API is unavailable.

## Run

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

python -m scripts.train         # train and compare the 3 models
python -m scripts.evaluate      # same comparison, saved to outputs/
python -m scripts.forecast      # 1, 3, 6, 12 month forecasts
streamlit run app/dashboard.py  # dashboard
```

Run the scripts from the project root with `python -m`, so that the `src` package is found.

## Structure

```
config/           model settings and Google Trends terms
src/data/         loading, cleaning and validation
src/features/     Google Trends features, PCA and PLS
src/models/       SARIMA, SARIMAX and model selection
src/evaluation/   metrics and temporal validation
src/forecasting/  multi-horizon forecasts
scripts/          train, evaluate, forecast, report
app/              Streamlit dashboard (7 pages)
```

## Stack

Python, pandas, statsmodels (SARIMA/SARIMAX), scikit-learn (PCA, PLS), pytrends, Streamlit, Plotly.

## Context

Internship project (ESI and DEPF), by Brahim Mekkaoui, supervised by Rachida Khtira.

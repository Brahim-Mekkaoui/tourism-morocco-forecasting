"""
Data Loaders Module

Loads data from various sources:
- MANAR (Moroccan Ministry of Tourism) Excel files
- Google Trends API via pytrends

Author: MEKKAOUI Brahim
"""

import os
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from src.logger import get_logger
from src.config import get_config
from src.utils import ensure_directory, validate_dataframe

logger = get_logger(__name__)


class MANARDataLoader:
    """
    Loads tourism data from MANAR Excel files.

    The MANAR (Ministry of Tourism) provides 13 Excel files with:
    - Tourist arrivals (by country, category)
    - Tourism receipts
    - Hotel capacity
    - Nights spent

    Attributes:
        data_path (Path): Directory containing MANAR Excel files
        files_mapping (Dict): Maps data types to file names
    """

    # Mapping of data types to Excel file names
    FILES_MAPPING = {
        'arrivals_annual': 'Arrivées des touristes.xlsx',
        'arrivals_monthly_cumulative': 'Arrivées des touristes mensuel cumulé (en nombre).xlsx',
        'arrivals_by_country': 'Arrivées des touristes par pays.xlsx',
        'arrivals_foreign_stay': 'Arrivés de touristes étrangers de Séjour (TES).xlsx',
        'hotel_capacity': 'Capacité en lits des hôtels homologués.xlsx',
        'tourist_flow_by_country': 'Flux de touristes par pays.xlsx',
        'nights_monthly': 'Nuitées touristique.xlsx',
        'nights_annual': 'Nuitées touristiques (Annuel).xlsx',
        'nights_by_category': 'Nuitées touristiques par catégorie.xlsx',
        'nights_by_country': 'Nuitées touristiques par pays.xlsx',
        'receipts_total': 'Recettes touristiques.xlsx',
        'receipts_monthly_cumulative': 'Recettes touristiques (mensuel cumulé).xlsx',
        'receipts_by_country': 'Recettes touristiques par pays.xlsx',
    }

    # Monthly files published as year-to-date cumulative totals
    CUMULATIVE_TYPES = {
        'arrivals_monthly_cumulative',
        'arrivals_foreign_stay',
        'nights_monthly',
        'receipts_monthly_cumulative',
    }

    # Row of 'arrivals_monthly_cumulative' used as the forecasting target
    ARRIVALS_TOTAL_ROW = 'Total arrivées des touristes'

    def __init__(self, data_path: Optional[str] = None):
        """
        Initialize MANAR data loader.

        Args:
            data_path: Path to directory containing MANAR Excel files
                      If None, uses path from config
        """
        if data_path is None:
            config = get_config()
            data_path = config.get('data.manar_path', 'data/manar')

        self.data_path = Path(data_path)
        if not self.data_path.is_absolute():
            # Resolve relative to project root so it works from any working directory
            self.data_path = Path(__file__).resolve().parents[2] / self.data_path
        logger.info(f"Initialized MANARDataLoader with path: {self.data_path}")

    def load_arrivals(self) -> pd.Series:
        """
        Load monthly total tourist arrivals.

        MANAR publishes monthly arrivals as year-to-date cumulative totals;
        they are converted to monthly values.

        Returns:
            Monthly Series of total arrivals with a DatetimeIndex
        """
        monthly = self.decumulate(self._load_file('arrivals_monthly_cumulative'))
        arrivals = monthly[self.ARRIVALS_TOTAL_ROW].dropna().asfreq('MS')
        arrivals.name = 'arrivals'
        return arrivals

    def load_arrivals_by_country(self) -> pd.DataFrame:
        """Load arrivals broken down by country."""
        return self._load_file('arrivals_by_country')

    def load_arrivals_foreign_stay(self) -> pd.DataFrame:
        """Load foreign tourists staying in Morocco (TES)."""
        return self._load_file('arrivals_foreign_stay')

    def load_receipts(self) -> pd.DataFrame:
        """Load total tourism receipts."""
        return self._load_file('receipts_total')

    def load_receipts_by_country(self) -> pd.DataFrame:
        """Load receipts broken down by country."""
        return self._load_file('receipts_by_country')

    def load_nights(self) -> pd.DataFrame:
        """Load nights spent by tourists."""
        return self._load_file('nights_monthly')

    def load_nights_by_country(self) -> pd.DataFrame:
        """Load nights broken down by country."""
        return self._load_file('nights_by_country')

    def load_hotel_capacity(self) -> pd.DataFrame:
        """Load hotel bed capacity."""
        return self._load_file('hotel_capacity')

    def load_all(self) -> Dict[str, pd.DataFrame]:
        """
        Load all available MANAR data.

        Returns:
            Dictionary mapping data types to DataFrames
        """
        data = {}
        for data_type in self.FILES_MAPPING.keys():
            try:
                df = self._load_file(data_type)
                if data_type in self.CUMULATIVE_TYPES:
                    df = self.decumulate(df)
                    data_type = data_type.replace('_cumulative', '')
                data[data_type] = df
            except Exception as e:
                logger.warning(f"Failed to load {data_type}: {e}")

        # Forecasting target: monthly total arrivals
        if 'arrivals_monthly' in data:
            arrivals = data['arrivals_monthly'][self.ARRIVALS_TOTAL_ROW].dropna().asfreq('MS')
            arrivals.name = 'arrivals'
            data['arrivals_total'] = arrivals

        logger.info(f"Loaded {len(data)} datasets from MANAR")
        return data

    @staticmethod
    def decumulate(df: pd.DataFrame) -> pd.DataFrame:
        """
        Convert year-to-date cumulative monthly values to monthly values.

        Missing months inside a year are linearly interpolated on the
        cumulative series before differencing.

        Args:
            df: Monthly DataFrame of year-to-date cumulative values

        Returns:
            DataFrame of monthly values
        """
        # Restore months missing from the file so they get interpolated
        df = df.asfreq('MS')

        parts = []
        for _, year_df in df.groupby(df.index.year):
            cumulative = year_df.interpolate(method='linear', limit_area='inside')
            monthly = cumulative.diff()
            if year_df.index[0].month == 1:
                monthly.iloc[0] = cumulative.iloc[0]
            parts.append(monthly)
        return pd.concat(parts).dropna(how='all')

    @staticmethod
    def _parse_period(label) -> pd.Timestamp:
        """Parse a MANAR period header ('2020M01' or 2020.0) to a timestamp."""
        text = str(label).strip()
        if 'M' in text:
            year, month = text.split('M')
            return pd.Timestamp(year=int(year), month=int(month), day=1)
        return pd.Timestamp(year=int(float(text)), month=1, day=1)

    def _load_file(self, data_type: str) -> pd.DataFrame:
        """
        Load a specific Excel file.

        MANAR files are laid out wide: one row per series and one column
        per period, with the period header on the first non-empty row.
        They are reshaped to one row per period.

        Args:
            data_type: Type of data to load (key in FILES_MAPPING)

        Returns:
            DataFrame with a DatetimeIndex ('date') and one column per series

        Raises:
            ValueError: If data_type not recognized
            FileNotFoundError: If file not found
        """
        if data_type not in self.FILES_MAPPING:
            raise ValueError(f"Unknown data type: {data_type}")

        filename = self.FILES_MAPPING[data_type]
        filepath = self.data_path / filename

        if not filepath.exists():
            raise FileNotFoundError(f"Data file not found: {filepath}")

        logger.info(f"Loading {data_type} from {filename}")

        try:
            raw = pd.read_excel(filepath, header=None)

            # Header row: first row with period labels
            header_idx = raw.iloc[:, 1:].notna().any(axis=1).idxmax()
            periods = [self._parse_period(p) for p in raw.iloc[header_idx, 1:]]

            body = raw.iloc[header_idx + 1:]
            labels = body.iloc[:, 0].astype(str).str.strip()
            values = body.iloc[:, 1:].apply(pd.to_numeric, errors='coerce')
            values.index = labels
            values.columns = pd.DatetimeIndex(periods, name='date')

            df = values.T.dropna(how='all', axis=0).dropna(how='all', axis=1)
            df = df.loc[:, ~df.columns.duplicated()]
            df.columns.name = None
            df = df.sort_index()

            logger.info(f"Successfully loaded {data_type}: {df.shape}")
            return df
        except Exception as e:
            logger.error(f"Error loading {data_type}: {e}")
            raise

    def get_available_files(self) -> List[str]:
        """
        Get list of available data files in the MANAR directory.

        Returns:
            List of available Excel filenames
        """
        if not self.data_path.exists():
            logger.warning(f"Data path does not exist: {self.data_path}")
            return []

        excel_files = list(self.data_path.glob('*.xlsx'))
        available = [f.name for f in excel_files]
        logger.info(f"Found {len(available)} Excel files in {self.data_path}")
        return available


class GoogleTrendsLoader:
    """
    Loads data from Google Trends API using pytrends library.

    Fetches search interest data for tourism-related terms in multiple languages.
    Implements retry logic and rate limiting.
    """

    # Google Trends accepts at most 5 keywords per request
    BATCH_SIZE = 5

    def __init__(self):
        """Initialize Google Trends loader."""
        config = get_config()
        self.config = config
        # Created on first API call: TrendReq() contacts Google on creation,
        # which must not break loading when the cache is used or Google is
        # unreachable (e.g. rate-limited on Streamlit Community Cloud)
        self._pytrends = None

        cache_dir = Path(config.get('data.cache_path', 'cache'))
        if not cache_dir.is_absolute():
            cache_dir = Path(__file__).resolve().parents[2] / cache_dir
        self.cache_file = cache_dir / 'google_trends.csv'
        self.logger = logger

    @property
    def pytrends(self):
        """pytrends client, created lazily."""
        if self._pytrends is None:
            from pytrends.request import TrendReq

            # pytrends' built-in retries use an argument removed in urllib3 2,
            # so retries are handled in load_term_data instead
            self._pytrends = TrendReq(
                hl=self.config.get('google_trends.api.language', 'all'),
                tz=0,  # UTC
                timeout=(self._get_timeout(), self._get_timeout()),
            )
        return self._pytrends

    def _get_timeout(self) -> int:
        """Get timeout from config."""
        return self.config.get('google_trends.api.timeout', 30)

    def load_term_data(
        self,
        keywords: List[str],
        timeframe: str = '',
        geo: str = 'MA',
        cat: int = 0,
        gprop: str = ''
    ) -> pd.DataFrame:
        """
        Fetch Google Trends data for up to 5 keywords.

        Args:
            keywords: List of search terms (at most 5)
            timeframe: Timeframe string (e.g., '2020-01-01 2026-07-31')
            geo: Geographic region code
            cat: Category code
            gprop: Google property (web, images, news, youtube)

        Returns:
            DataFrame with interest over time
        """
        import time

        if not timeframe:
            timeframe = self.config.get('google_trends.api.timeframe')

        attempts = self.config.get('google_trends.api.retry_attempts', 3)
        delay = self.config.get('google_trends.api.retry_delay', 2)

        for attempt in range(1, attempts + 1):
            try:
                self.pytrends.build_payload(
                    kw_list=keywords,
                    timeframe=timeframe,
                    geo=geo,
                    cat=cat,
                    gprop=gprop
                )
                df = self.pytrends.interest_over_time()

                # Remove 'isPartial' column if present
                if 'isPartial' in df.columns:
                    df = df.drop('isPartial', axis=1)
                return df

            except Exception as e:
                self.logger.warning(
                    f"Google Trends request failed ({attempt}/{attempts}) for {keywords}: {e}"
                )
                if attempt == attempts:
                    raise
                time.sleep(delay * 2 ** attempt)

    def load_all_terms(self) -> pd.DataFrame:
        """
        Load Google Trends data for all configured search terms.

        Terms are fetched in batches of 5; each batch is scaled 0-100
        independently by Google. Results are cached to disk and the cache
        is used when the API is unavailable.

        Returns:
            Combined DataFrame with all terms data
        """
        import time

        config = get_config()
        terms = list(dict.fromkeys(config.get_terms_flat_list()))
        geo = config.get('google_trends.api.geo', 'MA')
        timeframe = config.get('google_trends.api.timeframe')

        self.logger.info(f"Loading Google Trends data for {len(terms)} multilingual terms")

        # On hosted deployments (e.g. Streamlit Community Cloud) Google Trends
        # often rate-limits shared IPs, so a committed cache is used first.
        if self.config.get('google_trends.prefer_cache', False) and self.cache_file.exists():
            self.logger.info(f"Using cached Google Trends data from {self.cache_file}")
            return pd.read_csv(self.cache_file, index_col='date', parse_dates=True)

        try:
            batches = []
            for i in range(0, len(terms), self.BATCH_SIZE):
                batch = terms[i:i + self.BATCH_SIZE]
                self.logger.info(f"Fetching Google Trends batch {i // self.BATCH_SIZE + 1}: {batch}")
                batches.append(self.load_term_data(batch, timeframe=timeframe, geo=geo))
                time.sleep(1)

            df = pd.concat(batches, axis=1)
            df.index.name = 'date'
            ensure_directory(str(self.cache_file.parent))
            df.to_csv(self.cache_file)
            self.logger.info(f"Retrieved {df.shape[1]} terms over {len(df)} periods (cached)")
            return df

        except Exception as e:
            if self.cache_file.exists():
                self.logger.warning(f"Google Trends API unavailable ({e}); using cache {self.cache_file}")
                return pd.read_csv(self.cache_file, index_col='date', parse_dates=True)
            raise


class DataLoader:
    """
    Main data loader orchestrating loading from all sources.

    Combines MANAR and Google Trends data into unified dataset.
    """

    def __init__(self):
        """Initialize main data loader."""
        self.manar_loader = MANARDataLoader()
        self.google_trends_loader = GoogleTrendsLoader()
        self.logger = logger

    def load_all_data(self) -> Tuple[Dict[str, pd.DataFrame], pd.DataFrame]:
        """
        Load all available data.

        Returns:
            Tuple of (MANAR data dict, Google Trends DataFrame)
        """
        self.logger.info("Loading complete dataset")

        # Load MANAR data
        manar_data = self.manar_loader.load_all()

        # Load Google Trends data
        try:
            google_trends = self.google_trends_loader.load_all_terms()
        except Exception as e:
            self.logger.warning(f"Failed to load Google Trends: {e}")
            google_trends = pd.DataFrame()

        return manar_data, google_trends

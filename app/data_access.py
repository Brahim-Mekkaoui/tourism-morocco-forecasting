"""
Shared data access for the dashboard pages.

Every page calls ``ensure_data_loaded()`` so it works even when a visitor
opens it directly (e.g. a shared link on Streamlit Community Cloud) without
going through the main dashboard first.

Author: MEKKAOUI Brahim
"""

from pathlib import Path
import sys

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data.loaders import DataLoader  # noqa: E402


@st.cache_data(ttl=3600, show_spinner=False)
def load_data():
    """Load MANAR and Google Trends data (cached for an hour)."""
    data_loader = DataLoader()
    return data_loader.load_all_data()


def ensure_data_loaded() -> bool:
    """
    Make sure ``manar_data`` and ``google_trends`` are in the session state.

    Returns:
        True if the data is available, False otherwise (an error is shown).
    """
    if 'manar_data' in st.session_state and 'google_trends' in st.session_state:
        return True

    try:
        with st.spinner("Loading data..."):
            manar_data, google_trends = load_data()
    except Exception as e:
        st.error(f"Error loading data: {e}")
        return False

    st.session_state.manar_data = manar_data
    st.session_state.google_trends = google_trends
    return True

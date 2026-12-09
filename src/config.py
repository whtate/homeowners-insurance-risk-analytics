"""Central configuration: paths, reporting window, and synthetic-data ASSUMPTIONS.

Everything in this module is an *input assumption* used to generate synthetic data.
None of it is an analytical finding. Findings are computed from the generated data
by `src.calculate_metrics` and documented in `reports/`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
SAMPLE_DIR = DATA_DIR / "sample"
DUCKDB_PATH = DATA_DIR / "insurance.duckdb"
SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"
RESULTS_DIR = REPORTS_DIR / "analytical_results"

RANDOM_SEED = 20240101

# Reporting window: 24 calendar months. Evaluation (valuation) date = last day of window.
WINDOW_START = date(2024, 1, 1)
WINDOW_END = date(2025, 12, 31)
EVALUATION_DATE = WINDOW_END

# Volume targets (approximate; realized counts are driven by simulated behavior)
TARGET_QUOTES = 100_000
INITIAL_BOOK_POLICIES = 6_200  # policies in force on 2024-01-01
TARGET_CLAIMS = 5_000


@dataclass(frozen=True)
class StateAssumption:
    """Generator assumptions for one state. Values are illustrative, not market data."""

    code: str
    name: str
    volume_share: float          # share of quote volume / initial book
    median_home_value: int       # median property value (USD)
    hurricane_exposure: float    # 0..1 relative named-storm exposure
    hail_exposure: float         # 0..1 relative severe convective storm exposure
    freeze_exposure: float       # 0..1 relative winter freeze exposure
    pricing_adequacy: float      # true expected loss / priced expected loss (>1 = rates lag risk)
    annual_rate_change: float    # average filed rate change applied at renewal / to new business
    retention_effect: float      # logit shift for renewal propensity (market competitiveness)


STATES: tuple[StateAssumption, ...] = (
    StateAssumption("FL", "Florida", 0.17, 390_000, 1.00, 0.20, 0.00, 1.00, 0.070, -0.10),
    StateAssumption("LA", "Louisiana", 0.08, 260_000, 0.85, 0.30, 0.20, 1.08, 0.090, -0.20),
    StateAssumption("TX", "Texas", 0.18, 320_000, 0.40, 1.00, 0.45, 1.05, 0.050, 0.00),
    StateAssumption("SC", "South Carolina", 0.08, 310_000, 0.55, 0.35, 0.10, 0.92, 0.030, 0.15),
    StateAssumption("GA", "Georgia", 0.10, 300_000, 0.20, 0.45, 0.20, 0.95, 0.040, 0.10),
    StateAssumption("NC", "North Carolina", 0.10, 320_000, 0.40, 0.35, 0.20, 0.93, 0.030, 0.15),
    StateAssumption("AL", "Alabama", 0.07, 240_000, 0.45, 0.55, 0.25, 1.02, 0.060, 0.00),
    StateAssumption("MS", "Mississippi", 0.05, 210_000, 0.45, 0.50, 0.30, 1.06, 0.040, -0.05),
    StateAssumption("AZ", "Arizona", 0.08, 400_000, 0.00, 0.30, 0.00, 0.90, 0.020, 0.20),
    StateAssumption("TN", "Tennessee", 0.09, 300_000, 0.00, 0.65, 0.35, 1.04, 0.050, 0.05),
)
STATE_CODES = tuple(s.code for s in STATES)
STATE_BY_CODE = {s.code: s for s in STATES}

CONSTRUCTION_TYPES = ("Frame", "Masonry", "Masonry Veneer", "Superior")
DEDUCTIBLES = (500, 1000, 2500, 5000)
RISK_SEGMENTS = ("Preferred", "Standard", "Elevated", "High Risk")
CLAIM_TYPES = (
    "Wind/Hail", "Hurricane", "Water Damage", "Fire/Lightning",
    "Theft/Vandalism", "Liability", "Freeze", "Other",
)

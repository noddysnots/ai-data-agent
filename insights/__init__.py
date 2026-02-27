"""
Automated insight engine: statistics, correlation, outliers, clustering, reports.
"""

from .engine import InsightEngine
from .report import generate_summary_report

__all__ = ["InsightEngine", "generate_summary_report"]

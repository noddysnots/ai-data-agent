"""
Automated insight engine: descriptive stats, correlation, outliers, k-means.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from database.duckdb_manager import DuckDBManager
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


class InsightEngine:
    """
    Generate automated insights from DuckDB tables:
    descriptive statistics, correlations, outlier detection, k-means clustering.
    """

    def __init__(
        self,
        db_path: Optional[Union[str, Path]] = None,
        z_threshold: float = 3.0,
        kmeans_n: int = 5,
    ):
        self.db_path = str(db_path or settings.db_file)
        self.z_threshold = z_threshold
        self.kmeans_n = kmeans_n
        self._db: Optional[DuckDBManager] = None

    def _get_db(self) -> DuckDBManager:
        if self._db is None:
            self._db = DuckDBManager(self.db_path)
        return self._db

    def close(self) -> None:
        if self._db:
            self._db.close()
            self._db = None

    def descriptive_statistics(
        self,
        table_name: str = "main",
        columns: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Compute count, mean, std, min, max, quartiles for numeric columns."""
        db = self._get_db()
        sample = db.query(f'SELECT * FROM "{table_name}" LIMIT 1')
        numeric_cols = [
            c for c in sample.columns
            if sample[c].dtype.kind in "fc" or str(sample[c].dtype).startswith("Int")
        ]
        if columns:
            numeric_cols = [c for c in columns if c in numeric_cols]
        if not numeric_cols:
            return {"message": "No numeric columns found", "stats": {}}
        cols_sql = ", ".join(f'"{c}"' for c in numeric_cols)
        df = db.query(f'SELECT {cols_sql} FROM "{table_name}"')
        stats = {}
        idx = 1
        for c in numeric_cols:
            q = df[c].quantile([0.25, 0.5, 0.75])
            stats[c] = {
                "count": int(df[c].count()),
                "mean": float(df[c].mean()) if pd.notna(df[c].mean()) else None,
                "std": float(df[c].std()) if pd.notna(df[c].std()) else None,
                "min": float(df[c].min()) if pd.notna(df[c].min()) else None,
                "max": float(df[c].max()) if pd.notna(df[c].max()) else None,
                "q25": float(q[0.25]) if len(q) else None,
                "q50": float(q[0.5]) if len(q) else None,
                "q75": float(q[0.75]) if len(q) else None,
            }
        return {"row_count": len(df), "stats": stats}

    def correlation_analysis(
        self,
        table_name: str = "main",
        columns: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Compute correlation matrix for numeric columns."""
        db = self._get_db()
        sample = db.query(f'SELECT * FROM "{table_name}" LIMIT 1')
        numeric_cols = [
            c for c in sample.columns
            if sample[c].dtype.kind in "fc" or str(sample[c].dtype).startswith("Int")
        ]
        if columns:
            numeric_cols = [c for c in columns if c in numeric_cols]
        if len(numeric_cols) < 2:
            return {"message": "Need at least 2 numeric columns", "correlation_matrix": {}}
        cols_sql = ", ".join(f'"{c}"' for c in numeric_cols)
        df = db.query(f'SELECT {cols_sql} FROM "{table_name}"')
        corr = df.corr()
        return {
            "correlation_matrix": corr.round(4).to_dict(),
            "strong_pairs": _strong_correlation_pairs(corr, threshold=0.5),
        }

    def outlier_detection(
        self,
        table_name: str = "main",
        column: Optional[str] = None,
        columns: Optional[List[str]] = None,
        method: str = "zscore",
    ) -> Dict[str, Any]:
        """
        Detect outliers using Z-score or IQR.
        method: 'zscore' or 'iqr'
        """
        db = self._get_db()
        sample = db.query(f'SELECT * FROM "{table_name}" LIMIT 1')
        all_numeric = [
            c for c in sample.columns
            if sample[c].dtype.kind in "fc" or str(sample[c].dtype).startswith("Int")
        ]
        if column:
            numeric_cols = [column] if column in all_numeric else []
        elif columns:
            numeric_cols = [c for c in columns if c in all_numeric]
        else:
            numeric_cols = all_numeric
        if not numeric_cols:
            return {"message": "No numeric column specified or found", "outliers": {}}
        cols_sql = ", ".join(f'"{c}"' for c in numeric_cols)
        df = db.query(f'SELECT {cols_sql} FROM "{table_name}"')
        results = {}
        for col in numeric_cols:
            s = df[col].dropna()
            if method == "zscore":
                z = np.abs((s - s.mean()) / (s.std() or 1e-10))
                mask = z > self.z_threshold
            else:
                q1, q3 = s.quantile(0.25), s.quantile(0.75)
                iqr = q3 - q1
                low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                mask = (s < low) | (s > high)
            count = int(mask.sum())
            results[col] = {
                "outlier_count": count,
                "outlier_pct": round(100 * count / len(s), 2) if len(s) else 0,
                "method": method,
            }
        return {"outliers": results}

    def clustering(
        self,
        table_name: str = "main",
        columns: Optional[List[str]] = None,
        n_clusters: int = 5,
        sample_size: Optional[int] = 100_000,
    ) -> Dict[str, Any]:
        """
        Run k-means on numeric columns. Optionally sample for large tables.
        """
        db = self._get_db()
        sample = db.query(f'SELECT * FROM "{table_name}" LIMIT 1')
        numeric_cols = [
            c for c in sample.columns
            if sample[c].dtype.kind in "fc" or str(sample[c].dtype).startswith("Int")
        ]
        if columns:
            numeric_cols = [c for c in columns if c in numeric_cols]
        if len(numeric_cols) < 2:
            return {"message": "Need at least 2 numeric columns for clustering", "clusters": None}
        cols_sql = ", ".join(f'"{c}"' for c in numeric_cols)
        if sample_size:
            df = db.query(
                f'SELECT {cols_sql} FROM "{table_name}" LIMIT {min(sample_size, 500000)}'
            )
        else:
            df = db.query(f'SELECT {cols_sql} FROM "{table_name}"')
        df = df.dropna()
        if len(df) < n_clusters:
            return {"message": "Not enough rows for clustering", "clusters": None}
        X = df[numeric_cols].values
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)
        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        labels = kmeans.fit_predict(X_scaled)
        df = df.copy()
        df["_cluster"] = labels
        cluster_summary = (
            df.groupby("_cluster")[numeric_cols].agg(["mean", "count"]).round(4).to_dict()
        )
        return {
            "n_clusters": n_clusters,
            "cluster_sizes": pd.Series(labels).value_counts().to_dict(),
            "cluster_summary": cluster_summary,
        }

    def run_all(
        self,
        table_name: str = "main",
        numeric_columns: Optional[List[str]] = None,
        n_clusters: int = 5,
    ) -> Dict[str, Any]:
        """Run descriptive stats, correlation, outliers, and clustering."""
        return {
            "descriptive": self.descriptive_statistics(table_name, numeric_columns),
            "correlation": self.correlation_analysis(table_name, numeric_columns),
            "outliers": self.outlier_detection(table_name, columns=numeric_columns),
            "clustering": self.clustering(table_name, columns=numeric_columns, n_clusters=n_clusters),
        }


def _strong_correlation_pairs(corr: pd.DataFrame, threshold: float = 0.5) -> List[Dict[str, Any]]:
    pairs = []
    for i in range(len(corr.columns)):
        for j in range(i + 1, len(corr.columns)):
            v = corr.iloc[i, j]
            if pd.notna(v) and abs(v) >= threshold:
                pairs.append(
                    {"col1": corr.columns[i], "col2": corr.columns[j], "correlation": round(v, 4)}
                )
    return pairs

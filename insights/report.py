"""
Generate human-readable summary reports from insight engine results.
"""

from typing import Any, Dict


def generate_summary_report(insights: Dict[str, Any], table_name: str = "main") -> str:
    """
    Turn insight engine output into a markdown/text report with
    key findings and actionable recommendations.
    """
    lines = [
        f"# Data Insight Report — Table: {table_name}",
        "",
        "## 1. Descriptive Statistics",
        "",
    ]
    desc = insights.get("descriptive", {})
    if "stats" in desc and desc["stats"]:
        lines.append(f"Row count: {desc.get('row_count', 'N/A')}")
        for col, s in list(desc["stats"].items())[:15]:
            lines.append(f"- **{col}**: mean={s.get('mean')}, std={s.get('std')}, min={s.get('min')}, max={s.get('max')}")
        if len(desc["stats"]) > 15:
            lines.append(f"- ... and {len(desc['stats']) - 15} more columns")
    else:
        lines.append(desc.get("message", "No stats available"))
    lines.extend(["", "## 2. Correlation Analysis", ""])
    corr = insights.get("correlation", {})
    strong = corr.get("strong_pairs", [])
    if strong:
        for p in strong[:10]:
            lines.append(f"- {p['col1']} ↔ {p['col2']}: correlation = {p['correlation']}")
        if len(strong) > 10:
            lines.append(f"- ... and {len(strong) - 10} more pairs")
    else:
        lines.append(corr.get("message", "No strong correlations or insufficient numeric columns"))
    lines.extend(["", "## 3. Outlier Detection", ""])
    out = insights.get("outliers", {}).get("outliers", {})
    if out:
        for col, o in out.items():
            lines.append(f"- **{col}**: {o['outlier_count']} outliers ({o['outlier_pct']}%) — method: {o['method']}")
    else:
        lines.append(insights.get("outliers", {}).get("message", "No outlier analysis"))
    lines.extend(["", "## 4. Clustering (K-Means)", ""])
    clust = insights.get("clustering", {})
    if clust.get("cluster_sizes"):
        lines.append(f"Number of clusters: {clust['n_clusters']}")
        lines.append("Cluster sizes: " + str(clust["cluster_sizes"]))
    else:
        lines.append(clust.get("message", "Clustering not run or failed"))
    lines.extend([
        "",
        "## 5. Recommendations",
        "",
        "- Review outlier columns for data quality or business rules.",
        "- Use strong correlations to guide feature selection or further analysis.",
        "- Cluster summaries can inform segmentation and targeting.",
        "- Re-run the pipeline after cleaning if needed.",
        "",
    ])
    return "\n".join(lines)

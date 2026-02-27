"""
Streamlit UI: chat + visual insights dashboard with charts + data ingestion.
Run: streamlit run app.py (from the data_agent directory)
"""

import io
import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import streamlit as st

from database.duckdb_manager import DuckDBManager
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

st.set_page_config(page_title="Data Agent", page_icon="📊", layout="wide")

db_path = settings.db_file
db_exists = db_path.exists()


# ─── Helpers ───────────────────────────────────────────────────────────────────

def get_db() -> DuckDBManager:
    return DuckDBManager(str(db_path))


@st.cache_data(show_spinner=False, ttl=600)
def _cached_agent_query(question: str) -> str:
    """Run agent query with caching so reruns don't re-execute."""
    from agent.sql_agent import run_query
    answer = run_query(question, db_path=db_path, verbose=False)
    logger.info("Agent returned type=%s len=%d", type(answer).__name__, len(answer) if answer else 0)
    return answer


def run_agent_query(question: str) -> str:
    return _cached_agent_query(question)


def run_sql(sql: str) -> pd.DataFrame:
    db = get_db()
    try:
        return db.query(sql)
    finally:
        db.close()


def get_numeric_columns(table: str = "main") -> list:
    sample = run_sql(f'SELECT * FROM "{table}" LIMIT 5')
    return [c for c in sample.columns if sample[c].dtype.kind in "iufc"]


def get_categorical_columns(table: str = "main") -> list:
    sample = run_sql(f'SELECT * FROM "{table}" LIMIT 5')
    return [c for c in sample.columns if sample[c].dtype.kind in "OSU"]


def get_date_columns(table: str = "main") -> list:
    sample = run_sql(f'SELECT * FROM "{table}" LIMIT 5')
    return [c for c in sample.columns if "date" in c.lower() or sample[c].dtype.kind == "M"]


def _render_chat_message(content) -> None:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
            else:
                parts.append(str(item))
        content = "\n".join(parts)
    if content is None:
        content = "(No response)"
    if not isinstance(content, str):
        content = str(content)
    if not content.strip():
        st.info("The agent returned an empty response. Please try again.")
        return
    table_match = re.search(r"(\|[^\n]+\|\n\|[-:\s|]+\|\n(?:\|[^\n]+\|\n?)+)", content)
    if table_match:
        try:
            table_str = table_match.group(1)
            df = pd.read_csv(io.StringIO(table_str), sep="|").dropna(axis=1, how="all")
            df.columns = df.columns.str.strip()
            st.dataframe(df, use_container_width=True, hide_index=True)
            rest = content.replace(table_str, "").strip()
            if rest:
                st.markdown(rest)
            return
        except Exception:
            pass
    st.markdown(content)


# ─── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    st.header("📊 Data Agent")
    if db_exists:
        db = get_db()
        tables = db.table_names()
        db.close()
        st.success(f"Database loaded: {len(tables)} table(s)")
        selected_table = st.selectbox("Active table", tables, index=0)
        row_count = run_sql(f'SELECT count(*) as n FROM "{selected_table}"')["n"][0]
        st.metric("Rows", f"{row_count:,}")
        num_cols = get_numeric_columns(selected_table)
        cat_cols = get_categorical_columns(selected_table)
        date_cols = get_date_columns(selected_table)
        st.caption(f"{len(num_cols)} numeric · {len(cat_cols)} categorical · {len(date_cols)} date columns")
    else:
        st.warning("No data loaded yet. Go to the **📂 Ingest Data** tab to upload a file.")
        selected_table = "main"
        num_cols, cat_cols, date_cols = [], [], []

    st.divider()
    st.caption("Sample queries to try in chat:")
    st.code("How many rows are there?", language=None)
    st.code("What are the top 10 brands by count?", language=None)
    st.code("Average price by category", language=None)
    st.code("Show monthly sales trend", language=None)


# ─── Tabs ──────────────────────────────────────────────────────────────────────

tab_chat, tab_ingest, tab_dashboard, tab_insights, tab_schema = st.tabs(
    ["💬 Chat", "📂 Ingest Data", "📈 Dashboard", "🔍 Insights Report", "🗄️ Schema"]
)


# ─── Tab 1: Chat ──────────────────────────────────────────────────────────────

with tab_chat:
    st.subheader("Ask anything about your data")

    if not db_exists:
        st.warning("No database found. Go to the **📂 Ingest Data** tab to load a file.")
    else:
        if "messages" not in st.session_state:
            st.session_state.messages = []
        if "pending_query" not in st.session_state:
            st.session_state.pending_query = None

        col1, _ = st.columns([1, 5])
        with col1:
            if st.button("🗑️ Clear chat", use_container_width=True):
                st.session_state.messages = []
                st.session_state.pending_query = None
                _cached_agent_query.clear()
                st.rerun()

        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                if msg["role"] == "assistant":
                    _render_chat_message(msg["content"])
                else:
                    st.markdown(msg["content"])

        # Handle pending query (survives reruns)
        if st.session_state.pending_query:
            pending = st.session_state.pending_query
            with st.chat_message("assistant"):
                with st.status("Querying AI agent... (do NOT click anywhere until done)", expanded=True) as status:
                    try:
                        st.write("Sending query to Gemini API... please wait.")
                        answer = run_agent_query(pending)
                        if not answer or not answer.strip():
                            answer = "The agent returned an empty response. Please try rephrasing your question."
                        status.update(label="Done!", state="complete", expanded=False)
                    except Exception as e:
                        err_msg = str(e) or "Unknown error"
                        logger.error("Chat query failed: %s\n%s", err_msg, traceback.format_exc())
                        if "quota" in err_msg.lower() or "exhausted" in err_msg.lower():
                            answer = (
                                "All Gemini models have hit their free-tier quota limit. "
                                "Please wait 1-2 minutes and try again, or visit "
                                "https://aistudio.google.com/apikey to check your usage."
                            )
                        else:
                            answer = f"Error: {err_msg}"
                        status.update(label="API quota exhausted" if "quota" in err_msg.lower() else "Error",
                                      state="error", expanded=False)
                st.session_state.pending_query = None
                st.session_state.messages.append({"role": "assistant", "content": answer})
                st.rerun()

        if prompt := st.chat_input("e.g. What are the top 5 categories by revenue?"):
            st.session_state.messages.append({"role": "user", "content": prompt})
            st.session_state.pending_query = prompt
            st.rerun()


# ─── Tab 2: Data Ingestion ────────────────────────────────────────────────────

with tab_ingest:
    st.subheader("Load data into the agent")

    ingest_method = st.radio(
        "Choose how to load your data:",
        ["Upload a file (drag & drop)", "Enter file path on this machine"],
        horizontal=True,
        key="ingest_method",
    )

    col_tbl, col_mode = st.columns(2)
    with col_tbl:
        table_name_input = st.text_input("Table name", value="main", key="ingest_table_name",
                                         help="Name of the table in the database. Use 'main' for the primary table.")
    with col_mode:
        use_fast = st.checkbox("Fast ingestion (recommended)", value=True, key="ingest_fast",
                               help="Uses DuckDB native reader. Much faster for CSV/Parquet. "
                                    "Uncheck only if you need the Dask cleaning pipeline.")

    st.divider()

    # --- Method 1: File Upload ---
    if ingest_method == "Upload a file (drag & drop)":
        uploaded_file = st.file_uploader(
            "Drop your CSV, Parquet, or Excel file here",
            type=["csv", "parquet", "xlsx", "xls"],
            key="ingest_upload",
        )
        if uploaded_file is not None:
            file_size_mb = uploaded_file.size / (1024 * 1024)
            st.info(f"**{uploaded_file.name}** ({file_size_mb:.1f} MB)")

            if file_size_mb > 500:
                st.warning(
                    "Large file detected. For files over 500 MB, use the **file path** method "
                    "instead -- it's faster and avoids browser memory limits."
                )

            if st.button("Start ingestion", key="btn_ingest_upload", type="primary"):
                suffix = Path(uploaded_file.name).suffix.lower()
                raw_dir = settings.project_root / "data" / "raw"
                raw_dir.mkdir(parents=True, exist_ok=True)
                save_path = raw_dir / uploaded_file.name

                with st.status("Ingesting data...", expanded=True) as status:
                    st.write(f"Saving uploaded file to `{save_path.name}`...")
                    with open(save_path, "wb") as f:
                        f.write(uploaded_file.getbuffer())
                    st.write(f"File saved ({file_size_mb:.1f} MB). Starting ingestion...")

                    try:
                        from pipeline.processor import PipelineProcessor
                        processor = PipelineProcessor()
                        start_time = time.time()
                        processor.run(
                            input_path=save_path,
                            table_name=table_name_input,
                            fast=use_fast and suffix in (".csv", ".parquet"),
                        )
                        elapsed = time.time() - start_time

                        db = get_db()
                        row_count = db.query(f'SELECT count(*) as n FROM "{table_name_input}"')["n"][0]
                        db.close()

                        st.write(f"**{row_count:,} rows** ingested in **{elapsed:.1f} seconds**.")
                        status.update(label=f"Done! {row_count:,} rows loaded.", state="complete")

                        st.balloons()
                        st.success(
                            f"Data loaded into table `{table_name_input}`. "
                            "Switch to the **Chat** or **Dashboard** tab to explore your data."
                        )
                    except Exception as e:
                        logger.error("Ingestion failed: %s\n%s", e, traceback.format_exc())
                        status.update(label="Ingestion failed", state="error")
                        st.error(f"Ingestion failed: {e}")

    # --- Method 2: Local File Path ---
    else:
        st.caption(
            "Enter the full path to a CSV, Parquet, or Excel file on this machine. "
            "Best for large files (1GB+) since it avoids uploading through the browser."
        )
        file_path_input = st.text_input(
            "File path",
            placeholder=r"C:\Users\you\Downloads\data.csv",
            key="ingest_file_path",
        )

        if file_path_input:
            fp = Path(file_path_input)
            if not fp.exists():
                st.error(f"File not found: `{file_path_input}`")
            elif fp.suffix.lower() not in (".csv", ".parquet", ".xlsx", ".xls"):
                st.error("Unsupported file type. Use CSV, Parquet, or Excel.")
            else:
                file_size_mb = fp.stat().st_size / (1024 * 1024)
                st.info(f"**{fp.name}** ({file_size_mb:.1f} MB)")

                if st.button("Start ingestion", key="btn_ingest_path", type="primary"):
                    with st.status("Ingesting data...", expanded=True) as status:
                        st.write(f"Reading `{fp.name}` ({file_size_mb:.1f} MB)...")
                        try:
                            from pipeline.processor import PipelineProcessor
                            processor = PipelineProcessor()
                            start_time = time.time()
                            processor.run(
                                input_path=fp,
                                table_name=table_name_input,
                                fast=use_fast and fp.suffix.lower() in (".csv", ".parquet"),
                            )
                            elapsed = time.time() - start_time

                            db = get_db()
                            row_count = db.query(f'SELECT count(*) as n FROM "{table_name_input}"')["n"][0]
                            db.close()

                            st.write(f"**{row_count:,} rows** ingested in **{elapsed:.1f} seconds**.")
                            status.update(label=f"Done! {row_count:,} rows loaded.", state="complete")

                            st.balloons()
                            st.success(
                                f"Data loaded into table `{table_name_input}`. "
                                "Switch to the **Chat** or **Dashboard** tab to explore your data."
                            )
                        except Exception as e:
                            logger.error("Ingestion failed: %s\n%s", e, traceback.format_exc())
                            status.update(label="Ingestion failed", state="error")
                            st.error(f"Ingestion failed: {e}")

    # --- Current database info ---
    st.divider()
    st.markdown("### Current database")
    if db_path.exists():
        db = get_db()
        tables = db.table_names()
        db_size_mb = db_path.stat().st_size / (1024 * 1024)
        st.success(f"Database: `{db_path.name}` ({db_size_mb:.1f} MB)")
        for t in tables:
            rc = db.query(f'SELECT count(*) as n FROM "{t}"')["n"][0]
            st.caption(f"Table **{t}**: {rc:,} rows")
        db.close()

        if st.button("Delete database and start fresh", key="btn_delete_db", type="secondary"):
            try:
                os.remove(db_path)
                st.success("Database deleted. Refresh the page to start fresh.")
                st.rerun()
            except Exception as e:
                st.error(f"Could not delete: {e}")
    else:
        st.info("No database yet. Upload or point to a file above to get started.")


# ─── Tab 3: Visual Dashboard ──────────────────────────────────────────────────

with tab_dashboard:
    st.subheader("Visual Dashboard")

    if not db_exists:
        st.warning("No database found.")
    elif not num_cols:
        st.info("No numeric columns found for charting.")
    else:
        # Row 1: Distribution histogram
        st.markdown("### Distribution of a numeric column")
        col_hist, col_bins = st.columns([3, 1])
        with col_hist:
            hist_col = st.selectbox("Column", num_cols, key="hist_col")
        with col_bins:
            n_bins = st.slider("Bins", 10, 100, 30, key="hist_bins")

        if st.button("Show histogram", key="btn_hist"):
            with st.spinner("Loading..."):
                df = run_sql(f'SELECT "{hist_col}" FROM "{selected_table}" LIMIT 500000')
                df = df.dropna()
                hist_values, bin_edges = np.histogram(df[hist_col], bins=n_bins)
                chart_df = pd.DataFrame({
                    hist_col: (bin_edges[:-1] + bin_edges[1:]) / 2,
                    "count": hist_values,
                })
                st.bar_chart(chart_df, x=hist_col, y="count", use_container_width=True)

        st.divider()

        # Row 2: Bar chart — category breakdown
        if cat_cols and num_cols:
            st.markdown("### Breakdown by category")
            c1, c2, c3 = st.columns(3)
            with c1:
                bar_cat = st.selectbox("Group by", cat_cols, key="bar_cat")
            with c2:
                bar_val = st.selectbox("Value", num_cols, key="bar_val")
            with c3:
                bar_agg = st.selectbox("Aggregation", ["AVG", "SUM", "COUNT", "MIN", "MAX"], key="bar_agg")

            if st.button("Show bar chart", key="btn_bar"):
                with st.spinner("Loading..."):
                    sql = f'''
                        SELECT "{bar_cat}" as category, {bar_agg}("{bar_val}") as value
                        FROM "{selected_table}"
                        GROUP BY "{bar_cat}"
                        ORDER BY value DESC
                        LIMIT 20
                    '''
                    df = run_sql(sql)
                    st.bar_chart(df, x="category", y="value", use_container_width=True)

            st.divider()

        # Row 3: Trend over time
        if date_cols and num_cols:
            st.markdown("### Trend over time")
            t1, t2, t3 = st.columns(3)
            with t1:
                trend_date = st.selectbox("Date column", date_cols, key="trend_date")
            with t2:
                trend_val = st.selectbox("Value column", num_cols, key="trend_val")
            with t3:
                trend_period = st.selectbox("Period", ["Month", "Year", "Week", "Day"], key="trend_period")

            period_sql = {
                "Month": f"strftime(\"{trend_date}\", '%Y-%m')",
                "Year": f"strftime(\"{trend_date}\", '%Y')",
                "Week": f"strftime(\"{trend_date}\", '%Y-W%W')",
                "Day": f"CAST(\"{trend_date}\" AS DATE)",
            }

            if st.button("Show trend", key="btn_trend"):
                with st.spinner("Loading..."):
                    ps = period_sql[trend_period]
                    sql = f'''
                        SELECT {ps} as period, AVG("{trend_val}") as avg_value
                        FROM "{selected_table}"
                        WHERE "{trend_date}" IS NOT NULL
                        GROUP BY {ps}
                        ORDER BY period
                    '''
                    df = run_sql(sql)
                    st.line_chart(df, x="period", y="avg_value", use_container_width=True)

            st.divider()

        # Row 4: Correlation heatmap (top pairs)
        if len(num_cols) >= 2:
            st.markdown("### Top correlations")
            if st.button("Compute correlations", key="btn_corr"):
                with st.spinner("Computing..."):
                    cols_sql = ", ".join(f'"{c}"' for c in num_cols[:15])
                    df = run_sql(f'SELECT {cols_sql} FROM "{selected_table}" LIMIT 100000')
                    corr = df.corr().round(3)

                    # Show as heatmap-style table
                    st.dataframe(
                        corr.style.background_gradient(cmap="RdBu_r", vmin=-1, vmax=1),
                        use_container_width=True,
                    )

                    # Strong pairs list
                    pairs = []
                    for i in range(len(corr.columns)):
                        for j in range(i + 1, len(corr.columns)):
                            v = corr.iloc[i, j]
                            if pd.notna(v) and abs(v) >= 0.5:
                                pairs.append({
                                    "Column A": corr.columns[i],
                                    "Column B": corr.columns[j],
                                    "Correlation": v,
                                })
                    if pairs:
                        pairs_df = pd.DataFrame(pairs).sort_values("Correlation", key=abs, ascending=False)
                        st.markdown("**Strong correlations (|r| >= 0.5):**")
                        st.dataframe(pairs_df, use_container_width=True, hide_index=True)

        # Row 5: Scatter plot
        if len(num_cols) >= 2:
            st.divider()
            st.markdown("### Scatter plot")
            s1, s2 = st.columns(2)
            with s1:
                scatter_x = st.selectbox("X axis", num_cols, index=0, key="scatter_x")
            with s2:
                scatter_y = st.selectbox("Y axis", num_cols, index=min(1, len(num_cols) - 1), key="scatter_y")

            if st.button("Show scatter", key="btn_scatter"):
                with st.spinner("Loading..."):
                    df = run_sql(
                        f'SELECT "{scatter_x}", "{scatter_y}" FROM "{selected_table}" LIMIT 5000'
                    )
                    st.scatter_chart(df, x=scatter_x, y=scatter_y, use_container_width=True)


# ─── Tab 3: Insights Report ───────────────────────────────────────────────────

with tab_insights:
    if not db_exists:
        st.warning("No database found.")
    else:
        st.markdown("Run the automated insight engine (statistics, correlation, outliers, clustering).")
        ic1, ic2 = st.columns(2)
        with ic1:
            insight_table = st.text_input("Table name", value=selected_table, key="insight_table")
        with ic2:
            n_clusters = st.number_input("K-means clusters", min_value=2, max_value=20, value=5, key="insight_k")

        if st.button("Generate report", key="insights_generate"):
            with st.spinner("Computing insights (this may take a minute for large datasets)..."):
                from insights.engine import InsightEngine
                from insights.report import generate_summary_report
                engine = InsightEngine(db_path=db_path)
                try:
                    results = engine.run_all(table_name=insight_table, n_clusters=n_clusters)
                    report = generate_summary_report(results, table_name=insight_table)
                    st.markdown(report)

                    # Charts from insight data
                    desc = results.get("descriptive", {})
                    if desc.get("stats"):
                        st.markdown("---")
                        st.markdown("### Descriptive statistics chart")
                        stats_data = []
                        for col, s in desc["stats"].items():
                            if s.get("mean") is not None:
                                stats_data.append({"column": col, "mean": s["mean"], "std": s.get("std", 0)})
                        if stats_data:
                            sdf = pd.DataFrame(stats_data).head(20)
                            st.bar_chart(sdf, x="column", y="mean", use_container_width=True)

                    outliers = results.get("outliers", {}).get("outliers", {})
                    if outliers:
                        st.markdown("### Outlier percentages by column")
                        odf = pd.DataFrame([
                            {"column": col, "outlier_pct": o["outlier_pct"]}
                            for col, o in outliers.items()
                            if o["outlier_pct"] > 0
                        ])
                        if not odf.empty:
                            st.bar_chart(odf, x="column", y="outlier_pct", use_container_width=True)

                    clust = results.get("clustering", {})
                    if clust.get("cluster_sizes"):
                        st.markdown("### Cluster sizes")
                        cdf = pd.DataFrame([
                            {"cluster": f"Cluster {k}", "size": v}
                            for k, v in clust["cluster_sizes"].items()
                        ])
                        st.bar_chart(cdf, x="cluster", y="size", use_container_width=True)
                except Exception as e:
                    st.error(str(e))
                finally:
                    engine.close()


# ─── Tab 4: Schema ────────────────────────────────────────────────────────────

with tab_schema:
    if not db_exists:
        st.warning("No database found.")
    else:
        db = get_db()
        for name in db.table_names():
            st.subheader(f"Table: {name}")
            schema_df = db.query(f'DESCRIBE "{name}"')
            st.dataframe(schema_df, use_container_width=True, hide_index=True)
        db.close()

"""Streamlit dashboard -- a pure API client for the Cloud Cost Optimizer backend.

Every number and row shown here comes from the FastAPI service (default
http://localhost:8000). This app holds no business logic of its own.
"""
import os

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

API_BASE = os.environ.get("COST_OPTIMIZER_API", "http://localhost:8000")

st.set_page_config(page_title="Cloud Cost Optimizer", layout="wide", page_icon="\U0001F4B0")

# A little CSS polish -- tighter metric cards, wrapping code blocks so long
# CLI commands don't force horizontal scroll on narrow/mobile viewports.
st.markdown(
    """
    <style>
    div[data-testid="stMetric"] {
        background: rgba(127,127,127,0.08);
        border-radius: 10px;
        padding: 14px 16px;
    }
    div[data-testid="stMetricValue"] { font-size: 1.6rem; }
    pre, code { white-space: pre-wrap !important; word-break: break-word !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

CHART_COLORS = px.colors.qualitative.Set2


def api_get(path, **params):
    r = requests.get(f"{API_BASE}{path}", params={k: v for k, v in params.items() if v not in (None, "")}, timeout=30)
    r.raise_for_status()
    return r.json()


def api_post_file(path, filename, content, content_type):
    files = {"file": (filename, content, content_type)}
    r = requests.post(f"{API_BASE}{path}", files=files, timeout=60)
    return r


def api_patch(path, json_body):
    r = requests.patch(f"{API_BASE}{path}", json=json_body, timeout=30)
    return r


st.title("Cloud Cost Optimizer & Remediation Engine")
st.caption(
    "FinOps dashboard -- ingest AWS/Azure billing exports, detect orphaned resources, "
    "review estimated savings, and get exact CLI commands to decommission the waste."
)

# ---------------------------------------------------------------------------
# Sidebar: connectivity, ingestion, export, reset
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Backend")
    st.code(API_BASE, language=None)
    try:
        api_get("/api/health")
        st.success("API reachable")
    except Exception as e:
        st.error(f"API unreachable: {e}")
        st.stop()

    st.header("Ingest billing export")
    provider = st.selectbox("Provider", ["aws", "azure"])
    uploaded = st.file_uploader("CSV or JSON billing export", type=["csv", "json"])
    if uploaded is not None and st.button("Ingest file", use_container_width=True):
        content_type = "text/csv" if uploaded.name.endswith(".csv") else "application/json"
        resp = api_post_file(f"/api/ingest/{provider}", uploaded.name, uploaded.getvalue(), content_type)
        if resp.status_code == 200:
            data = resp.json()
            st.success(
                f"Ingested {data['records_ingested']} records -- "
                f"found {data['orphaned_found']} orphaned resources "
                f"(${data['estimated_monthly_waste']:.2f}/mo waste)"
            )
            if data.get("skipped_rows"):
                st.warning(f"Skipped {data['skipped_rows']} row(s) with no resource_id.")
        else:
            st.error(f"Ingestion failed ({resp.status_code}): {resp.text}")

    st.divider()
    st.header("Export")
    export_provider = st.selectbox("Provider scope", ["ALL", "AWS", "AZURE"], key="export_provider")
    provider_param = None if export_provider == "ALL" else export_provider.lower()

    script_resp = requests.get(
        f"{API_BASE}/api/export/remediation-script",
        params={"provider": provider_param, "status": "OPEN"} if provider_param else {"status": "OPEN"},
        timeout=30,
    )
    st.download_button(
        "Download remediation script (.sh)",
        data=script_resp.content,
        file_name=f"remediation_{export_provider.lower()}.sh",
        mime="text/x-sh",
        use_container_width=True,
    )

    csv_resp = requests.get(
        f"{API_BASE}/api/export/findings-csv",
        params={"provider": provider_param} if provider_param else {},
        timeout=30,
    )
    st.download_button(
        "Download findings report (.csv)",
        data=csv_resp.content,
        file_name=f"orphaned_findings_{export_provider.lower()}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    st.divider()
    if st.button("Reset all data", use_container_width=True):
        r = requests.post(f"{API_BASE}/api/reset", timeout=30)
        if r.status_code == 200:
            st.success("Cleared.")
        else:
            st.error(r.text)

# ---------------------------------------------------------------------------
# KPI row -- always visible, whatever tab is open
# ---------------------------------------------------------------------------
summary = api_get("/api/summary")

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Resources Scanned", f"{summary['total_records']:,}")
k2.metric("Orphaned Resources", f"{summary['total_orphaned_resources']:,}")
k3.metric("Estimated Monthly Savings", f"${summary['total_estimated_monthly_waste']:,.2f}")
k4.metric("Waste % of Spend", f"{summary['waste_pct_of_spend']:.1f}%")

st.caption(f"Total monthly spend across all scanned resources: ${summary['total_monthly_spend']:,.2f}")

tab_overview, tab_orphaned, tab_records = st.tabs(
    ["\U0001F4CA Overview", "\U0001F50D Orphaned Resources & Remediation", "\U0001F4C1 All Scanned Records"]
)

# ---------------------------------------------------------------------------
# Overview tab -- resource distribution + estimated savings charts
# ---------------------------------------------------------------------------
with tab_overview:
    if summary["total_records"] == 0:
        st.info("No data ingested yet. Use the sidebar to upload a billing export and get started.")
    else:
        col_a, col_b = st.columns(2)

        with col_a:
            st.subheader("Resource Distribution")
            st.caption("All scanned resources, by type")
            dist_df = pd.DataFrame(summary["total_resources_by_type"])
            fig = px.pie(
                dist_df, names="resource_type", values="count", hole=0.45,
                color_discrete_sequence=CHART_COLORS,
            )
            fig.update_layout(margin=dict(t=10, b=10, l=10, r=10), legend_title_text="Resource type")
            fig.update_traces(textinfo="percent+label")
            st.plotly_chart(fig, use_container_width=True)

        with col_b:
            st.subheader("Estimated Savings by Resource Type")
            st.caption("Orphaned resources only")
            if summary["by_resource_type"]:
                type_df = pd.DataFrame(summary["by_resource_type"]).sort_values(
                    "estimated_monthly_savings", ascending=True
                )
                fig = px.bar(
                    type_df, x="estimated_monthly_savings", y="resource_type", orientation="h",
                    labels={"estimated_monthly_savings": "Est. monthly savings ($)", "resource_type": ""},
                    color_discrete_sequence=[CHART_COLORS[1]],
                    text="count",
                )
                fig.update_traces(texttemplate="%{text} resource(s)", textposition="outside")
                fig.update_layout(margin=dict(t=10, b=10, l=10, r=10))
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No orphaned resources detected -- nothing to chart here.")

        col_c, col_d = st.columns(2)

        with col_c:
            st.subheader("Monthly Spend by Provider")
            if summary["by_provider"]:
                spend_df = pd.DataFrame(
                    [{"provider": k, "monthly_spend": v} for k, v in summary["by_provider"].items()]
                )
                fig = px.bar(
                    spend_df, x="provider", y="monthly_spend", color="provider",
                    color_discrete_sequence=CHART_COLORS,
                    labels={"monthly_spend": "Monthly spend ($)"},
                )
                fig.update_layout(showlegend=False, margin=dict(t=10, b=10, l=10, r=10))
                st.plotly_chart(fig, use_container_width=True)

        with col_d:
            st.subheader("Waste by Detection Rule")
            if summary["by_rule"]:
                rule_df = pd.DataFrame(summary["by_rule"]).sort_values(
                    "estimated_monthly_savings", ascending=True
                )
                fig = px.bar(
                    rule_df, x="estimated_monthly_savings", y="rule_code", orientation="h",
                    labels={"estimated_monthly_savings": "Est. monthly savings ($)", "rule_code": ""},
                    color_discrete_sequence=[CHART_COLORS[2]],
                )
                fig.update_layout(margin=dict(t=10, b=10, l=10, r=10))
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Nothing to show yet.")

# ---------------------------------------------------------------------------
# Orphaned Resources tab -- filters, search, grouped-by-type browsing,
# remediation commands
# ---------------------------------------------------------------------------
with tab_orphaned:
    st.subheader("Filter & Search")
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        f_provider = st.selectbox("Provider", ["ALL", "AWS", "AZURE"], key="of_provider")
    with f2:
        f_status = st.selectbox("Status", ["OPEN", "DISMISSED", "REMEDIATED", "ALL"], key="of_status")
    with f3:
        f_rule = st.selectbox(
            "Rule",
            ["ALL", "UNATTACHED_DISK", "STOPPED_INSTANCE_WASTE", "IDLE_VM", "UNASSOCIATED_IP",
             "ORPHANED_SNAPSHOT", "IDLE_LOAD_BALANCER"],
            key="of_rule",
        )
    with f4:
        f_search = st.text_input("Search (resource ID or reason)", key="of_search", placeholder="e.g. vol-, idle, i-0abc...")

    params = {
        "provider": None if f_provider == "ALL" else f_provider,
        "status": None if f_status == "ALL" else f_status,
        "rule_code": None if f_rule == "ALL" else f_rule,
        "q": f_search or None,
    }
    orphaned = api_get("/api/orphaned", **params)

    group_by_type = st.checkbox("Group by resource type", value=True)
    st.caption(f"{len(orphaned)} matching resource(s)")

    if not orphaned:
        st.info("No orphaned resources match the current filters.")
    else:
        def render_item(item):
            header = (
                f"[{item['provider']}] {item['resource_id']}  |  "
                f"${item['estimated_monthly_savings']:.2f}/mo  |  risk: {item['risk_level']}  |  "
                f"status: {item['status']}"
            )
            with st.expander(header):
                st.write(f"**Rule:** {item['rule_code']}")
                st.write(f"**Reason:** {item['reason']}")
                st.write(f"**Region:** {item.get('region') or 'n/a'}")

                remediation = item.get("remediation")
                if remediation:
                    st.markdown("**Remediation -- AWS/Azure CLI command(s):**")
                    st.code(remediation["cli_command"], language="bash")
                    st.markdown("**Equivalent SDK / API logic:**")
                    st.code(remediation["api_logic"], language="python")
                    if remediation.get("warning"):
                        st.warning(remediation["warning"])

                b1, b2, b3 = st.columns(3)
                if b1.button("Mark Remediated", key=f"rem_{item['id']}"):
                    r = api_patch(f"/api/orphaned/{item['id']}/status", {"status": "REMEDIATED"})
                    if r.status_code == 200:
                        st.rerun()
                if b2.button("Dismiss", key=f"dis_{item['id']}"):
                    r = api_patch(f"/api/orphaned/{item['id']}/status", {"status": "DISMISSED"})
                    if r.status_code == 200:
                        st.rerun()
                if b3.button("Reopen", key=f"open_{item['id']}"):
                    r = api_patch(f"/api/orphaned/{item['id']}/status", {"status": "OPEN"})
                    if r.status_code == 200:
                        st.rerun()

        if group_by_type:
            df = pd.DataFrame(orphaned)
            for resource_type, group in df.groupby("resource_type"):
                group_savings = group["estimated_monthly_savings"].sum()
                st.markdown(f"### {resource_type}  ·  {len(group)} resource(s)  ·  ${group_savings:,.2f}/mo")
                for item in group.to_dict("records"):
                    render_item(item)
        else:
            for item in orphaned:
                render_item(item)

# ---------------------------------------------------------------------------
# All Scanned Records tab -- raw inventory, filterable/searchable
# ---------------------------------------------------------------------------
with tab_records:
    st.subheader("All Scanned Records")
    r1, r2, r3 = st.columns(3)
    with r1:
        r_provider = st.selectbox("Provider", ["ALL", "AWS", "AZURE"], key="rf_provider")
    with r2:
        r_type = st.text_input("Resource type contains", key="rf_type", placeholder="e.g. EC2, VOLUME")
    with r3:
        r_search = st.text_input("Search resource ID", key="rf_search", placeholder="e.g. vol-0a1b2c3d")

    records = api_get("/api/records", provider=None if r_provider == "ALL" else r_provider, limit=5000)
    records_df = pd.DataFrame(records)

    if not records_df.empty:
        if r_type:
            records_df = records_df[records_df["resource_type"].str.contains(r_type, case=False, na=False)]
        if r_search:
            records_df = records_df[records_df["resource_id"].str.contains(r_search, case=False, na=False)]

    st.caption(f"{len(records_df)} record(s)")
    if records_df.empty:
        st.info("No records match the current filters.")
    else:
        st.dataframe(records_df, use_container_width=True, hide_index=True)

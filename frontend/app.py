import os

import pandas as pd
from dotenv import load_dotenv
import requests
import streamlit as st

st.set_page_config(page_title="CloudPulse Support Triage", layout="wide")

load_dotenv()
API_URL = os.getenv("CLOUDPULSE_API_URL", "http://localhost:8000").rstrip("/")
API_TOKEN = os.getenv("CLOUDPULSE_API_TOKEN", "").strip()
RESOLUTION_MODES = ["All", "Escalated", "Needs Human Review", "Auto-Resolved"]
URGENCIES = ["All", "High", "Medium", "Low"]
PRESETS = {
    "Duplicate Charge (Angry)": {
        "customer_name": "Jordan Lee",
        "customer_email": "jordan@example.com",
        "message": "I have been charged twice for the same subscription and this is unacceptable. Fix it immediately.",
    },
    "Production API Outage": {
        "customer_name": "Taylor Morgan",
        "customer_email": "taylor@example.com",
        "message": "Our production API monitoring has been down for 30 minutes and we have lost visibility during an incident.",
    },
    "SSO Configuration Question": {
        "customer_name": "Riley Singh",
        "customer_email": "riley@example.com",
        "message": "We are on the Pro plan. Where can our organization admin configure SAML single sign-on?",
    },
}


def api_request(method, path, **kwargs):
    headers = dict(kwargs.pop("headers", {}))
    if API_TOKEN:
        headers["Authorization"] = f"Bearer {API_TOKEN}"
    response = requests.request(
        method,
        f"{API_URL}{path}",
        headers=headers,
        timeout=30,
        **kwargs,
    )
    response.raise_for_status()
    return response.json()


def set_preset(name):
    st.session_state["support_form_values"] = PRESETS[name]


def show_citations(ticket):
    citations = ticket.get("cited_sources", [])
    snippets = ticket.get("cited_snippets", [])
    if not citations:
        st.caption("No policy sources were retrieved.")
        return
    with st.expander("Cited policy snippets"):
        for source, snippet in zip(citations, snippets):
            st.markdown(f"**{source}**")
            st.write(snippet)


def show_ticket_result(ticket):
    st.success(
        f"Ticket #{ticket['id']} · {ticket['resolution_mode']} · {ticket['status']}"
    )
    columns = st.columns(4)
    columns[0].metric("Urgency", ticket["urgency"])
    columns[1].metric("Category", ticket["category"])
    columns[2].metric("Sentiment", ticket["sentiment"])
    columns[3].metric("Confidence", f"{ticket['confidence_score']}%")
    st.progress(ticket["confidence_score"] / 100)
    st.write(f"**Summary:** {ticket['summary']}")
    show_citations(ticket)
    if ticket["resolution_mode"] == "Auto-Resolved":
        st.info("The policy answer met the confidence threshold and was auto-resolved.")
    elif ticket["resolution_mode"] == "Escalated":
        st.warning("This ticket was escalated to a human agent.")
    else:
        st.info("This ticket is waiting for human review.")
    st.text_area(
        "Suggested reply",
        value=ticket["suggested_reply"],
        height=120,
        key=f"triage_reply_{ticket['id']}",
    )


for field in ("customer_name", "customer_email", "message"):
    st.session_state.setdefault(field, "")

health_error = None
try:
    api_request("GET", "/health")
except requests.RequestException:
    health_error = (
        f"FastAPI is not reachable at {API_URL}. Start the backend to use the portal."
    )
if not API_TOKEN:
    health_error = (
        "CLOUDPULSE_API_TOKEN is not configured. Set it in the local .env file "
        "and restart both services."
    )

st.title("CloudPulse AI Support Operations")
st.caption("Policy-grounded ticket triage, agent review, and support analytics.")
if health_error:
    st.warning(health_error)

portal_tab, agent_tab, analytics_tab = st.tabs(
    [
        "Customer Portal & Bulk Upload",
        "Human-in-the-Loop Agent Queue",
        "Support Analytics & Deflection",
    ]
)

with portal_tab:
    st.subheader("Submit a customer support request")
    preset_columns = st.columns(3)
    for column, preset_name in zip(preset_columns, PRESETS):
        column.button(
            preset_name,
            key=f"preset_{preset_name}",
            disabled=bool(health_error),
            on_click=set_preset,
            args=(preset_name,),
        )

    preset_values = st.session_state.pop("support_form_values", None)
    if preset_values:
        st.session_state.update(preset_values)

    with st.form("support_ticket_form"):
        customer_name = st.text_input("Name", key="customer_name")
        customer_email = st.text_input("Email", key="customer_email")
        message = st.text_area("Message", key="message", height=150)
        submitted = st.form_submit_button("Submit ticket", disabled=bool(health_error))

    if submitted:
        try:
            ticket = api_request(
                "POST",
                "/triage",
                json={
                    "customer_name": customer_name,
                    "customer_email": customer_email,
                    "message": message,
                },
            )
            st.session_state["latest_triage_result"] = ticket
        except requests.HTTPError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            st.error(f"Ticket submission failed: {detail}")
        except requests.RequestException as exc:
            st.error(f"Ticket submission failed: {exc}")

    if st.session_state.get("latest_triage_result"):
        st.subheader("Triage result")
        show_ticket_result(st.session_state["latest_triage_result"])

    with st.expander("Bulk ticket upload (CSV)"):
        st.write(
            "Upload a UTF-8 CSV with `customer_name`, `customer_email`, and `message` "
            "columns. Files are limited to 100 tickets and 2 MB."
        )
        uploaded_file = st.file_uploader(
            "Choose a ticket CSV",
            type=["csv"],
            disabled=bool(health_error),
            key="bulk_ticket_csv",
        )
        if st.button(
            "Triage CSV tickets",
            disabled=bool(health_error) or uploaded_file is None,
            key="submit_bulk_csv",
        ):
            try:
                created = api_request(
                    "POST",
                    "/tickets/bulk",
                    files={
                        "file": (
                            uploaded_file.name,
                            uploaded_file.getvalue(),
                            "text/csv",
                        )
                    },
                )
                st.session_state["latest_bulk_results"] = created
                st.success(f"Triaged and stored {len(created)} tickets.")
            except requests.HTTPError as exc:
                detail = exc.response.text if exc.response is not None else str(exc)
                st.error(f"Bulk upload failed: {detail}")
            except requests.RequestException as exc:
                st.error(f"Bulk upload failed: {exc}")

        for ticket in st.session_state.get("latest_bulk_results", []):
            with st.container(border=True):
                show_ticket_result(ticket)

with agent_tab:
    st.subheader("Human-in-the-loop agent queue")
    try:
        all_tickets = api_request("GET", "/tickets")
    except requests.RequestException as exc:
        all_tickets = []
        if not health_error:
            st.error(f"Could not load tickets: {exc}")

    filter_columns = st.columns(2)
    resolution_filter = filter_columns[0].selectbox(
        "Resolution mode",
        RESOLUTION_MODES,
        key="agent_resolution_filter",
    )
    urgency_filter = filter_columns[1].selectbox(
        "Urgency",
        URGENCIES,
        key="agent_urgency_filter",
    )
    matching = all_tickets
    if resolution_filter != "All":
        matching = [
            ticket for ticket in matching
            if ticket["resolution_mode"] == resolution_filter
        ]
    if urgency_filter != "All":
        matching = [ticket for ticket in matching if ticket["urgency"] == urgency_filter]

    if not matching:
        st.info("No tickets match the selected filters.")
    for ticket in matching:
        with st.container(border=True):
            st.markdown(
                f"### #{ticket['id']} · {ticket['customer_name']} "
                f"— {ticket['category']} / {ticket['urgency']}"
            )
            st.caption(
                f"{ticket['customer_email']} · {ticket['status']} · "
                f"{ticket['resolution_mode']} · {ticket['created_at']}"
            )
            st.write(f"**Summary:** {ticket['summary']}")
            with st.expander("Original customer message"):
                st.write(ticket["message"])
            st.metric("Triage confidence", f"{ticket['confidence_score']}%")
            show_citations(ticket)
            if ticket["status"] == "Open":
                reply_key = f"agent_reply_{ticket['id']}"
                st.text_area(
                    "Edit the customer reply",
                    value=ticket["suggested_reply"],
                    key=reply_key,
                    height=120,
                )
                if st.button("Approve & Send Reply", key=f"approve_{ticket['id']}"):
                    try:
                        api_request(
                            "PATCH",
                            f"/tickets/{ticket['id']}/resolve",
                            json={"final_reply": st.session_state[reply_key]},
                        )
                        st.success("Reply approved and ticket resolved.")
                        st.rerun()
                    except requests.RequestException as exc:
                        st.error(f"Could not resolve ticket: {exc}")
            elif ticket.get("final_reply"):
                st.write("**Sent reply**")
                st.write(ticket["final_reply"])

with analytics_tab:
    st.subheader("Support operations analytics")
    try:
        analytics_tickets = api_request("GET", "/tickets")
    except requests.RequestException as exc:
        analytics_tickets = []
        if not health_error:
            st.error(f"Could not load analytics: {exc}")

    total = len(analytics_tickets)
    auto_resolved_count = sum(
        ticket["resolution_mode"] == "Auto-Resolved" for ticket in analytics_tickets
    )
    escalated_count = sum(
        ticket["resolution_mode"] == "Escalated" for ticket in analytics_tickets
    )
    auto_rate = round(100 * auto_resolved_count / total, 1) if total else 0
    average_confidence = (
        round(sum(ticket["confidence_score"] for ticket in analytics_tickets) / total, 1)
        if total
        else 0
    )
    escalation_rate = round(100 * escalated_count / total, 1) if total else 0
    kpis = st.columns(4)
    kpis[0].metric("AI Auto-Resolution (Deflection) Rate", f"{auto_rate}%")
    kpis[1].metric("Average Confidence Score", f"{average_confidence}%")
    kpis[2].metric("Escalation Rate", f"{escalation_rate}%")
    kpis[3].metric("Total Tickets", total)

    analytics_filter = st.selectbox(
        "Report resolution mode",
        RESOLUTION_MODES,
        key="analytics_resolution_filter",
    )
    filtered = analytics_tickets
    if analytics_filter != "All":
        filtered = [
            ticket for ticket in filtered
            if ticket["resolution_mode"] == analytics_filter
        ]
    if filtered:
        report = pd.DataFrame(filtered)
        charts = st.columns(2)
        charts[0].write("**Tickets by Category**")
        charts[0].bar_chart(report["category"].value_counts().sort_index())
        charts[1].write("**Urgency Breakdown**")
        charts[1].bar_chart(report["urgency"].value_counts().reindex(URGENCIES[1:], fill_value=0))
        st.download_button(
            "Download Filtered Report (CSV)",
            data=report.to_csv(index=False).encode("utf-8"),
            file_name="cloudpulse_support_report.csv",
            mime="text/csv",
        )
    else:
        st.info("No tickets match the report filter.")

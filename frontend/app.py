import os

from dotenv import load_dotenv
import requests
import streamlit as st

st.set_page_config(page_title="CloudPulse Support Triage", layout="wide")

load_dotenv()
API_URL = os.getenv("CLOUDPULSE_API_URL", "http://localhost:8000").rstrip("/")
API_TOKEN = os.getenv("CLOUDPULSE_API_TOKEN", "").strip()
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
        timeout=10,
        **kwargs,
    )
    response.raise_for_status()
    return response.json()


def set_preset(name):
    st.session_state["support_form_values"] = PRESETS[name]


for field, default in {
    "customer_name": "",
    "customer_email": "",
    "message": "",
}.items():
    if field not in st.session_state:
        st.session_state[field] = default

health_error = None
try:
    api_request("GET", "/health")
except requests.RequestException:
    health_error = (
        f"FastAPI is not reachable at {API_URL}. Start the backend to submit tickets "
        "and load the operations queue."
    )
if not API_TOKEN:
    health_error = (
        "CLOUDPULSE_API_TOKEN is not configured. Set it in the local .env file "
        "and restart both services."
    )

st.title("CloudPulse Support Triage")
if health_error:
    st.warning(health_error)

support_tab, queue_tab = st.tabs(["Customer Support Portal", "Operations Triage Queue"])

with support_tab:
    st.subheader("Submit a support request")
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
            result = api_request(
                "POST",
                "/triage",
                json={
                    "customer_name": customer_name,
                    "customer_email": customer_email,
                    "message": message,
                },
            )
            st.session_state["latest_triage_result"] = result
            st.success(f"Ticket #{result['id']} submitted.")
        except requests.HTTPError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            st.error(f"Ticket submission failed: {detail}")
        except requests.RequestException as exc:
            st.error(f"Ticket submission failed: {exc}")

    triage_result = st.session_state.get("latest_triage_result")
    if triage_result:
        st.subheader("Triage result")
        metrics = st.columns(3)
        metrics[0].metric("Urgency", triage_result["urgency"])
        metrics[1].metric("Category", triage_result["category"])
        metrics[2].metric("Sentiment", triage_result["sentiment"])
        st.write(f"**Summary:** {triage_result['summary']}")
        if triage_result["needs_human_escalation"]:
            st.warning("This ticket needs human review.")
        st.text_area(
            "Suggested reply (editable)",
            value=triage_result["suggested_reply"],
            height=130,
            key=f"suggested_reply_{triage_result['id']}",
        )

with queue_tab:
    st.subheader("Operations triage queue")
    try:
        all_tickets = api_request("GET", "/tickets")
    except requests.RequestException as exc:
        all_tickets = []
        if not health_error:
            st.error(f"Could not load tickets: {exc}")

    total = len(all_tickets)
    open_high = sum(
        ticket["status"] == "Open" and ticket["urgency"] == "High"
        for ticket in all_tickets
    )
    escalation_rate = (
        round(100 * sum(ticket["needs_human_escalation"] for ticket in all_tickets) / total, 1)
        if total
        else 0
    )
    resolved_count = sum(ticket["status"] == "Resolved" for ticket in all_tickets)

    metric_columns = st.columns(4)
    metric_columns[0].metric("Total Tickets", total)
    metric_columns[1].metric("Open High-Urgency", open_high)
    metric_columns[2].metric("Escalation Rate (%)", escalation_rate)
    metric_columns[3].metric("Resolved Tickets", resolved_count)

    filter_columns = st.columns(2)
    status_filter = filter_columns[0].selectbox("Status", ["All", "Open", "Resolved"])
    urgency_filter = filter_columns[1].selectbox("Urgency", ["All", "High", "Medium", "Low"])
    matching = all_tickets
    if status_filter != "All":
        matching = [ticket for ticket in matching if ticket["status"] == status_filter]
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
                f"{ticket['created_at']}"
            )
            st.write(f"**Summary:** {ticket['summary']}")
            with st.expander("Original message"):
                st.write(ticket["message"])
            st.write("**Suggested reply**")
            st.write(ticket["suggested_reply"])
            if ticket["needs_human_escalation"]:
                st.warning("Human escalation required.")
            if ticket["status"] == "Open":
                if st.button("Mark Resolved", key=f"resolve_{ticket['id']}"):
                    try:
                        api_request("PATCH", f"/tickets/{ticket['id']}/resolve")
                        st.rerun()
                    except requests.RequestException as exc:
                        st.error(f"Could not resolve ticket: {exc}")

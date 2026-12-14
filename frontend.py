import json
from pathlib import Path
import streamlit as st
import requests

API_URL = "http://localhost:8010"
DATA = Path(__file__).resolve().parent / "data" / "tickets.json"
st.set_page_config(page_title="Support Inbox Assistant", layout="wide")
st.title("Support Inbox Assistant")
st.caption("AI-assisted first-pass triage. A human must review every suggested reply.")

tickets = json.loads(DATA.read_text(encoding="utf-8"))
ticket_by_id = {t["id"]: t for t in tickets}
if "triage_cache" not in st.session_state:
    st.session_state.triage_cache = {}
if "decisions" not in st.session_state:
    st.session_state.decisions = {}

left, right = st.columns([1, 2])
with left:
    st.subheader("Inbox")
    selected_id = st.selectbox(
        "Select a ticket",
        list(ticket_by_id),
        format_func=lambda tid: f"{tid} — {ticket_by_id[tid].get('subject') or '(no subject)'}"
    )
    ticket = ticket_by_id[selected_id]
    st.write(f"**From:** {ticket.get('from', 'Unknown')}")
    st.write(f"**Channel:** {ticket.get('channel', 'Unknown')}")
    st.write(f"**Received:** {ticket.get('received_at', 'Unknown')}")
    st.write("**Message**")
    st.write(ticket.get("body") or "_Empty message_")

with right:
    st.subheader("Triage result")
    if st.button("Run AI triage", type="primary"):
        try:
            response = requests.post(f"{API_URL}/triage/{selected_id}", timeout=120)
            response.raise_for_status()
            st.session_state.triage_cache[selected_id] = response.json()
        except requests.RequestException as exc:
            st.error(f"Could not reach the API: {exc}")

    result = st.session_state.triage_cache.get(selected_id)
    if result:
        c1, c2, c3 = st.columns(3)
        c1.metric("Category", result["category"])
        c2.metric("Priority", result["priority"])
        c3.metric("Confidence", f'{result["confidence"]:.0%}')
        st.write("**Summary**")
        st.write(result["summary"])
        if result["escalate"]:
            st.warning("Human escalation recommended.")
        edited_reply = st.text_area("Suggested reply (editable)", result["suggested_reply"], height=150)
        a, b = st.columns(2)
        with a:
            if st.button("Approve reply"):
                try:
                    r = requests.post(f"{API_URL}/review/{selected_id}",
                                     json={"status": "approved", "edited_reply": edited_reply})
                    r.raise_for_status()
                    st.session_state.decisions[selected_id] = "approved"
                    st.success("Approved for human handling. Nothing is sent automatically.")
                except requests.RequestException as exc:
                    st.error(str(exc))
        with b:
            if st.button("Reject suggestion"):
                try:
                    r = requests.post(f"{API_URL}/review/{selected_id}",
                                     json={"status": "rejected", "edited_reply": edited_reply})
                    r.raise_for_status()
                    st.session_state.decisions[selected_id] = "rejected"
                    st.info("Suggestion rejected.")
                except requests.RequestException as exc:
                    st.error(str(exc))
        if selected_id in st.session_state.decisions:
            st.caption(f"Review status: {st.session_state.decisions[selected_id]}")
    else:
        st.info("Select a ticket, then click 'Run AI triage'.")

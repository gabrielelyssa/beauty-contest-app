import csv
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

import consensus

st.set_page_config(page_title="Beauty Contest", page_icon="🎯")


def setting(name, default=""):
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


API_URL = setting("API_URL")
FIELDS = {"commits": ["timestamp", "uni_id", "commit"],
          "reveals": ["timestamp", "uni_id", "number", "nonce"]}


# the Google script answers in French
SERVER_ERRORS = {"date limite depassee": "the deadline has passed",
                 "trop tot pour reveler": "too early to reveal",
                 "kind inconnu": "unknown request type"}


def read(table):
    if API_URL:
        return consensus.fetch(API_URL, table)
    path = Path(f"{table}.csv")
    if not path.exists():
        return pd.DataFrame(columns=FIELDS[table])
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def append(table, row):
    """Append a row; rows are never edited or deleted."""
    if API_URL:
        r = requests.post(API_URL, json={"kind": table[:-1], **row}, timeout=20)
        r.raise_for_status()
        answer = r.json()
        if not answer["ok"]:
            raise ValueError(SERVER_ERRORS.get(answer["error"], answer["error"]))
        return
    path = Path(f"{table}.csv")
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS[table])
        if new:
            writer.writeheader()
        writer.writerow({"timestamp": datetime.now(timezone.utc).isoformat(), **row})


def send(table, row):
    try:
        append(table, row)
        return True
    except (requests.RequestException, ValueError) as e:
        st.error(f"Submission failed: {e}")
        return False


def valid_text(value):
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}", value))


st.title("🎯 Keynesian Beauty Contest")
st.write("Pick a whole number from 0 to 100. The closest to ⅔ of the average wins.")

if API_URL:
    limit = datetime.fromisoformat(consensus.DEADLINE)
    revealing = datetime.now(timezone.utc) > limit
    st.info(f"{'Reveal' if revealing else 'Commit'} phase. "
            f"Commit deadline: {limit:%d %B %Y, %H:%M} (Paris time).")
else:
    st.warning("Demo mode: data stays in local CSV files.")
    revealing = st.sidebar.radio("Phase (demo)", ["Commit", "Reveal"]) == "Reveal"

play, ledger, board_tab = st.tabs(["Play", "Ledger", "Results"])

with play:
    uni_id = st.text_input("University ID").strip()
    number = st.number_input("Your number", 0, 100, value=None, step=1)
    if not revealing:
        st.session_state.setdefault("nonce", secrets.token_hex(16))
        nonce = st.text_input("Secret nonce (generated for you)", key="nonce").strip()
    else:
        nonce = st.text_input("Your secret nonce").strip()

    if st.button("Submit my reveal" if revealing else "Submit my commit", type="primary"):
        if number is None or not valid_text(uni_id) or not valid_text(nonce):
            st.error("Fill in all three fields (letters, digits, _ . @ - only).")
        elif revealing:
            if send("reveals", {"uni_id": uni_id, "number": str(number), "nonce": nonce}):
                st.success("Reveal recorded. Check its status in the Results tab.")
        else:
            commit = consensus.make_commit(uni_id, number, nonce)
            if send("commits", {"uni_id": uni_id, "commit": commit}):
                st.session_state.receipt = (
                    f"uni_id={uni_id}\nnumber={number}\nnonce={nonce}\ncommit={commit}\n")

    if "receipt" in st.session_state and not revealing:
        st.success("Commit recorded. Download your receipt: you need it to reveal.")
        st.code(st.session_state.receipt, language=None)
        st.download_button("Download my receipt", st.session_state.receipt, "my_receipt.txt")

try:
    commits, reveals = read("commits"), read("reveals")
except requests.RequestException as e:
    st.error(f"Ledger unreachable: {e}")
    st.stop()

with ledger:
    for name, df in (("commits", commits), ("reveals", reveals)):
        st.subheader(name.capitalize())
        st.dataframe(df, hide_index=True)
        st.download_button(f"Download {name}.csv", df.to_csv(index=False), f"{name}.csv")

with board_tab:
    if not revealing:
        st.write("Results appear after the commit deadline.")
    else:
        merged = consensus.merge(commits, reveals, consensus.DEADLINE if API_URL else None)
        board, summary = consensus.results(merged)
        st.text(summary)
        st.dataframe(board, hide_index=True)
        st.download_button("Download leaderboard.csv", board.to_csv(index=False), "leaderboard.csv")
        st.download_button("Download summary.txt", summary, "summary.txt")
        st.subheader("Status of each reveal")
        st.dataframe(merged, hide_index=True)

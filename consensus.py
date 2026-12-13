"""Consensus rules. Independent verification: python consensus.py API_URL"""
import hashlib
import io
import sys
from datetime import datetime

import pandas as pd
import requests

DEADLINE = "2026-12-15T23:59:59+01:00"  # Paris time


def make_commit(uni_id, number, nonce):
    return hashlib.sha256(f"{uni_id}|{number}|{nonce}".encode()).hexdigest()


def fetch(api_url, table):
    r = requests.get(api_url, params={"table": table}, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"
    return pd.read_csv(io.StringIO(r.text), dtype=str, keep_default_na=False)


def merge(commits, reveals, deadline=DEADLINE):
    """Latest reveal + latest prior commit, valid hash, number between 0 and 100.
    deadline=None: no deadline filter (demo mode)."""
    c, r = commits.copy(), reveals.copy()
    for df in (c, r):
        df["time"] = pd.to_datetime(df["timestamp"], utc=True, format="ISO8601")
    if deadline:
        limit = datetime.fromisoformat(deadline)
        c, r = c[c["time"] <= limit], r[r["time"] > limit]
    rows = []
    for uni_id, group in r.groupby("uni_id"):
        last = group.sort_values("time", kind="stable").iloc[-1]
        prior = c[(c["uni_id"] == uni_id) & (c["time"] < last["time"])]
        prior = prior.sort_values("time", kind="stable")
        number = last["number"]
        if prior.empty:
            status = "no valid commit"
        elif make_commit(uni_id, number, last["nonce"]) != prior.iloc[-1]["commit"]:
            status = "hash mismatch"
        elif not (number.isdecimal() and 0 <= int(number) <= 100):
            status = "out of range 0-100"
        else:
            status = "valid"
        rows.append({"uni_id": uni_id, "number": number, "status": status})
    return pd.DataFrame(rows, columns=["uni_id", "number", "status"])


def results(merged):
    valid = merged[merged["status"] == "valid"].copy()
    if valid.empty:
        return valid, "No valid entry."
    valid["number"] = valid["number"].astype(int)
    total, n = int(valid["number"].sum()), len(valid)
    target = 2 * total / (3 * n)
    # integer distance (x 3n) so that ties are exact
    valid["gap"] = (valid["number"] * 3 * n - 2 * total).abs()
    valid = valid.sort_values(["gap", "uni_id"])
    winners = valid[valid["gap"] == valid["gap"].min()]["uni_id"]
    valid["distance"] = valid["gap"] / (3 * n)
    summary = (f"Valid participants: {n}\nAverage: {total / n:.4f}\n"
               f"Target (2/3): {target:.4f}\nWinner(s): {', '.join(winners)}\n")
    return valid[["uni_id", "number", "distance"]], summary


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python consensus.py API_URL")
    merged = merge(fetch(sys.argv[1], "commits"), fetch(sys.argv[1], "reveals"))
    board, summary = results(merged)
    merged.to_csv("merged.csv", index=False)
    board.to_csv("leaderboard.csv", index=False)
    with open("summary.txt", "w", encoding="utf-8") as f:
        f.write(summary)
    print(summary)

import sqlite3
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from agent import DB, PATHS, INTERVAL
from capacity import demo, history, predict

GIB = 2**30
st.set_page_config(page_title="Disk capacity | Operations", layout="wide")
st.sidebar.caption("OPERATIONS   /   STORAGE")
st.sidebar.title("Capacity monitor")
mode = st.sidebar.radio("Source", ["Local collector", "Synthetic demo"])
volume = st.sidebar.selectbox("Volume", list(PATHS), disabled=mode != "Local collector")
threshold = st.sidebar.slider("Warning window (hours)", 12, 168, 48, 12)
st.sidebar.caption("Local analysis · UTC timestamps · Refreshes each minute")
st.sidebar.button("Refresh now")


@st.fragment(run_every=60)
def dashboard():
    now = int(time.time())
    synthetic = mode == "Synthetic demo"
    st.caption("DISK CAPACITY    /    " + ("SIMULATION" if synthetic else "LOCAL HISTORY"))
    st.title("Demo volume" if synthetic else volume)
    if synthetic:
        st.info("Synthetic data for demonstration. Excluded from monitoring and alerts.")
        points = demo(now)
    else:
        try:
            points = history(DB, volume) if Path(DB).is_file() else []
        except sqlite3.Error as exc:
            st.error(f"History unavailable. Check collector status and database permissions. {exc}")
            return
    if not points:
        st.info("Waiting for the first sample. Start python agent.py with the same database and paths, or choose Synthetic demo.")
        return
    f = predict(points, now, INTERVAL*3)
    p = points[-1]
    eta = f.hours
    st.caption(f"Last observation · {pd.Timestamp(p.ts, unit='s', tz='UTC')}   /   {len(points):,} records")
    a, b, c, d = st.columns(4)
    a.metric("Disk used", f"{p.percent:.1f}%")
    b.metric("Available", f"{p.available/GIB:.2f} GiB")
    c.metric("Net growth", "—" if f.rate is None else f"{f.rate*24/GIB:+.2f} GiB/d")
    d.metric("Time to full", "—" if eta is None else f"{eta:.1f} h")
    notes = {
        "stale": "Samples are outdated or the clock is ahead. Check collection and time sync.",
        "learning": "Learning the baseline. At least 12 samples spanning 6 hours are required.",
        "unstable": "Validation error exceeds 5% of capacity. Investigate abrupt changes.",
        "steady": "No sustained loss of available space in this window.",
        "beyond horizon": "The fitted trend does not reach zero within 30 days.",
        "growing": "Available space is declining. Review the trend against scheduled workloads.",
        "full": "No space available to this account. Follow your incident runbook."
    }
    if f.state in ("stale", "full"):
        st.error(notes[f.state])
    elif (eta is not None and eta <= threshold) or p.available <= p.total*.1:
        st.warning("Review capacity now. Check growth sources, retention and expansion options. " + notes[f.state])
    else:
        st.info(notes[f.state])
    st.subheader("Available space")
    rows = [(x.ts, x.available/GIB, "Observed") for x in points if x.ts >= p.ts-604800]
    if eta:
        rows += [(p.ts, p.available/GIB, "Projected"), (p.ts+eta*3600, 0, "Projected")]
    df = pd.DataFrame(rows, columns=["UTC", "GiB", "Series"])
    df.UTC = pd.to_datetime(df.UTC, unit="s", utc=True)
    chart = alt.Chart(df).mark_line(point=len(rows)<15).encode(
        x=alt.X("UTC:T", scale=alt.Scale(type="utc")),
        y=alt.Y("GiB:Q", title="Available GiB", scale=alt.Scale(zero=True)),
        color=alt.Color("Series:N", scale=alt.Scale(domain=["Observed","Projected"],
                        range=["#02766B","#CF571E"])),
        strokeDash="Series:N", tooltip=["UTC:T", "GiB:Q", "Series:N"]
    ).properties(height=320)
    st.altair_chart(chart, use_container_width=True)
    if f.mae is not None:
        st.caption(f"Theil–Sen regression · {f.count} training-window points · Holdout mean absolute error {f.mae/GIB:.3f} GiB")
    st.caption("The projection assumes the recent trend continues. Reserved blocks can make available space smaller than total minus used.")
    with st.expander("Recent observations"):
        st.dataframe(df[df.Series == "Observed"].tail(48).iloc[::-1], hide_index=True)


dashboard()

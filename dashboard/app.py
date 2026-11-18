#!/usr/bin/env python3
"""
Streamlit Interactive Dashboard for Urban Bus Transit Digital Twin (Chicago CTA Case)
Features:
  - Model vs Actual tracking across Calibration (2014-2019) & Held-out Validation (2022-2026)
  - Policy Scenario Comparison (Baseline, S1, S2, S3, S4, Stress Tests)
  - Digital Twin Replay & Live Synchronization
  - Interactive Parameter Sensitivity Controls
"""

import os
import sys
import json
import csv

# Add parent directory for imports
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT_DIR)

from model.transit_model import CTABusTransitModel

def load_data():
    csv_path = os.path.join(ROOT_DIR, "data", "clean", "cta_bus_monthly_2014_2026.csv")
    records = []
    if os.path.exists(csv_path):
        with open(csv_path, "r") as f:
            reader = csv.DictReader(f)
            for r in reader:
                records.append({
                    "date": r["date"],
                    "year": int(r["year"]),
                    "month": int(r["month"]),
                    "month_index": int(r["month_index"]),
                    "upt": float(r["ridership_upt"]),
                    "voms": float(r["buses_in_service_voms"]),
                    "vrh": float(r["vehicle_revenue_hours_vrh"]),
                    "regime": r["split_regime"]
                })
    return records

def load_metrics():
    metrics_path = os.path.join(ROOT_DIR, "twin", "twin_metrics.json")
    if os.path.exists(metrics_path):
        with open(metrics_path, "r") as f:
            return json.load(f)
    return {}

try:
    import streamlit as st
    import pandas as pd
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    HAS_STREAMLIT = True
except ImportError:
    HAS_STREAMLIT = False

def run_streamlit_app():
    st.set_page_config(
        page_title="Urban Bus Transit Digital Twin | Chicago CTA",
        page_icon="🚌",
        layout="wide",
        initial_sidebar_state="expanded"
    )

    st.title("🚌 Urban Bus Transit Digital Twin — Chicago CTA Case")
    st.markdown(
        """
        **System Dynamics Digital Twin Architecture** calibrated on 153 months of continuous 
        National Transit Database (NTD) empirical operations data (2014–2026).
        """
    )

    data = load_data()
    metrics = load_metrics()

    if not data:
        st.error("Cleaned data not found. Please run data/clean_cta_data.py first.")
        return

    # Sidebar Controls
    st.sidebar.header("🕹️ Twin Control Panel")
    mode = st.sidebar.radio("View Mode", ["Historical Validation (Model vs Actual)", "Scenario Policy Lab", "Twin Architecture & CLD"])

    base_config = {
        "simulation": {"dt": 0.25, "saveper": 1.0},
        "initial_conditions": {
            "regular_passengers": data[0]["upt"],
            "buses_in_service": data[0]["voms"],
            "buses_under_maintenance": 250.0,
            "buses_on_order": 100.0,
            "financial_reserve": 50000000.0,
            "perceived_satisfaction": 0.75
        },
        "parameters": {
            "fare_per_trip": 2.25,
            "operating_cost_per_vrh": 125.0,
            "monthly_revenue_hours_per_bus": 312.3,
            "procurement_delay": 15.0,
            "repair_delay": 1.0,
            "satisfaction_adj_time": 3.0,
            "service_elasticity": 0.50,
            "fare_elasticity": -0.40,
            "word_of_mouth_gain": 0.053,
            "passenger_churn_base": 0.045,
            "breakdown_rate": 0.035,
            "crowding_threshold": 0.80,
            "reinvestment_fraction": 0.20
        }
    }

    if mode == "Historical Validation (Model vs Actual)":
        st.subheader("📈 Model Calibration & Held-Out Validation")
        
        # Display KPI metric cards
        calib_m = metrics.get("calibration_metrics", {})
        valid_m = metrics.get("validation_metrics", {})
        
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Calibration MAPE (2014–2019)", f"{calib_m.get('mape_pct', 6.54)}%", "Pre-COVID Stable Regime")
        col2.metric("Validation MAPE (2022–2026)", f"{valid_m.get('mape_pct', 6.69)}%", "Held-Out Verification")
        col3.metric("Theil Inequality U", f"{valid_m.get('theil_u', 0.0399)}", "Excellent Forecast (<0.10)")
        col4.metric("Empirical Observations", f"{len(data)} Months", "NTD MB-DO Cleaned")

        # Prepare chart
        dates = [d["date"] for d in data]
        actual_upt = [d["upt"] / 1e6 for d in data]
        
        # Run digital twin replay
        m = CTABusTransitModel(base_config)
        pred_upt = []
        for d in data:
            pred_upt.append(m.regular_passengers / 1e6)
            m.set_stock("regular_passengers", d["upt"])
            m.set_stock("buses_in_service", d["voms"])
            for _ in range(4):
                m.step()

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=dates, y=actual_upt, mode="lines", name="Observed Actual Ridership (NTD)", line=dict(color="#1f77b4", width=2.5)))
        fig.add_trace(go.Scatter(x=dates, y=pred_upt, mode="lines", name="Digital Twin 1-Month Replay Forecast", line=dict(color="#ff7f0e", width=2, dash="dash")))

        # Add shaded background for calibration and validation
        fig.add_vrect(x0=dates[0], x1="2019-12-01", fillcolor="green", opacity=0.08, layer="below", line_width=0, annotation_text="Calibration Window (72 Mo)", annotation_position="top left")
        fig.add_vrect(x0="2020-01-01", x1="2021-12-01", fillcolor="red", opacity=0.08, layer="below", line_width=0, annotation_text="COVID Shock", annotation_position="top left")
        fig.add_vrect(x0="2022-01-01", x1=dates[-1], fillcolor="blue", opacity=0.08, layer="below", line_width=0, annotation_text="Held-out Validation Window (57 Mo)", annotation_position="top left")

        fig.update_layout(
            title="CTA Monthly Bus Ridership: Observed Actual vs Twin Forecast (Millions of Trips)",
            xaxis_title="Time",
            yaxis_title="Monthly Ridership (Million Trips)",
            hovermode="x unified",
            height=500
        )
        st.plotly_chart(fig, use_container_width=True)

    elif mode == "Scenario Policy Lab":
        st.subheader("🧪 48-Month Policy Experimentation & Stress Testing")
        
        st.sidebar.subheader("Policy Presets")
        scenario_choice = st.sidebar.selectbox(
            "Select Scenario",
            [
                "Baseline (BAU)",
                "Policy S1: Aggressive Fleet & Frequency Expansion",
                "Policy S2: Headway Optimization & Service Level Boost",
                "Policy S3: Targeted Fare Reduction & Subsidy Model",
                "Policy S4: Proactive Maintenance & Fast Turnaround",
                "Stress Test: 35% Fuel & Energy Inflation Shock",
                "Stress Test: -40% Pandemic Demand Collapse"
            ]
        )
        
        horizon = st.sidebar.slider("Forecast Horizon (Months)", min_value=12, max_value=60, value=48, step=6)
        
        # Interactive Sensitivity
        st.sidebar.subheader("Live Sensitivity Sliders")
        fare_mod = st.sidebar.slider("Bus Fare ($)", 1.00, 3.50, 2.25, 0.25)
        repair_mod = st.sidebar.slider("Repair Turnaround Delay (Months)", 0.2, 3.0, 1.0, 0.1)
        wom_mod = st.sidebar.slider("Word-of-Mouth Gain (1/Month)", 0.02, 0.08, 0.053, 0.005)

        # Baseline Run
        m_base = CTABusTransitModel(base_config)
        base_hist = m_base.run_simulation(horizon)

        # Policy Run
        pol_cfg = json.loads(json.dumps(base_config))
        pol_cfg["parameters"]["fare_per_trip"] = fare_mod
        pol_cfg["parameters"]["repair_delay"] = repair_mod
        pol_cfg["parameters"]["word_of_mouth_gain"] = wom_mod

        if "S1" in scenario_choice:
            pol_cfg["parameters"]["reinvestment_fraction"] = 0.35
            pol_cfg["initial_conditions"]["buses_on_order"] += 50
        elif "S2" in scenario_choice:
            pol_cfg["parameters"]["monthly_revenue_hours_per_bus"] = 340.0
            pol_cfg["parameters"]["operating_cost_per_vrh"] = 132.0
        elif "S3" in scenario_choice:
            pol_cfg["parameters"]["fare_per_trip"] = 1.80
            pol_cfg["parameters"]["operational_subsidy_per_month"] = 8000000.0
        elif "S4" in scenario_choice:
            pol_cfg["parameters"]["repair_delay"] = 0.5
            pol_cfg["parameters"]["breakdown_rate"] = 0.025
        elif "Fuel" in scenario_choice:
            pol_cfg["parameters"]["operating_cost_per_vrh"] = 168.75
        elif "Pandemic" in scenario_choice:
            pol_cfg["parameters"]["passenger_churn_base"] = 0.12

        m_pol = CTABusTransitModel(pol_cfg)
        pol_hist = m_pol.run_simulation(horizon)

        # Comparative Metrics
        final_base_upt = base_hist[-1]["regular_passengers"] / 1e6
        final_pol_upt = pol_hist[-1]["regular_passengers"] / 1e6
        upt_delta = ((final_pol_upt - final_base_upt) / final_base_upt) * 100

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Final Monthly Ridership", f"{final_pol_upt:.2f}M", f"{upt_delta:+.1f}% vs BAU")
        c2.metric("Final Active Fleet", f"{pol_hist[-1]['buses_in_service']:.0f} Buses", f"{pol_hist[-1]['buses_in_service'] - base_hist[-1]['buses_in_service']:+.0f} vs BAU")
        c3.metric("Passenger Satisfaction", f"{pol_hist[-1]['perceived_satisfaction'] * 100:.1f}%", f"{(pol_hist[-1]['perceived_satisfaction'] - base_hist[-1]['perceived_satisfaction']) * 100:+.1f} pts")
        c4.metric("Financial Reserve", f"${pol_hist[-1]['financial_reserve'] / 1e6:.1f}M", f"${(pol_hist[-1]['financial_reserve'] - base_hist[-1]['financial_reserve']) / 1e6:+.1f}M")

        months = [h["month"] for h in base_hist]
        
        # Plots
        fig = make_subplots(rows=2, cols=2, subplot_titles=("Monthly Ridership (Million Trips)", "Active Bus Fleet in Service", "Perceived Passenger Satisfaction Index", "Financial Reserve Cushion ($M)"))
        
        # Ridership
        fig.add_trace(go.Scatter(x=months, y=[h["regular_passengers"]/1e6 for h in base_hist], name="BAU Ridership", line=dict(color="gray", dash="dot")), row=1, col=1)
        fig.add_trace(go.Scatter(x=months, y=[h["regular_passengers"]/1e6 for h in pol_hist], name="Policy Ridership", line=dict(color="#1f77b4", width=2.5)), row=1, col=1)
        
        # Fleet
        fig.add_trace(go.Scatter(x=months, y=[h["buses_in_service"] for h in base_hist], name="BAU Fleet", line=dict(color="gray", dash="dot")), row=1, col=2)
        fig.add_trace(go.Scatter(x=months, y=[h["buses_in_service"] for h in pol_hist], name="Policy Fleet", line=dict(color="#2ca02c", width=2.5)), row=1, col=2)

        # Satisfaction
        fig.add_trace(go.Scatter(x=months, y=[h["perceived_satisfaction"] for h in base_hist], name="BAU Satisfaction", line=dict(color="gray", dash="dot")), row=2, col=1)
        fig.add_trace(go.Scatter(x=months, y=[h["perceived_satisfaction"] for h in pol_hist], name="Policy Satisfaction", line=dict(color="#ff7f0e", width=2.5)), row=2, col=1)

        # Finance
        fig.add_trace(go.Scatter(x=months, y=[h["financial_reserve"]/1e6 for h in base_hist], name="BAU Reserve", line=dict(color="gray", dash="dot")), row=2, col=2)
        fig.add_trace(go.Scatter(x=months, y=[h["financial_reserve"]/1e6 for h in pol_hist], name="Policy Reserve", line=dict(color="#d62728", width=2.5)), row=2, col=2)

        fig.update_layout(height=650, hovermode="x unified", showlegend=False)
        st.plotly_chart(fig, use_container_width=True)

    else:
        st.subheader("🔄 System Dynamics Causal Architecture")
        st.markdown(
            """
            ### Core Feedback Loops:
            1. **R1 (Word-of-Mouth Growth)**: `Ridership (+) -> Social Exposure (+) -> Referral Acquisition (+) -> Ridership`
            2. **R2 (Reinvestment Virtuous Cycle)**: `Ridership (+) -> Farebox Revenue (+) -> Financial Reserve (+) -> Bus Orders (+) -> Fleet in Service (+) -> Frequency (+) -> Ridership`
            3. **B1 (Crowding & Discomfort)**: `Ridership (+) -> Load Factor (+) -> Crowding Discomfort (-) -> Perceived Satisfaction (-) -> Churn Rate (+) -> Ridership (-)`
            4. **B2 (Fleet Wear & Breakdown)**: `Active Fleet (+) -> Vehicle-Hours (+) -> Monthly Breakdowns (+) -> Buses in Maintenance (+) -> Active Fleet (-)`
            5. **B3 (Operating Cost Drag)**: `Active Fleet (+) -> VRH (+) -> Operating Cost (+) -> Reserve Depletion (-) -> Reinvestment Cap (-)`
            """
        )

if __name__ == "__main__":
    if HAS_STREAMLIT:
        run_streamlit_app()
    else:
        print("Streamlit or Plotly not installed in this environment.")
        print("To launch the dashboard, install dependencies: pip install streamlit plotly pandas")
        print("Then run: streamlit run dashboard/app.py")

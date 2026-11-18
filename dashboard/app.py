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
import importlib

# Add parent directory for imports
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT_DIR)

import model.transit_model as tm_module
import route_pilot.corridor_simulator as cs_module
importlib.reload(tm_module)
importlib.reload(cs_module)

from model.transit_model import CTABusTransitModel
from route_pilot.corridor_simulator import CorridorSimulator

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
    mode = st.sidebar.radio(
        "View Mode", 
        [
            "Historical Validation (Model vs Actual)", 
            "Scenario Policy Lab", 
            "Route 79 Corridor Pilot (Traffic & Station Demand)",
            "Twin Architecture & CLD"
        ]
    )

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

    elif mode == "Route 79 Corridor Pilot (Traffic & Station Demand)":
        st.subheader("🚌 Micro-Corridor Pilot: Chicago CTA Route #79 (79th Street)")
        st.markdown(
            """
            This discrete-event pilot tests the two out-of-scope micro behaviors:
            1. **Sub-Route Traffic Bottlenecks:** Congestion & traffic signal delays along specific road segments.
            2. **Station-Specific Passenger Intensity:** High arrival rates at major transfer hubs (e.g. 79th & Dan Ryan Red Line station).
            """
        )

        st.sidebar.subheader("🚦 Sub-Route Traffic Controls")
        bottleneck_mult = st.sidebar.slider(
            "Dan Ryan Bottleneck Congestion (Link 6->7)", 
            min_value=1.0, max_value=4.0, value=2.2, step=0.2,
            help="1.0 = Free flow, 2.2 = Normal rush hour, >3.0 = Severe traffic jam"
        )
        western_traffic = st.sidebar.slider(
            "Western Ave Hub Congestion (Link 3->4)", 
            min_value=1.0, max_value=3.0, value=1.3, step=0.1
        )

        st.sidebar.subheader("👥 Station Passenger Demand")
        red_line_demand = st.sidebar.slider(
            "Dan Ryan Red Line Station Arrival Rate (pax/min)", 
            min_value=3.0, max_value=25.0, value=15.0, step=1.0,
            help="High-volume rapid transit transfer hub"
        )
        planned_headway = st.sidebar.slider(
            "Planned Bus Dispatch Headway (minutes)", 
            min_value=3.0, max_value=12.0, value=6.0, step=0.5
        )

        # Run corridor simulation
        corridor_sim = CorridorSimulator()
        traffic_overrides = {
            (6, 7): bottleneck_mult,
            (3, 4): western_traffic
        }
        demand_overrides = {
            7: red_line_demand
        }

        res = corridor_sim.run_simulation(
            traffic_overrides=traffic_overrides,
            demand_overrides=demand_overrides,
            headway_min=planned_headway
        )

        # Top Summary Metrics
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Corridor Run Time", f"{res['avg_corridor_runtime_min']} min", "Terminal-to-Terminal")
        c2.metric("Bus Bunching Incidents", f"{res['total_bunching_events']}", "Headway gap < 35% of planned")
        
        raw_st_metrics = res.get("station_metrics", [])
        total_denied = sum(st_m.get("total_denied", 0) for st_m in raw_st_metrics)
        c3.metric("Platform Denied Boardings", f"{total_denied:,}", "Riders left behind due to full buses")
        
        avg_wait = (sum(st_m.get("avg_wait_min", 0.0) for st_m in raw_st_metrics) / len(raw_st_metrics)) if raw_st_metrics else 0.0
        c4.metric("Avg Passenger Wait Time", f"{avg_wait:.1f} min", f"Planned nominal: {planned_headway/2.0:.1f} min")

        # Visual Plot 1: Geospatial Corridor Map (Plotly Mapbox)
        st.write("#### 🗺️ Geospatial Corridor Map: Chicago CTA Route #79 (79th Street)")
        st.caption("Road segments are colored by real-time traffic congestion. Station circles are sized by passenger demand and colored by platform crowding (Green: Clear, Orange: Moderate, Red: Denied Boardings).")

        map_fig = go.Figure()

        # Safe extraction of segment_metrics with fallback
        segment_metrics = res.get("segment_metrics")
        if not segment_metrics:
            segment_metrics = []
            for (u, v), seg in corridor_sim.segments.items():
                u_st = corridor_sim.stations.get(u, {})
                v_st = corridor_sim.stations.get(v, {})
                t_mult = traffic_overrides.get((u, v), seg.get("traffic_multiplier", 1.0))
                segment_metrics.append({
                    "from_id": u,
                    "to_id": v,
                    "from_name": u_st.get("name", f"Station {u}"),
                    "to_name": v_st.get("name", f"Station {v}"),
                    "from_lat": u_st.get("lat", 41.750),
                    "from_lon": u_st.get("lon", -87.650),
                    "to_lat": v_st.get("lat", 41.750),
                    "to_lon": v_st.get("lon", -87.650),
                    "traffic_multiplier": t_mult,
                    "base_freeflow_min": seg.get("base_freeflow_min", 4.0)
                })

        # Version-adaptive Plotly Map adapter (Plotly 6+ uses Scattermap/map, Plotly <6 uses Scattermapbox/mapbox)
        has_scattermap = hasattr(go, "Scattermap")
        ScatterMap = go.Scattermap if has_scattermap else getattr(go, "Scattermapbox", None)
        map_layout_key = "map" if has_scattermap else "mapbox"

        if ScatterMap is not None:
            # Add Road Segments as colored lines
            for seg in segment_metrics:
                t_mult = seg["traffic_multiplier"]
                if t_mult <= 1.15:
                    line_color = "#2ecc71" # Green
                    status_txt = "Free Flow"
                elif t_mult <= 1.6:
                    line_color = "#f39c12" # Orange
                    status_txt = "Moderate Traffic"
                else:
                    line_color = "#e74c3c" # Red bottleneck
                    status_txt = "Severe Bottleneck"

                map_fig.add_trace(ScatterMap(
                    lon=[seg["from_lon"], seg["to_lon"]],
                    lat=[seg["from_lat"], seg["to_lat"]],
                    mode="lines",
                    line=dict(width=5.5, color=line_color),
                    hoverinfo="text",
                    text=f"<b>Segment:</b> {seg['from_name']} → {seg['to_name']}<br><b>Traffic:</b> {t_mult:.1f}x ({status_txt})<br><b>Base Time:</b> {seg['base_freeflow_min']} min",
                    showlegend=False
                ))

            # Add Stations as interactive nodes
            st_metrics = res.get("station_metrics", [])
            st_lats = [
                st.get("lat") or corridor_sim.stations.get(st.get("station_id", 0), {}).get("lat", 41.750) 
                for st in st_metrics
            ]
            st_lons = [
                st.get("lon") or corridor_sim.stations.get(st.get("station_id", 0), {}).get("lon", -87.650) 
                for st in st_metrics
            ]
            st_names = [
                st.get("station_name") or corridor_sim.stations.get(st.get("station_id", 0), {}).get("name", "Station") 
                for st in st_metrics
            ]
            st_boarded = [st.get("total_boarded", 0) for st in st_metrics]
            st_denied = [st.get("total_denied", 0) for st in st_metrics]
            st_rates = [st.get("arrival_rate_per_min", 1.0) for st in st_metrics]
            st_waits = [st.get("avg_wait_min", 0.0) for st in st_metrics]

            node_sizes = [max(12, min(32, int(r * 1.6))) for r in st_rates]
            node_colors = [
                "#e74c3c" if d > 100 else ("#f39c12" if d > 0 else "#27ae60") 
                for d in st_denied
            ]

            hover_texts = [
                f"<b>{name}</b><br>"
                f"• Passenger Demand: {rate:.1f} pax/min<br>"
                f"• Total Boarded: {boarded:,}<br>"
                f"• Denied Boardings: {denied:,}<br>"
                f"• Avg Wait Time: {wait:.1f} min"
                for name, rate, boarded, denied, wait in zip(st_names, st_rates, st_boarded, st_denied, st_waits)
            ]

            map_fig.add_trace(ScatterMap(
                lat=st_lats,
                lon=st_lons,
                mode="markers+text",
                marker=dict(
                    size=node_sizes,
                    color=node_colors,
                    opacity=0.9
                ),
                text=[f"[{st.get('station_id', idx+1)}] {st.get('station_name', '').split('(')[0]}" for idx, st in enumerate(st_metrics)],
                textposition="top right",
                hoverinfo="text",
                hovertext=hover_texts,
                showlegend=False
            ))

            layout_dict = {
                map_layout_key: dict(
                    style="carto-positron",
                    center=dict(lat=41.7505, lon=-87.6450),
                    zoom=11.6
                ),
                "margin": dict(l=0, r=0, t=10, b=0),
                "height": 500
            }
            map_fig.update_layout(**layout_dict)
            st.plotly_chart(map_fig, use_container_width=True)
        else:
            # Fallback to streamlit native map
            map_df = pd.DataFrame([
                {
                    "lat": s.get("lat") or corridor_sim.stations.get(s.get("station_id", 0), {}).get("lat", 41.750), 
                    "lon": s.get("lon") or corridor_sim.stations.get(s.get("station_id", 0), {}).get("lon", -87.650), 
                    "station": s.get("station_name", "Station")
                } 
                for s in res.get("station_metrics", [])
            ])
            st.map(map_df, zoom=11)

        # Visual Plot 2: Time-Space Trajectory (The classic transit diagram to show bus bunching)
        st.write("#### ⏱️ Time-Space Trajectory Diagram (Bus Bunching Visualization)")
        st.caption("Parallel lines indicate regular spacing. When lines converge or touch, buses are bunched together!")

        traj_fig = go.Figure()
        station_names = [st_m.get("station_name", f"Station {st_m.get('station_id')}") for st_m in res.get("station_metrics", [])]
        
        for b_id, trajectory in res["bus_trajectories"].items():
            if not trajectory:
                continue
            times = [pt["arrival_time"] for pt in trajectory]
            s_indices = [pt["station_id"] for pt in trajectory]
            
            traj_fig.add_trace(go.Scatter(
                x=times,
                y=s_indices,
                mode="lines+markers",
                name=f"Bus #{b_id}",
                line=dict(width=1.8),
                marker=dict(size=4),
                hovertemplate="Bus #%{text}<br>Time: %{x:.1f} min<br>Station: %{y}<extra></extra>",
                text=[str(b_id)] * len(times)
            ))

        traj_fig.update_layout(
            height=500,
            xaxis_title="Simulation Time Elapsed (Minutes)",
            yaxis=dict(
                tickmode="array",
                tickvals=list(range(1, len(station_names) + 1)),
                ticktext=station_names,
                title="Corridor Stations (West -> East)"
            ),
            hovermode="closest",
            showlegend=False
        )
        st.plotly_chart(traj_fig, use_container_width=True)

        # Visual Plot 3: Station Crowding and Denied Boardings
        st.write("#### 👥 Station-by-Station Boardings vs. Denied Boardings (Capacity Overflow)")
        st_df = pd.DataFrame([
            {
                "station_name": st.get("station_name") or corridor_sim.stations.get(st.get("station_id", 0), {}).get("name", f"Station {st.get('station_id')}"),
                "total_boarded": st.get("total_boarded", 0),
                "total_denied": st.get("total_denied", 0)
            }
            for st in res.get("station_metrics", [])
        ])

        bar_fig = go.Figure()
        bar_fig.add_trace(go.Bar(
            x=st_df["station_name"],
            y=st_df["total_boarded"],
            name="Boarded Passengers",
            marker_color="#2ca02c"
        ))
        bar_fig.add_trace(go.Bar(
            x=st_df["station_name"],
            y=st_df["total_denied"],
            name="Denied Boardings (Platform Overflow)",
            marker_color="#d62728"
        ))
        bar_fig.update_layout(
            barmode="stack",
            xaxis_tickangle=-30,
            yaxis_title="Total Passengers",
            height=400,
            hovermode="x unified"
        )
        st.plotly_chart(bar_fig, use_container_width=True)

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


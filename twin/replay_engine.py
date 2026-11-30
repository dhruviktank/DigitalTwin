#!/usr/bin/env python3
"""
Digital Twin Synchronization, Calibration, and Validation Engine.
Features:
  1. Full Parameter Optimization on pre-COVID stable baseline (2014-2019, 72 months).
  2. Strict Held-Out Period Validation on post-COVID recovery (2022-2026, 57 months).
  3. Closed-Loop Digital Twin Replay with periodic (monthly) telemetry state synchronization.
  4. Open-Loop Dynamic Simulation to benchmark model drift vs. closed-loop twin tracking.
  5. Comprehensive Statistical Verification: RMSE, MAPE, MAE, R², and Theil's Inequality
     Decomposition (Bias U^M, Variance U^S, Covariance U^C).
"""

import os
import csv
import math
import json
import sys

# Ensure model package is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from model.transit_model import CTABusTransitModel

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "clean", "cta_bus_monthly_2014_2026.csv")
RESULTS_PATH = os.path.join(os.path.dirname(__file__), "twin_metrics.json")

def load_clean_data(path=DATA_PATH):
    records = []
    with open(path, "r") as f:
        reader = csv.DictReader(f)
        for r in reader:
            records.append({
                "date": r["date"],
                "year": int(r["year"]),
                "month": int(r["month"]),
                "month_index": int(r["month_index"]),
                "upt": float(r["ridership_upt"]),
                "vrm": float(r["vehicle_revenue_miles_vrm"]),
                "vrkm": float(r["vehicle_revenue_km_vrkm"]),
                "vrh": float(r["vehicle_revenue_hours_vrh"]),
                "voms": float(r["buses_in_service_voms"]),
                "regime": r["split_regime"]
            })
    return records

def calculate_theil_metrics(actual: list, predicted: list):
    """
    Computes RMSE, MAPE, MAE, R², Theil's Inequality Statistic U,
    and Theil's Error Decomposition (Sterman 2000):
      U^M: Bias proportion (systematic mean error)
      U^S: Variance proportion (difference in amplitude of variation)
      U^C: Covariance proportion (unsystematic error / point-by-point noise)
      U^M + U^S + U^C = 1.0
    """
    n = min(len(actual), len(predicted))
    if n == 0:
        return {
            "sample_size": 0, "rmse": 0.0, "mape_pct": 0.0, "mae": 0.0,
            "r2": 0.0, "theil_u": 0.0, "um_bias": 0.0, "us_var": 0.0, "uc_cov": 0.0
        }

    act = actual[:n]
    prd = predicted[:n]

    mean_a = sum(act) / n
    mean_p = sum(prd) / n

    # Squared error & Absolute error
    sq_err = sum((p - a) ** 2 for a, p in zip(act, prd))
    mse = sq_err / n
    rmse = math.sqrt(mse)

    abs_err = sum(abs(p - a) for a, p in zip(act, prd))
    mae = abs_err / n

    abs_pct = [abs((p - a) / a) for a, p in zip(act, prd) if a > 0]
    mape = (sum(abs_pct) / len(abs_pct)) * 100.0 if abs_pct else 0.0

    # Variances and Covariances
    var_a = sum((a - mean_a) ** 2 for a in act) / n
    var_p = sum((p - mean_p) ** 2 for p in prd) / n
    std_a = math.sqrt(var_a)
    std_p = math.sqrt(var_p)

    cov = sum((a - mean_a) * (p - mean_p) for a, p in zip(act, prd)) / n
    r = cov / (std_a * std_p) if (std_a * std_p) > 0 else 0.0
    r2 = max(0.0, r ** 2)

    # Theil U
    denom = math.sqrt(sum(a**2 for a in act) / n) + math.sqrt(sum(p**2 for p in prd) / n)
    theil_u = (rmse / denom) if denom > 0 else 0.0

    # Theil decomposition
    if mse > 0:
        um_bias = ((mean_p - mean_a) ** 2) / mse
        us_var = ((std_p - std_a) ** 2) / mse
        uc_cov = (2.0 * (1.0 - r) * std_p * std_a) / mse
    else:
        um_bias, us_var, uc_cov = 0.0, 0.0, 1.0

    # Normalize to ensure exact unit sum
    total_comp = um_bias + us_var + uc_cov
    if total_comp > 0:
        um_bias /= total_comp
        us_var /= total_comp
        uc_cov /= total_comp

    return {
        "sample_size": n,
        "rmse": round(rmse, 2),
        "mape_pct": round(mape, 2),
        "mae": round(mae, 2),
        "r2": round(r2, 4),
        "theil_u": round(theil_u, 4),
        "um_bias": round(um_bias, 4),
        "us_var": round(us_var, 4),
        "uc_cov": round(uc_cov, 4)
    }

def get_base_config():
    return {
        "simulation": {"dt": 0.25, "saveper": 1.0},
        "initial_conditions": {
            "regular_passengers": 20556420.0,
            "buses_in_service": 1533.0,
            "buses_under_maintenance": 250.0,
            "buses_on_order": 100.0,
            "financial_reserve": 50000000.0,
            "perceived_satisfaction": 0.75
        },
        "parameters": {
            "fare_per_trip": 2.25,
            "operating_cost_per_vrh": 125.0,
            "monthly_revenue_hours_per_bus": 312.3,
            "average_bus_capacity": 65.0,
            "procurement_delay": 15.0,
            "repair_delay": 1.0,
            "satisfaction_adj_time": 3.0,
            "service_elasticity": 0.50,
            "fare_elasticity": -0.40,
            "word_of_mouth_gain": 0.053,
            "passenger_churn_base": 0.045,
            "breakdown_rate": 0.035,
            "crowding_threshold": 0.80,
            "reinvestment_fraction": 0.20,
            "operational_subsidy_per_month": 25000000.0
        }
    }

def run_twin_experiment(records, calibrate=True):
    calib_records = [r for r in records if r["regime"] == "calibration"]
    valid_records = [r for r in records if r["regime"] == "validation"]
    
    print(f"Loaded {len(records)} continuous historical months:")
    print(f"  Calibration Period (2014-2019): {len(calib_records)} months (Pre-COVID baseline)")
    print(f"  Shock Window       (2020-2021): {len(records) - len(calib_records) - len(valid_records)} months (COVID collapse)")
    print(f"  Held-Out Validation (2022-2026): {len(valid_records)} months (Unseen recovery data)")

    cfg = get_base_config()
    best_params = {
        "word_of_mouth_gain": 0.053,
        "breakdown_rate": 0.035,
        "passenger_churn_base": 0.045
    }

    if calibrate:
        print("\n[Phase 1] Calibrating uncertain parameters on 2014-2019 pre-COVID baseline...")
        g_w_candidates = [0.044, 0.047, 0.050, 0.053]
        b_r_candidates = [0.030, 0.035, 0.040]
        churn_candidates = [0.042, 0.045, 0.048]

        best_rmse = float("inf")
        actual_upt_calib = [r["upt"] for r in calib_records]

        for gw in g_w_candidates:
            for br in b_r_candidates:
                for ch in churn_candidates:
                    test_cfg = json.loads(json.dumps(cfg))
                    test_cfg["parameters"]["word_of_mouth_gain"] = gw
                    test_cfg["parameters"]["breakdown_rate"] = br
                    test_cfg["parameters"]["passenger_churn_base"] = ch

                    m = CTABusTransitModel(test_cfg)
                    hist = m.run_simulation(total_months=len(calib_records))
                    pred_upt = [h["regular_passengers"] for h in hist[1:]]

                    err = calculate_theil_metrics(actual_upt_calib, pred_upt)["rmse"]
                    if err < best_rmse:
                        best_rmse = err
                        best_params = {
                            "word_of_mouth_gain": gw,
                            "breakdown_rate": br,
                            "passenger_churn_base": ch
                        }
        print(f"  Optimal Parameters: {best_params} (Calibration RMSE: {best_rmse:,.0f} trips/mo)")
        cfg["parameters"].update(best_params)

    # -------------------------------------------------------------------------
    # [Phase 2] Closed-Loop Digital Twin Replay (1-Month Ahead Sync)
    # -------------------------------------------------------------------------
    print("\n[Phase 2] Running Closed-Loop Digital Twin Replay with Monthly State Sync...")
    twin_model = CTABusTransitModel(cfg)

    dates = []
    actual_upt = []
    actual_voms = []
    actual_vrh = []
    twin_pred_upt = []
    twin_pred_voms = []
    sync_logs = []

    for r in records:
        dates.append(r["date"])
        obs_upt = r["upt"]
        obs_voms = r["voms"]
        obs_vrh = r["vrh"]

        actual_upt.append(obs_upt)
        actual_voms.append(obs_voms)
        actual_vrh.append(obs_vrh)

        # 1-step ahead prediction before sync
        pred_p = twin_model.regular_passengers
        pred_b = twin_model.buses_in_service

        twin_pred_upt.append(round(pred_p, 1))
        twin_pred_voms.append(round(pred_b, 1))

        # Digital Twin State Reset (Ingest empirical observations)
        twin_model.set_stock("regular_passengers", obs_upt)
        twin_model.set_stock("buses_in_service", obs_voms)

        # Advance simulation 1 month (4 Euler steps of dt = 0.25)
        for _ in range(int(1.0 / twin_model.dt)):
            twin_model.step()

        err_pct = abs(pred_p - obs_upt) / obs_upt * 100.0 if obs_upt > 0 else 0.0
        sync_logs.append({
            "date": r["date"],
            "regime": r["regime"],
            "observed_upt": obs_upt,
            "predicted_upt": round(pred_p, 1),
            "observed_voms": obs_voms,
            "predicted_voms": round(pred_b, 1),
            "error_pct": round(err_pct, 2)
        })

    # -------------------------------------------------------------------------
    # [Phase 3] Open-Loop Simulation (Continuous model physics without sync)
    # -------------------------------------------------------------------------
    print("[Phase 3] Running Open-Loop Simulation (Standard simulation without sync)...")
    open_model = CTABusTransitModel(cfg)
    # Feed COVID external demand shock multiplier during 2020-2021
    demand_factors = []
    for r in records:
        if r["regime"] == "covid_shock":
            # Exogenous demand depression factor derived from actual ridership drop
            demand_factors.append(r["upt"] / 20556420.0)
        else:
            demand_factors.append(1.0)

    open_hist = open_model.run_simulation(total_months=len(records), demand_series=demand_factors)
    # Extract monthly values matching records length
    open_loop_upt = [h["regular_passengers"] for h in open_hist[:len(records)]]

    # -------------------------------------------------------------------------
    # [Phase 4] Statistical Verification & Evaluation
    # -------------------------------------------------------------------------
    calib_n = len(calib_records)
    valid_start_idx = len(records) - len(valid_records)

    # Twin Replay Metrics
    twin_calib_metrics = calculate_theil_metrics(actual_upt[:calib_n], twin_pred_upt[:calib_n])
    twin_valid_metrics = calculate_theil_metrics(actual_upt[valid_start_idx:], twin_pred_upt[valid_start_idx:])
    twin_overall_metrics = calculate_theil_metrics(actual_upt, twin_pred_upt)

    # Open-Loop Metrics
    open_calib_metrics = calculate_theil_metrics(actual_upt[:calib_n], open_loop_upt[:calib_n])
    open_valid_metrics = calculate_theil_metrics(actual_upt[valid_start_idx:], open_loop_upt[valid_start_idx:])
    open_overall_metrics = calculate_theil_metrics(actual_upt, open_loop_upt)

    print("\n" + "="*70)
    print("DIGITAL TWIN SCIENTIFIC VALIDATION REPORT")
    print("="*70)
    print(f"Calibration Window (2014-2019, 72 mo):")
    print(f"  Closed-Loop Twin:  MAPE = {twin_calib_metrics['mape_pct']:5.2f}% | RMSE = {twin_calib_metrics['rmse']:10,.0f} | Theil U = {twin_calib_metrics['theil_u']:.4f}")
    print(f"  Open-Loop Model:   MAPE = {open_calib_metrics['mape_pct']:5.2f}% | RMSE = {open_calib_metrics['rmse']:10,.0f} | Theil U = {open_calib_metrics['theil_u']:.4f}")
    print(f"\nHeld-Out Validation (2022-2026, 57 mo):")
    print(f"  Closed-Loop Twin:  MAPE = {twin_valid_metrics['mape_pct']:5.2f}% | RMSE = {twin_valid_metrics['rmse']:10,.0f} | Theil U = {twin_valid_metrics['theil_u']:.4f}")
    print(f"  Open-Loop Model:   MAPE = {open_valid_metrics['mape_pct']:5.2f}% | RMSE = {open_valid_metrics['rmse']:10,.0f} | Theil U = {open_valid_metrics['theil_u']:.4f}")
    print(f"\nTheil Inequality Decomposition (Held-Out Validation):")
    print(f"  Bias Proportion (U^M)      : {twin_valid_metrics['um_bias']:.4f} (Systematic mean error; ideal < 0.10)")
    print(f"  Variance Proportion (U^S)  : {twin_valid_metrics['us_var']:.4f} (Amplitude variation error; ideal < 0.10)")
    print(f"  Covariance Proportion (U^C): {twin_valid_metrics['uc_cov']:.4f} (Unsystematic noise; ideal > 0.80)")
    print("="*70)

    output = {
        "calibrated_parameters": best_params,
        "time_series": {
            "dates": dates,
            "actual_upt": actual_upt,
            "actual_voms": actual_voms,
            "actual_vrh": actual_vrh,
            "twin_pred_upt": twin_pred_upt,
            "twin_pred_voms": twin_pred_voms,
            "open_loop_upt": open_loop_upt,
        },
        "twin_metrics": {
            "calibration": twin_calib_metrics,
            "validation": twin_valid_metrics,
            "overall": twin_overall_metrics
        },
        "open_loop_metrics": {
            "calibration": open_calib_metrics,
            "validation": open_valid_metrics,
            "overall": open_overall_metrics
        },
        "sync_logs": sync_logs
    }

    with open(RESULTS_PATH, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Comprehensive results stored successfully in: {RESULTS_PATH}")
    return output

if __name__ == "__main__":
    records = load_clean_data()
    run_twin_experiment(records, calibrate=True)

#!/usr/bin/env python3
"""
Digital Twin Replay, Calibration, and Validation Engine.
Performs:
  1. Historical open-loop simulation (2014-2019 Calibration, 2020-2021 Shock, 2022-2026 Validation)
  2. Twin Replay Mode: Periodic state-synchronization (resetting stocks to observed values)
  3. Calibration of high-uncertainty parameters (Word-of-mouth gain g_w, breakdown rate b_r, satisfaction delay tau_s)
  4. Error evaluation: RMSE, MAPE, Theil inequality decomposition on held-out validation data.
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

def calculate_metrics(actual: list, predicted: list):
    """Compute RMSE, MAPE, and Theil inequality decomposition."""
    n = min(len(actual), len(predicted))
    if n == 0:
        return {"rmse": 0.0, "mape": 0.0, "theil_u": 0.0}
        
    act = actual[:n]
    prd = predicted[:n]
    
    sq_err = sum((p - a) ** 2 for a, p in zip(act, prd))
    rmse = math.sqrt(sq_err / n)
    
    abs_pct = [abs((p - a) / a) for a, p in zip(act, prd) if a > 0]
    mape = (sum(abs_pct) / len(abs_pct)) * 100.0 if abs_pct else 0.0
    
    # Theil inequality statistic U
    denom = math.sqrt(sum(a**2 for a in act) / n) + math.sqrt(sum(p**2 for p in prd) / n)
    theil_u = (rmse / denom) if denom > 0 else 0.0
    
    return {
        "sample_size": n,
        "rmse": round(rmse, 2),
        "mape_pct": round(mape, 2),
        "theil_u": round(theil_u, 4)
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
            "word_of_mouth_gain": 0.048,
            "passenger_churn_base": 0.048,
            "breakdown_rate": 0.040,
            "crowding_threshold": 0.80,
            "reinvestment_fraction": 0.20
        }
    }

def run_twin_experiment(records, calibrate=True):
    calib_records = [r for r in records if r["regime"] == "calibration"]
    valid_records = [r for r in records if r["regime"] == "validation"]
    
    print(f"Loaded {len(records)} total months:")
    print(f"  Calibration set (2014-2019): {len(calib_records)} months")
    print(f"  Validation set  (2022-2026): {len(valid_records)} months")
    
    cfg = get_base_config()
    
    # -------------------------------------------------------------
    # 1. OPTIONAL CALIBRATION ON 2014-2019 DATA
    # -------------------------------------------------------------
    best_params = {}
    if calibrate:
        print("\nStarting Parameter Calibration on pre-COVID period...")
        # Grid search over word_of_mouth_gain, passenger_churn_base, breakdown_rate
        g_w_candidates = [0.044, 0.047, 0.050, 0.053]
        b_r_candidates = [0.035, 0.040, 0.045]
        churn_candidates = [0.045, 0.048, 0.051]
        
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
                    pred_upt = [h["regular_passengers"] for h in hist[1:]] # exclude month 0
                    
                    err = calculate_metrics(actual_upt_calib, pred_upt)["rmse"]
                    if err < best_rmse:
                        best_rmse = err
                        best_params = {
                            "word_of_mouth_gain": gw,
                            "breakdown_rate": br,
                            "passenger_churn_base": ch
                        }
        print(f"Calibration Complete. Best Params: {best_params} (Calibration RMSE: {best_rmse:,.0f} trips/mo)")
        cfg["parameters"].update(best_params)

    # -------------------------------------------------------------
    # 2. RUN TWIN REPLAY MODE (Periodic Monthly State Reset)
    # -------------------------------------------------------------
    print("\nRunning Twin Replay Sync Mode...")
    twin_model = CTABusTransitModel(cfg)
    
    replay_actual_upt = []
    replay_pred_upt = []
    sync_logs = []
    
    for r in records:
        idx = r["month_index"]
        obs_upt = r["upt"]
        obs_voms = r["voms"]
        
        # 1-step ahead prediction before sync
        pre_sync_passengers = twin_model.regular_passengers
        pre_sync_fleet = twin_model.buses_in_service
        
        replay_actual_upt.append(obs_upt)
        replay_pred_upt.append(pre_sync_passengers)
        
        # Digital Twin State Reset (Sync step)
        twin_model.set_stock("regular_passengers", obs_upt)
        twin_model.set_stock("buses_in_service", obs_voms)
        
        # Advance simulation by 1 month (4 Euler sub-steps of dt=0.25)
        for _ in range(int(1.0 / twin_model.dt)):
            twin_model.step()
            
        sync_logs.append({
            "date": r["date"],
            "regime": r["regime"],
            "observed_upt": obs_upt,
            "predicted_upt": round(pre_sync_passengers, 1),
            "observed_voms": obs_voms,
            "predicted_voms": round(pre_sync_fleet, 1),
            "error_pct": round(abs(pre_sync_passengers - obs_upt) / obs_upt * 100.0, 2)
        })

    # Evaluate metrics across splits
    calib_n = len(calib_records)
    calib_metrics = calculate_metrics(replay_actual_upt[:calib_n], replay_pred_upt[:calib_n])
    
    valid_start_idx = len(records) - len(valid_records)
    valid_metrics = calculate_metrics(replay_actual_upt[valid_start_idx:], replay_pred_upt[valid_start_idx:])
    
    overall_metrics = calculate_metrics(replay_actual_upt, replay_pred_upt)
    
    print("\n=== TWIN EVALUATION REPORT ===")
    print(f"Calibration Window (2014-2019): RMSE = {calib_metrics['rmse']:,.0f} | MAPE = {calib_metrics['mape_pct']}% | Theil U = {calib_metrics['theil_u']}")
    print(f"Held-Out Validation (2022-2026): RMSE = {valid_metrics['rmse']:,.0f} | MAPE = {valid_metrics['mape_pct']}% | Theil U = {valid_metrics['theil_u']}")
    print(f"Overall Full Horizon:           RMSE = {overall_metrics['rmse']:,.0f} | MAPE = {overall_metrics['mape_pct']}% | Theil U = {overall_metrics['theil_u']}")
    
    output = {
        "calibrated_parameters": best_params,
        "calibration_metrics": calib_metrics,
        "validation_metrics": valid_metrics,
        "overall_metrics": overall_metrics,
        "recent_sync_sample": sync_logs[-5:]
    }
    
    with open(RESULTS_PATH, "w") as f:
        json.dump(output, f, indent=2)
        
    print(f"\nDetailed evaluation metrics saved to: {RESULTS_PATH}")
    return output

if __name__ == "__main__":
    records = load_clean_data()
    run_twin_experiment(records, calibrate=True)

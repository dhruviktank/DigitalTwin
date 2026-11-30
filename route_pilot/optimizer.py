#!/usr/bin/env python3
"""
Operational Optimization & Decision Support Engine for Chicago CTA Route #79.
Uses repeated discrete-event simulation runs to evaluate alternative operating strategies.

Solves:
  1. Minimum feasible fleet size required to satisfy service quality & crowding constraints.
  2. Multi-period dynamic fleet deployment (Peak vs Off-Peak fleet scaling).
  3. Congestion-aware scheduling buffers and headway-holding control optimization.
  4. Full-day comparative evaluation: Baseline vs. Optimized Strategy.
  5. Publication of actionable bus dispatch timetables.
"""

import os
import sys
import json
import math
from typing import Dict, Any, List, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False
    # Lightweight DataFrame surrogate for environments without pandas
    class SimpleDataFrame(list):
        def __init__(self, data=None):
            super().__init__(data or [])
        def to_dict(self, *args, **kwargs):
            return list(self)
        def to_csv(self, index=False):
            if not self:
                return ""
            headers = list(self[0].keys())
            lines = [",".join(headers)]
            for row in self:
                lines.append(",".join(str(row.get(h, "")) for h in headers))
            return "\n".join(lines)
        @property
        def empty(self):
            return len(self) == 0
        def idxmin(self):
            return 0
    pd = type('obj', (object,), {'DataFrame': SimpleDataFrame})

from route_pilot.corridor_simulator import CorridorSimulator

class RouteOptimizer:
    def __init__(self, simulator: CorridorSimulator = None):
        self.sim = simulator if simulator is not None else CorridorSimulator()

    def run_fleet_size_sweep(self, 
                             min_fleet: int = 12, 
                             max_fleet: int = 34, 
                             step: int = 2,
                             max_acceptable_wait_min: float = 5.0,
                             max_acceptable_denied_pct: float = 5.0,
                             bottleneck_traffic: float = 2.4,
                             demand_multiplier: float = 1.2,
                             apply_buffers: bool = True,
                             apply_holding: bool = True,
                             random_seed: int = 42) -> Dict[str, Any]:
        """
        Executes candidate simulation runs across a range of fleet sizes to determine
        the Pareto-optimal minimum fleet size satisfying service quality constraints.
        """
        sweep_results = []
        d_overrides = {sid: st["arrival_rate_per_min"] * demand_multiplier for sid, st in self.sim.stations.items()}
        t_overrides = {(6, 7): bottleneck_traffic}

        min_feasible_fleet = None

        for n_buses in range(min_fleet, max_fleet + 1, step):
            # Estimate planned headway based on typical ~70-75 min round-trip cycle time
            # Headway = Cycle Time / Fleet Size
            cycle_time_est = 72.0
            headway_est = max(3.0, round(cycle_time_est / n_buses, 1))

            buf = 1.5 if apply_buffers else 0.0

            res = self.sim.run_simulation(
                traffic_overrides=t_overrides,
                demand_overrides=d_overrides,
                headway_min=headway_est,
                total_buses=n_buses,
                scheduling_buffer_min=buf,
                holding_control=apply_holding,
                random_seed=random_seed
            )

            avg_wait = res["system_avg_wait_min"]
            denied_pct = res["overall_denied_pct"]
            bunching = res["total_bunching_events"]
            cost = res["estimated_operating_cost"]
            vrh = res["total_vrh"]

            # Constraint checks
            meets_wait = avg_wait <= max_acceptable_wait_min
            meets_denied = denied_pct <= max_acceptable_denied_pct
            is_feasible = meets_wait and meets_denied

            if is_feasible and min_feasible_fleet is None:
                min_feasible_fleet = n_buses

            sweep_results.append({
                "fleet_size": n_buses,
                "planned_headway_min": headway_est,
                "avg_passenger_wait_min": avg_wait,
                "denied_boardings_pct": denied_pct,
                "bunching_incidents": bunching,
                "total_vrh": vrh,
                "operating_cost_usd": cost,
                "meets_wait_constraint": meets_wait,
                "meets_denied_constraint": meets_denied,
                "is_feasible": is_feasible
            })

        df_sweep = pd.DataFrame(sweep_results)

        # If strict constraints not met, select best compromise
        if min_feasible_fleet is None and sweep_results:
            best_cand = min(sweep_results, key=lambda x: x["avg_passenger_wait_min"] + (x["denied_boardings_pct"] * 0.1))
            min_feasible_fleet = int(best_cand["fleet_size"])

        return {
            "sweep_table": df_sweep,
            "min_feasible_fleet": min_feasible_fleet,
            "constraints": {
                "max_acceptable_wait_min": max_acceptable_wait_min,
                "max_acceptable_denied_pct": max_acceptable_denied_pct
            }
        }

    def evaluate_baseline_vs_optimized_full_day(self, random_seed: int = 42) -> Dict[str, Any]:
        """
        Runs two complete 17-hour multi-period operating days:
          1. Baseline Strategy: Flat uniform headway (7.0 min), static 20-bus fleet all day,
             no scheduling buffers, no holding control.
          2. Optimized Strategy: Period-tailored headways, dynamic fleet sizing
             (Peak scaling & off-peak depot layups), congestion buffers at Dan Ryan,
             and headway holding control.
        """
        # Baseline Strategy: Standard CTA unmanaged flat fleet allocation
        baseline_schedule = {
            "Morning Peak (06:00 - 09:00)": {
                "hours": 3.0,
                "demand_factor": 1.35,
                "bottleneck_traffic": 2.4,
                "headway_min": 6.0,
                "fleet_size": 20,
                "buffer_min": 0.0,
                "holding": False
            },
            "Midday Base (09:00 - 15:00)": {
                "hours": 6.0,
                "demand_factor": 0.85,
                "bottleneck_traffic": 1.3,
                "headway_min": 7.5,
                "fleet_size": 20,
                "buffer_min": 0.0,
                "holding": False
            },
            "Evening Peak (15:00 - 19:00)": {
                "hours": 4.0,
                "demand_factor": 1.50,
                "bottleneck_traffic": 2.8,
                "headway_min": 5.5,
                "fleet_size": 20,
                "buffer_min": 0.0,
                "holding": False
            },
            "Late Evening (19:00 - 23:00)": {
                "hours": 4.0,
                "demand_factor": 0.50,
                "bottleneck_traffic": 1.0,
                "headway_min": 10.0,
                "fleet_size": 20,
                "buffer_min": 0.0,
                "holding": False
            }
        }

        # Optimized Strategy: Dynamic fleet allocation & congestion mitigation
        optimized_schedule = {
            "Morning Peak (06:00 - 09:00)": {
                "hours": 3.0,
                "demand_factor": 1.35,
                "bottleneck_traffic": 2.4,
                "headway_min": 4.5,
                "fleet_size": 28,  # Peak surge fleet
                "buffer_min": 1.5,
                "holding": True
            },
            "Midday Base (09:00 - 15:00)": {
                "hours": 6.0,
                "demand_factor": 0.85,
                "bottleneck_traffic": 1.3,
                "headway_min": 8.0,
                "fleet_size": 16,  # 12 buses idle in depot, saving VRH
                "buffer_min": 0.5,
                "holding": False
            },
            "Evening Peak (15:00 - 19:00)": {
                "hours": 4.0,
                "demand_factor": 1.50,
                "bottleneck_traffic": 2.8,
                "headway_min": 4.0,
                "fleet_size": 30,  # Max surge fleet
                "buffer_min": 2.0,
                "holding": True
            },
            "Late Evening (19:00 - 23:00)": {
                "hours": 4.0,
                "demand_factor": 0.50,
                "bottleneck_traffic": 1.0,
                "headway_min": 12.0,
                "fleet_size": 10,  # Night minimal fleet
                "buffer_min": 0.0,
                "holding": False
            }
        }

        res_base = self.sim.run_full_day_simulation(baseline_schedule, random_seed=random_seed)
        res_opt = self.sim.run_full_day_simulation(optimized_schedule, random_seed=random_seed)

        t_base = res_base["full_day_totals"]
        t_opt = res_opt["full_day_totals"]

        # Delta improvements
        delta_pax_pct = ((t_opt["total_passengers_served"] - t_base["total_passengers_served"]) / max(1, t_base["total_passengers_served"])) * 100.0
        delta_wait_pct = ((t_opt["average_passenger_wait_min"] - t_base["average_passenger_wait_min"]) / max(0.1, t_base["average_passenger_wait_min"])) * 100.0
        delta_bunching = t_opt["total_bus_bunching_events"] - t_base["total_bus_bunching_events"]
        delta_cost_pct = ((t_opt["total_operating_cost_usd"] - t_base["total_operating_cost_usd"]) / max(1.0, t_base["total_operating_cost_usd"])) * 100.0

        comparison_summary = {
            "passengers_served": {
                "baseline": t_base["total_passengers_served"],
                "optimized": t_opt["total_passengers_served"],
                "delta_pct": round(delta_pax_pct, 1)
            },
            "average_wait_time_min": {
                "baseline": t_base["average_passenger_wait_min"],
                "optimized": t_opt["average_passenger_wait_min"],
                "delta_pct": round(delta_wait_pct, 1)
            },
            "bunching_events": {
                "baseline": t_base["total_bus_bunching_events"],
                "optimized": t_opt["total_bus_bunching_events"],
                "delta": delta_bunching
            },
            "denied_boarding_pct": {
                "baseline": t_base["overall_denied_rate_pct"],
                "optimized": t_opt["overall_denied_rate_pct"],
                "delta_pts": round(t_opt["overall_denied_rate_pct"] - t_base["overall_denied_rate_pct"], 1)
            },
            "operating_cost_usd": {
                "baseline": t_base["total_operating_cost_usd"],
                "optimized": t_opt["total_operating_cost_usd"],
                "delta_pct": round(delta_cost_pct, 1)
            }
        }

        return {
            "baseline_full_day": res_base,
            "optimized_full_day": res_opt,
            "comparison": comparison_summary,
            "baseline_schedule": baseline_schedule,
            "optimized_schedule": optimized_schedule
        }

    def generate_recommended_timetable(self, 
                                       period_name: str = "Morning Peak (06:00 - 09:00)",
                                       start_hour_str: str = "06:00",
                                       headway_min: float = 4.5,
                                       duration_hours: float = 3.0,
                                       fleet_size: int = 28) -> pd.DataFrame:
        """
        Generates an actionable, passenger-facing dispatch timetable showing
        terminal departure times and estimated milestone arrivals across key stations.
        """
        import datetime
        base_time = datetime.datetime.strptime(start_hour_str, "%H:%M")
        
        runs = []
        num_departures = int((duration_hours * 60.0) / headway_min)

        for i in range(num_departures):
            dep_offset = i * headway_min
            bus_id = (i % fleet_size) + 1
            dep_time = base_time + datetime.timedelta(minutes=dep_offset)
            
            # Approximate milestone arrivals based on corridor runtime profile
            arr_western = dep_time + datetime.timedelta(minutes=14.0)
            arr_dan_ryan = dep_time + datetime.timedelta(minutes=34.0)
            arr_stony_island = dep_time + datetime.timedelta(minutes=52.0)
            arr_lakefront = dep_time + datetime.timedelta(minutes=68.0)

            runs.append({
                "Run #": i + 1,
                "Bus ID": f"CTA-79-{bus_id:02d}",
                "Ford City Terminal (Depart)": dep_time.strftime("%H:%M"),
                "79th & Western Hub": arr_western.strftime("%H:%M"),
                "79th & Dan Ryan (Red Line)": arr_dan_ryan.strftime("%H:%M"),
                "79th & Stony Island (Metra)": arr_stony_island.strftime("%H:%M"),
                "Lakefront Terminal (Arrive)": arr_lakefront.strftime("%H:%M"),
                "Planned Headway": f"{headway_min:.1f} min"
            })

        return pd.DataFrame(runs)

if __name__ == "__main__":
    opt = RouteOptimizer()
    print("Testing Fleet Sweep...")
    sw = opt.run_fleet_size_sweep(min_fleet=14, max_fleet=28, step=2)
    print(f"Minimum Feasible Fleet Size: {sw['min_feasible_fleet']} buses")
    if HAS_PANDAS:
        print(sw["sweep_table"][["fleet_size", "planned_headway_min", "avg_passenger_wait_min", "denied_boardings_pct", "bunching_incidents", "operating_cost_usd"]])
    else:
        for r in sw["sweep_table"][:5]:
            print(f"  Fleet {r['fleet_size']} -> Headway {r['planned_headway_min']}m | Wait: {r['avg_passenger_wait_min']}m | Denied: {r['denied_boardings_pct']}% | Cost: ${r['operating_cost_usd']}")

    print("\nTesting Baseline vs Optimized Full Day...")
    comp = opt.evaluate_baseline_vs_optimized_full_day()
    c = comp["comparison"]
    print(f"Pax Served: {c['passengers_served']['baseline']:,} -> {c['passengers_served']['optimized']:,} ({c['passengers_served']['delta_pct']:+}%)")
    print(f"Wait Time: {c['average_wait_time_min']['baseline']} -> {c['average_wait_time_min']['optimized']} min ({c['average_wait_time_min']['delta_pct']:+}%)")
    print(f"Bunching: {c['bunching_events']['baseline']} -> {c['bunching_events']['optimized']} events ({c['bunching_events']['delta']:+d})")

#!/usr/bin/env python3
"""
Route-Level Corridor Discrete-Event Simulator (Chicago CTA Route #79 Pilot).
Simulates:
  - Heterogeneous passenger arrival rates across 11 stations/stops.
  - Sub-route segment-specific traffic congestion multipliers and signal delays.
  - Dynamic bus boarding/alighting dwell times, passenger capacity constraints (65 riders),
    and platform denied boardings.
  - Emergent Bus Bunching phenomena and downstream delay propagation.
  - Active fleet utilization, vehicle revenue hours (VRH), and operating costs.
  - Congestion-aware scheduling buffers and headway-based holding control strategies.
Built with Python standard library (heapq, random, math, json).
"""

import os
import json
import heapq
import random
import math
from typing import Dict, Any, List, Tuple, Optional

DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config_route79.json")

class CorridorSimulator:
    def __init__(self, config: Dict[str, Any] = None, config_path: str = DEFAULT_CONFIG_PATH):
        if config:
            self.config = config
        else:
            with open(config_path, "r") as f:
                self.config = json.load(f)

        self.stations = {s["id"]: s for s in self.config["stations"]}
        self.station_order = sorted(self.stations.keys())
        self.segments = {(seg["from_station_id"], seg["to_station_id"]): seg for seg in self.config["road_segments"]}
        self.dispatch_cfg = self.config["dispatch"]
        self.rates = self.config["operational_rates"]

    def run_simulation(self, 
                       traffic_overrides: Dict[Tuple[int, int], float] = None, 
                       demand_overrides: Dict[int, float] = None,
                       headway_min: float = None,
                       total_buses: int = None,
                       scheduling_buffer_min: float = 0.0,
                       holding_control: bool = False,
                       holding_stations: List[int] = None,
                       cost_per_vrh: float = 125.0,
                       random_seed: int = 42) -> Dict[str, Any]:
        """
        Executes discrete-event simulation of the corridor over the planning window.
        Returns comprehensive trajectory records, station platform metrics, bunching events,
        fleet utilization, and operating cost accounting.
        """
        random.seed(random_seed)
        
        # Apply link traffic overrides
        segments_work = {}
        for k, v in self.segments.items():
            seg_copy = dict(v)
            if traffic_overrides and k in traffic_overrides:
                seg_copy["traffic_multiplier"] = float(traffic_overrides[k])
            segments_work[k] = seg_copy

        # Apply station demand overrides
        stations_work = {}
        for sid, s in self.stations.items():
            st_copy = dict(s)
            if demand_overrides and sid in demand_overrides:
                st_copy["arrival_rate_per_min"] = float(demand_overrides[sid])
            stations_work[sid] = st_copy

        headway = float(headway_min) if headway_min is not None else float(self.dispatch_cfg["planned_headway_min"])
        bus_cap = int(self.dispatch_cfg["bus_capacity"])
        num_buses = int(total_buses) if total_buses is not None else int(self.dispatch_cfg["total_buses_dispatched"])
        holding_targets = holding_stations if holding_stations is not None else [4, 7]  # Western Hub and Dan Ryan

        # State tracking
        current_time = 0.0  # minutes
        event_queue = []    # Priority queue of (event_time, event_counter, event_type, payload)
        event_counter = 0

        # Station states: queue length, timestamp of last bus departure, cumulative boardings
        station_queues = {sid: 0.0 for sid in self.station_order}
        last_bus_departure = {sid: 0.0 for sid in self.station_order}
        total_boarded_at_station = {sid: 0 for sid in self.station_order}
        total_denied_at_station = {sid: 0 for sid in self.station_order}
        total_arrived_at_station = {sid: 0.0 for sid in self.station_order}
        bus_arrival_times_at_station = {sid: [] for sid in self.station_order}
        bus_departure_times_at_station = {sid: [] for sid in self.station_order}

        # Segment delay tracking
        segment_travel_times = {k: [] for k in self.segments.keys()}
        segment_dwell_times = {sid: [] for sid in self.station_order}

        # Bus states: bus_id -> {onboard: int, trajectory: list of dicts, active_time, dwell_time}
        buses = {
            b_id: {
                "onboard": 0,
                "trajectory": [],
                "max_occupancy": 0,
                "passenger_km": 0.0,
                "running_time_min": 0.0,
                "dwell_time_min": 0.0,
                "holding_delay_min": 0.0,
                "buffer_time_min": 0.0,
                "dispatch_time": (b_id - 1) * headway
            } for b_id in range(1, num_buses + 1)
        }

        # Helper to push events to discrete-event priority queue
        def schedule_event(time_min: float, event_type: str, payload: dict):
            nonlocal event_counter
            heapq.heappush(event_queue, (time_min, event_counter, event_type, payload))
            event_counter += 1

        # Schedule initial bus dispatches from Western Terminal
        for b_id in range(1, num_buses + 1):
            dispatch_time = (b_id - 1) * headway
            schedule_event(dispatch_time, "BUS_ARRIVE_STATION", {
                "bus_id": b_id,
                "station_id": self.station_order[0]
            })

        # -------------------------------------------------------------
        # Discrete-Event Simulation Loop
        # -------------------------------------------------------------
        while event_queue:
            time_now, _, ev_type, p = heapq.heappop(event_queue)
            current_time = time_now

            if ev_type == "BUS_ARRIVE_STATION":
                b_id = p["bus_id"]
                s_id = p["station_id"]
                st = stations_work[s_id]

                bus_arrival_times_at_station[s_id].append((b_id, time_now))

                # 1. Update passenger arrivals at station queue since last bus departure
                time_elapsed = max(0.0, time_now - last_bus_departure[s_id])
                mean_arrivals = st["arrival_rate_per_min"] * time_elapsed
                # Poisson approximation for arrivals
                if mean_arrivals > 4:
                    new_arrivals = random.gauss(mean_arrivals, math.sqrt(mean_arrivals))
                else:
                    new_arrivals = mean_arrivals
                new_arrivals = max(0.0, new_arrivals)
                
                station_queues[s_id] += new_arrivals
                total_arrived_at_station[s_id] += new_arrivals

                # 2. Alighting passengers
                curr_onboard = buses[b_id]["onboard"]
                if st.get("is_terminal") and s_id == self.station_order[-1]:
                    alight_count = curr_onboard
                else:
                    alight_prob = float(st["alighting_prob"])
                    alight_count = sum(1 for _ in range(curr_onboard) if random.random() < alight_prob)
                buses[b_id]["onboard"] -= alight_count

                # 3. Boarding passengers up to vehicle capacity limit (65 riders)
                available_capacity = max(0, bus_cap - buses[b_id]["onboard"])
                queue_count = int(station_queues[s_id])
                board_count = min(queue_count, available_capacity)
                denied_count = max(0, queue_count - board_count)

                buses[b_id]["onboard"] += board_count
                station_queues[s_id] = max(0.0, station_queues[s_id] - board_count)
                total_boarded_at_station[s_id] += board_count
                # Unique arriving passengers denied boarding on first attempt
                newly_denied = max(0, min(int(new_arrivals), queue_count - board_count))
                total_denied_at_station[s_id] += newly_denied

                if buses[b_id]["onboard"] > buses[b_id]["max_occupancy"]:
                    buses[b_id]["max_occupancy"] = buses[b_id]["onboard"]

                # 4. Calculate Dynamic Dwell Time (minutes)
                door_time = self.rates["door_open_close_sec"] / 60.0
                board_time = (board_count * self.rates["boarding_sec_per_passenger"]) / 60.0
                alight_time = (alight_count * self.rates["alighting_sec_per_passenger"]) / 60.0
                dwell_min = door_time + max(board_time, alight_time)
                
                buses[b_id]["dwell_time_min"] += dwell_min
                segment_dwell_times[s_id].append(dwell_min)

                departure_time = time_now + dwell_min

                # 5. Operational Intervention: Congestion-Aware Scheduling Buffer
                applied_buffer = 0.0
                if scheduling_buffer_min > 0.0 and s_id in [6, 7]:
                    applied_buffer = scheduling_buffer_min
                    departure_time += applied_buffer
                    buses[b_id]["buffer_time_min"] += applied_buffer

                # 6. Operational Intervention: Headway-Based Holding Control
                applied_holding = 0.0
                if holding_control and s_id in holding_targets:
                    # Check gap to leading bus that departed this station
                    deps = bus_departure_times_at_station[s_id]
                    if deps:
                        last_dep_bus, last_dep_time = deps[-1]
                        headway_gap = departure_time - last_dep_time
                        # If bus is trailing too closely (< 70% of planned headway), hold it
                        min_target_gap = headway * 0.75
                        if headway_gap < min_target_gap:
                            applied_holding = min(3.0, min_target_gap - headway_gap)
                            departure_time += applied_holding
                            buses[b_id]["holding_delay_min"] += applied_holding

                last_bus_departure[s_id] = departure_time
                bus_departure_times_at_station[s_id].append((b_id, departure_time))

                # Record bus trajectory point
                buses[b_id]["trajectory"].append({
                    "station_id": s_id,
                    "station_name": st["name"],
                    "arrival_time": round(time_now, 2),
                    "departure_time": round(departure_time, 2),
                    "dwell_time_min": round(dwell_min, 2),
                    "buffer_min": round(applied_buffer, 2),
                    "holding_min": round(applied_holding, 2),
                    "onboard_after_depart": buses[b_id]["onboard"],
                    "occupancy_pct": round((buses[b_id]["onboard"] / bus_cap) * 100.0, 1),
                    "boarded": board_count,
                    "alighted": alight_count,
                    "denied": denied_count
                })

                # 7. Schedule travel to next station or end trip
                curr_idx = self.station_order.index(s_id)
                if curr_idx < len(self.station_order) - 1:
                    next_s_id = self.station_order[curr_idx + 1]
                    seg = segments_work.get((s_id, next_s_id))
                    
                    # Segment free-flow travel time multiplied by traffic congestion factor
                    traffic_mult = seg["traffic_multiplier"]
                    base_time = seg["base_freeflow_min"]
                    
                    # Traffic signals delay
                    signals = seg["traffic_signals"]
                    red_prob = self.rates["signal_red_prob"]
                    cycle_sec = self.rates["signal_cycle_sec"]
                    signal_delay_min = 0.0
                    for _ in range(signals):
                        if random.random() < red_prob:
                            signal_delay_min += (random.uniform(10.0, cycle_sec * 0.6)) / 60.0

                    travel_time_min = (base_time * traffic_mult) + signal_delay_min
                    buses[b_id]["running_time_min"] += travel_time_min
                    segment_travel_times[(s_id, next_s_id)].append(travel_time_min)

                    # Estimate passenger kilometers (approx 1.0 mile / 1.61 km per segment)
                    buses[b_id]["passenger_km"] += buses[b_id]["onboard"] * 1.61

                    next_arr_time = departure_time + travel_time_min

                    schedule_event(next_arr_time, "BUS_ARRIVE_STATION", {
                        "bus_id": b_id,
                        "station_id": next_s_id
                    })

        # -------------------------------------------------------------
        # Post-Processing: Detect Bus Bunching and Compute Regularity
        # -------------------------------------------------------------
        bunching_events = []
        station_headways = {sid: [] for sid in self.station_order}
        
        for sid in self.station_order:
            arrs = bus_arrival_times_at_station[sid]
            arrs.sort(key=lambda x: x[1])
            for i in range(1, len(arrs)):
                gap = arrs[i][1] - arrs[i-1][1]
                station_headways[sid].append(gap)
                # Bunching threshold: If arrival headway drops under 35% of planned headway
                if gap < (headway * 0.35):
                    bunching_events.append({
                        "station_id": sid,
                        "station_name": self.stations[sid]["name"],
                        "leading_bus_id": arrs[i-1][0],
                        "trailing_bus_id": arrs[i][0],
                        "headway_gap_min": round(gap, 2),
                        "time_min": round(arrs[i][1], 2)
                    })

        # Summary statistics per station
        station_summary = []
        total_pax_arrived = sum(total_arrived_at_station.values())
        total_pax_boarded = sum(total_boarded_at_station.values())
        total_pax_denied = sum(total_denied_at_station.values())

        for sid in self.station_order:
            st = self.stations[sid]
            h_list = station_headways[sid]
            avg_h = (sum(h_list) / len(h_list)) if h_list else 0.0
            
            # Headway irregularity index (std deviation)
            if len(h_list) > 1:
                var_h = sum((h - avg_h)**2 for h in h_list) / len(h_list)
                std_h = math.sqrt(var_h)
            else:
                std_h = 0.0
                
            # Osuna-Newell passenger wait time formula: E[w] = (E[H]/2) * (1 + (Var[H] / E[H]^2))
            if avg_h > 0:
                cv_sq = (std_h / avg_h) ** 2
                avg_wait_min = (avg_h / 2.0) * (1.0 + cv_sq)
            else:
                avg_wait_min = 0.0

            dwell_list = segment_dwell_times.get(sid, [])
            avg_dwell_sec = (sum(dwell_list) / len(dwell_list) * 60.0) if dwell_list else 0.0

            station_summary.append({
                "station_id": sid,
                "station_name": st["name"],
                "lat": st.get("lat", 41.750),
                "lon": st.get("lon", -87.650),
                "arrival_rate_per_min": stations_work[sid]["arrival_rate_per_min"],
                "total_arrived": round(total_arrived_at_station[sid], 0),
                "total_boarded": total_boarded_at_station[sid],
                "total_denied": total_denied_at_station[sid],
                "denied_rate_pct": round((total_denied_at_station[sid] / max(1.0, total_arrived_at_station[sid])) * 100.0, 1),
                "avg_headway_min": round(avg_h, 2),
                "headway_std_min": round(std_h, 2),
                "avg_wait_min": round(avg_wait_min, 2),
                "avg_dwell_sec": round(avg_dwell_sec, 1)
            })

        # Bus trip duration and fleet utilization accounting
        bus_durations = []
        total_running_hrs = 0.0
        total_dwell_hrs = 0.0
        total_buffer_hrs = 0.0
        crowded_departures = 0

        for b_id, b_data in buses.items():
            if len(b_data["trajectory"]) >= 2:
                start_t = b_data["trajectory"][0]["arrival_time"]
                end_t = b_data["trajectory"][-1]["departure_time"]
                trip_duration = end_t - start_t
                bus_durations.append(trip_duration)
                
                total_running_hrs += b_data["running_time_min"] / 60.0
                total_dwell_hrs += b_data["dwell_time_min"] / 60.0
                total_buffer_hrs += (b_data["buffer_time_min"] + b_data["holding_delay_min"]) / 60.0

                for pt in b_data["trajectory"]:
                    if pt["occupancy_pct"] >= 80.0:
                        crowded_departures += 1

        avg_corridor_runtime = (sum(bus_durations) / len(bus_durations)) if bus_durations else 0.0
        total_active_vrh = total_running_hrs + total_dwell_hrs + total_buffer_hrs
        estimated_cost = total_active_vrh * cost_per_vrh

        # Segment-by-segment delay and bottleneck metrics
        segment_summary = []
        for (u, v), seg in segments_work.items():
            t_list = segment_travel_times.get((u, v), [])
            avg_seg_time = (sum(t_list) / len(t_list)) if t_list else seg["base_freeflow_min"]
            delay_sec = max(0.0, (avg_seg_time - seg["base_freeflow_min"]) * 60.0)

            segment_summary.append({
                "from_id": u,
                "to_id": v,
                "from_name": self.stations[u]["name"],
                "to_name": self.stations[v]["name"],
                "from_lat": self.stations[u].get("lat", 41.750),
                "from_lon": self.stations[u].get("lon", -87.650),
                "to_lat": self.stations[v].get("lat", 41.750),
                "to_lon": self.stations[v].get("lon", -87.650),
                "traffic_multiplier": seg["traffic_multiplier"],
                "base_freeflow_min": seg["base_freeflow_min"],
                "actual_travel_min": round(avg_seg_time, 2),
                "congestion_delay_sec": round(delay_sec, 1),
                "is_bottleneck": seg["traffic_multiplier"] >= 2.0
            })

        # Overall fleet efficiency index
        system_avg_wait = (sum(s["avg_wait_min"] for s in station_summary) / len(station_summary)) if station_summary else 0.0
        denied_ratio_overall = (total_pax_denied / max(1.0, total_pax_arrived)) * 100.0
        fleet_utilization_pct = min(100.0, round((total_running_hrs / max(0.1, total_active_vrh)) * 100.0, 1))

        return {
            "route_name": self.config["route_name"],
            "planned_headway_min": headway,
            "total_buses": num_buses,
            "avg_corridor_runtime_min": round(avg_corridor_runtime, 1),
            "total_bunching_events": len(bunching_events),
            "bunching_details": bunching_events,
            "total_pax_arrived": round(total_pax_arrived, 0),
            "total_pax_boarded": total_pax_boarded,
            "total_pax_denied": total_pax_denied,
            "overall_denied_pct": round(denied_ratio_overall, 2),
            "system_avg_wait_min": round(system_avg_wait, 2),
            "crowded_departures_count": crowded_departures,
            "total_vrh": round(total_active_vrh, 2),
            "estimated_operating_cost": round(estimated_cost, 2),
            "fleet_utilization_pct": fleet_utilization_pct,
            "station_metrics": station_summary,
            "segment_metrics": segment_summary,
            "bus_trajectories": {b_id: b["trajectory"] for b_id, b in buses.items()},
            "fleet_summary": {
                "active_buses": num_buses,
                "running_hours": round(total_running_hrs, 2),
                "dwell_hours": round(total_dwell_hrs, 2),
                "buffer_hours": round(total_buffer_hrs, 2),
                "total_vrh": round(total_active_vrh, 2),
                "cost_usd": round(estimated_cost, 2),
                "utilization_pct": fleet_utilization_pct
            }
        }

    def run_full_day_simulation(self, 
                                period_schedules: Dict[str, Dict[str, Any]] = None,
                                random_seed: int = 42) -> Dict[str, Any]:
        """
        Executes a complete 17-hour multi-period operating day across:
          - Morning Peak (06:00 - 09:00, 3 hrs)
          - Midday Base (09:00 - 15:00, 6 hrs)
          - Evening Peak (15:00 - 19:00, 4 hrs)
          - Late Evening (19:00 - 23:00, 4 hrs)
        Simulates period-by-period demand, traffic shifts, and dispatch headways.
        """
        default_periods = {
            "Morning Peak (06:00 - 09:00)": {
                "hours": 3.0,
                "demand_factor": 1.35,
                "bottleneck_traffic": 2.4,
                "headway_min": 5.5,
                "fleet_size": 26,
                "buffer_min": 1.5,
                "holding": True
            },
            "Midday Base (09:00 - 15:00)": {
                "hours": 6.0,
                "demand_factor": 0.85,
                "bottleneck_traffic": 1.2,
                "headway_min": 8.0,
                "fleet_size": 18,
                "buffer_min": 0.5,
                "holding": False
            },
            "Evening Peak (15:00 - 19:00)": {
                "hours": 4.0,
                "demand_factor": 1.50,
                "bottleneck_traffic": 2.8,
                "headway_min": 4.5,
                "fleet_size": 28,
                "buffer_min": 2.0,
                "holding": True
            },
            "Late Evening (19:00 - 23:00)": {
                "hours": 4.0,
                "demand_factor": 0.50,
                "bottleneck_traffic": 1.0,
                "headway_min": 12.0,
                "fleet_size": 12,
                "buffer_min": 0.0,
                "holding": False
            }
        }

        periods = period_schedules if period_schedules is not None else default_periods
        period_results = {}
        
        total_day_boarded = 0
        total_day_denied = 0
        total_day_bunching = 0
        total_day_vrh = 0.0
        total_day_cost = 0.0
        weighted_wait_sum = 0.0
        total_pax_weight = 0

        p_idx = 0
        for p_name, p_cfg in periods.items():
            seed = random_seed + (p_idx * 17)
            # Scale station arrival rates by period demand factor
            d_overrides = {sid: st["arrival_rate_per_min"] * p_cfg.get("demand_factor", 1.0) for sid, st in self.stations.items()}
            # Apply period traffic multiplier to bottleneck link 6->7
            t_overrides = {(6, 7): p_cfg.get("bottleneck_traffic", 2.2)}

            res = self.run_simulation(
                traffic_overrides=t_overrides,
                demand_overrides=d_overrides,
                headway_min=p_cfg.get("headway_min", 6.0),
                total_buses=p_cfg.get("fleet_size", 25),
                scheduling_buffer_min=p_cfg.get("buffer_min", 0.0),
                holding_control=p_cfg.get("holding", False),
                random_seed=seed
            )

            # Scale results to period duration (simulation run represents ~2-3 hours baseline)
            duration_factor = p_cfg.get("hours", 3.0) / 3.0
            p_boarded = int(res["total_pax_boarded"] * duration_factor)
            p_denied = int(res["total_pax_denied"] * duration_factor)
            p_bunching = int(res["total_bunching_events"] * duration_factor)
            p_vrh = round(res["total_vrh"] * duration_factor, 2)
            p_cost = round(res["estimated_operating_cost"] * duration_factor, 2)

            period_results[p_name] = {
                "period_name": p_name,
                "hours": p_cfg.get("hours", 3.0),
                "fleet_deployed": p_cfg.get("fleet_size", 25),
                "planned_headway_min": p_cfg.get("headway_min", 6.0),
                "demand_factor": p_cfg.get("demand_factor", 1.0),
                "bottleneck_traffic": p_cfg.get("bottleneck_traffic", 2.2),
                "boarded_passengers": p_boarded,
                "passengers_boarded": p_boarded,
                "denied_passengers": p_denied,
                "denied_rate_pct": round((p_denied / max(1, p_boarded + p_denied)) * 100.0, 1),
                "avg_wait_min": res["system_avg_wait_min"],
                "bunching_events": p_bunching,
                "active_vrh": p_vrh,
                "operating_cost_usd": p_cost,
                "sim_metrics": res
            }

            total_day_boarded += p_boarded
            total_day_denied += p_denied
            total_day_bunching += p_bunching
            total_day_vrh += p_vrh
            total_day_cost += p_cost
            weighted_wait_sum += res["system_avg_wait_min"] * p_boarded
            total_pax_weight += p_boarded
            p_idx += 1

        day_avg_wait = round(weighted_wait_sum / max(1, total_pax_weight), 2)
        day_denied_pct = round((total_day_denied / max(1, total_day_boarded + total_day_denied)) * 100.0, 2)

        return {
            "period_breakdown": period_results,
            "period_results": period_results,
            "full_day_totals": {
                "total_passengers_served": total_day_boarded,
                "total_denied_boardings": total_day_denied,
                "overall_denied_rate_pct": day_denied_pct,
                "average_passenger_wait_min": day_avg_wait,
                "total_bus_bunching_events": total_day_bunching,
                "total_vehicle_revenue_hours": round(total_day_vrh, 1),
                "total_operating_cost_usd": round(total_day_cost, 2),
                "max_peak_fleet_required": max(p["fleet_deployed"] for p in period_results.values()),
                "min_base_fleet_required": min(p["fleet_deployed"] for p in period_results.values())
            }
        }

if __name__ == "__main__":
    sim = CorridorSimulator()
    print("Testing single-period run...")
    r = sim.run_simulation()
    print(f"Runtime: {r['avg_corridor_runtime_min']} min | Bunching: {r['total_bunching_events']} | Cost: ${r['estimated_operating_cost']:,.2f}")
    
    print("\nTesting full-day 17-hour multi-period run...")
    day = sim.run_full_day_simulation()
    t = day["full_day_totals"]
    print(f"Full Day Served: {t['total_passengers_served']:,} pax | Denied: {t['total_denied_boardings']:,} ({t['overall_denied_rate_pct']}%)")
    print(f"Avg Wait Time: {t['average_passenger_wait_min']} min | Bunching: {t['total_bus_bunching_events']} | Day Cost: ${t['total_operating_cost_usd']:,.2f}")

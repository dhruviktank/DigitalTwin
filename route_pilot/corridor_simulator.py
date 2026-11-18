#!/usr/bin/env python3
"""
Route-Level Corridor Discrete-Event Simulator (Chicago CTA Route #79 Pilot).
Simulates:
  - Heterogeneous passenger arrival rates at distinct stations/stops.
  - Sub-route segment-specific traffic congestion multipliers.
  - Traffic signal queue delays.
  - Bus boarding/alighting dwell times, bus capacity constraints, and denied boardings.
  - Emergent Bus Bunching phenomena.
Built with Python standard library (heapq, random, math, json).
"""

import os
import json
import heapq
import random
import math
from typing import Dict, Any, List, Tuple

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
                       random_seed: int = 42) -> Dict[str, Any]:
        """
        Executes discrete-event simulation of the corridor over the planning window.
        Returns detailed trajectory records, station platform metrics, and bunching events.
        """
        random.seed(random_seed)
        
        # Apply overrides
        segments_work = {}
        for k, v in self.segments.items():
            seg_copy = dict(v)
            if traffic_overrides and k in traffic_overrides:
                seg_copy["traffic_multiplier"] = float(traffic_overrides[k])
            segments_work[k] = seg_copy

        stations_work = {}
        for sid, s in self.stations.items():
            st_copy = dict(s)
            if demand_overrides and sid in demand_overrides:
                st_copy["arrival_rate_per_min"] = float(demand_overrides[sid])
            stations_work[sid] = st_copy

        headway = headway_min if headway_min is not None else self.dispatch_cfg["planned_headway_min"]
        bus_cap = self.dispatch_cfg["bus_capacity"]
        num_buses = self.dispatch_cfg["total_buses_dispatched"]

        # State tracking
        current_time = 0.0 # minutes
        event_queue = [] # Priority queue of (event_time, event_counter, event_type, payload)
        event_counter = 0

        # Station states: queue length and timestamp of last bus departure
        station_queues = {sid: 0.0 for sid in self.station_order}
        last_bus_departure = {sid: 0.0 for sid in self.station_order}
        total_boarded_at_station = {sid: 0 for sid in self.station_order}
        total_denied_at_station = {sid: 0 for sid in self.station_order}
        bus_arrival_times_at_station = {sid: [] for sid in self.station_order}

        # Bus states: bus_id -> {onboard: int, trajectory: list of (station_id, arr_time, dep_time)}
        buses = {b_id: {"onboard": 0, "trajectory": []} for b_id in range(1, num_buses + 1)}

        # Helper to push events
        def schedule_event(time_min: float, event_type: str, payload: dict):
            nonlocal event_counter
            heapq.heappush(event_queue, (time_min, event_counter, event_type, payload))
            event_counter += 1

        # Schedule initial bus dispatches from Terminal
        for b_id in range(1, num_buses + 1):
            dispatch_time = (b_id - 1) * headway
            schedule_event(dispatch_time, "BUS_ARRIVE_STATION", {
                "bus_id": b_id,
                "station_id": self.station_order[0]
            })

        # Simulation main loop
        while event_queue:
            time_now, _, ev_type, p = heapq.heappop(event_queue)
            current_time = time_now

            if ev_type == "BUS_ARRIVE_STATION":
                b_id = p["bus_id"]
                s_id = p["station_id"]
                st = stations_work[s_id]

                bus_arrival_times_at_station[s_id].append((b_id, time_now))

                # 1. Update passenger arrivals at station since last bus departed
                time_elapsed = max(0.0, time_now - last_bus_departure[s_id])
                mean_arrivals = st["arrival_rate_per_min"] * time_elapsed
                # Poisson approximation for arrivals
                new_arrivals = random.gauss(mean_arrivals, math.sqrt(max(1.0, mean_arrivals))) if mean_arrivals > 3 else mean_arrivals
                station_queues[s_id] += max(0.0, new_arrivals)

                # 2. Alighting passengers
                curr_onboard = buses[b_id]["onboard"]
                if st["is_terminal"] and s_id == self.station_order[-1]:
                    alight_count = curr_onboard
                else:
                    alight_prob = st["alighting_prob"]
                    alight_count = sum(1 for _ in range(curr_onboard) if random.random() < alight_prob)
                buses[b_id]["onboard"] -= alight_count

                # 3. Boarding passengers
                available_seats = max(0, bus_cap - buses[b_id]["onboard"])
                queue_count = int(station_queues[s_id])
                board_count = min(queue_count, available_seats)
                denied_count = max(0, queue_count - board_count)

                buses[b_id]["onboard"] += board_count
                station_queues[s_id] = max(0.0, station_queues[s_id] - board_count)
                total_boarded_at_station[s_id] += board_count
                total_denied_at_station[s_id] += denied_count

                # 4. Calculate Dwell Time (minutes)
                door_time = self.rates["door_open_close_sec"] / 60.0
                board_time = (board_count * self.rates["boarding_sec_per_passenger"]) / 60.0
                alight_time = (alight_count * self.rates["alighting_sec_per_passenger"]) / 60.0
                dwell_min = door_time + max(board_time, alight_time)
                departure_time = time_now + dwell_min
                last_bus_departure[s_id] = departure_time

                # Record bus trajectory point
                buses[b_id]["trajectory"].append({
                    "station_id": s_id,
                    "station_name": st["name"],
                    "arrival_time": round(time_now, 2),
                    "departure_time": round(departure_time, 2),
                    "onboard_after_depart": buses[b_id]["onboard"],
                    "boarded": board_count,
                    "alighted": alight_count,
                    "denied": denied_count
                })

                # 5. Schedule travel to next station or end trip
                curr_idx = self.station_order.index(s_id)
                if curr_idx < len(self.station_order) - 1:
                    next_s_id = self.station_order[curr_idx + 1]
                    seg = segments_work.get((s_id, next_s_id))
                    
                    # Segment travel time
                    traffic_mult = seg["traffic_multiplier"]
                    base_time = seg["base_freeflow_min"]
                    
                    # Traffic signals delay
                    signals = seg["traffic_signals"]
                    red_prob = self.rates["signal_red_prob"]
                    cycle_sec = self.rates["signal_cycle_sec"]
                    signal_delay_min = 0.0
                    for _ in range(signals):
                        if random.random() < red_prob:
                            # Random delay up to half the cycle length
                            signal_delay_min += (random.uniform(10.0, cycle_sec * 0.6)) / 60.0

                    travel_time_min = (base_time * traffic_mult) + signal_delay_min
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
                # Bunching threshold: If arrival headway drops under 2.2 minutes (when planned is 6 min)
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
        for sid in self.station_order:
            st = self.stations[sid]
            h_list = station_headways[sid]
            avg_h = (sum(h_list) / len(h_list)) if h_list else 0.0
            
            # Standard deviation of headway (Headway Irregularity Index)
            if len(h_list) > 1:
                var_h = sum((h - avg_h)**2 for h in h_list) / len(h_list)
                std_h = math.sqrt(var_h)
            else:
                std_h = 0.0
                
            # Average passenger wait time (Osuna-Newell formula: E[w] = (E[H]/2) * (1 + (Var[H] / E[H]^2)))
            if avg_h > 0:
                cv_sq = (std_h / avg_h) ** 2
                avg_wait_min = (avg_h / 2.0) * (1.0 + cv_sq)
            else:
                avg_wait_min = 0.0

            station_summary.append({
                "station_id": sid,
                "station_name": st["name"],
                "lat": st.get("lat", 41.750),
                "lon": st.get("lon", -87.650),
                "arrival_rate_per_min": stations_work[sid]["arrival_rate_per_min"],
                "total_boarded": total_boarded_at_station[sid],
                "total_denied": total_denied_at_station[sid],
                "avg_headway_min": round(avg_h, 2),
                "headway_std_min": round(std_h, 2),
                "avg_wait_min": round(avg_wait_min, 2)
            })

        # Bus trip duration summary
        bus_durations = []
        for b_id, b_data in buses.items():
            if len(b_data["trajectory"]) >= 2:
                start_t = b_data["trajectory"][0]["arrival_time"]
                end_t = b_data["trajectory"][-1]["departure_time"]
                bus_durations.append(end_t - start_t)

        avg_corridor_runtime = (sum(bus_durations) / len(bus_durations)) if bus_durations else 0.0

        segment_summary = []
        for (u, v), seg in segments_work.items():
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
                "base_freeflow_min": seg["base_freeflow_min"]
            })

        return {
            "route_name": self.config["route_name"],
            "planned_headway_min": headway,
            "total_buses": num_buses,
            "avg_corridor_runtime_min": round(avg_corridor_runtime, 1),
            "total_bunching_events": len(bunching_events),
            "bunching_details": bunching_events,
            "station_metrics": station_summary,
            "segment_metrics": segment_summary,
            "bus_trajectories": {b_id: b["trajectory"] for b_id, b in buses.items()}
        }

if __name__ == "__main__":
    sim = CorridorSimulator()
    print("Running Route 79 Corridor Simulation with Baseline Traffic...")
    res = sim.run_simulation()
    print(f"Simulation completed for {res['route_name']}")
    print(f"Average End-to-End Corridor Runtime: {res['avg_corridor_runtime_min']} minutes")
    print(f"Total Bus Bunching Events Detected: {res['total_bunching_events']}")
    print("\nStation-by-Station Operational Performance:")
    for st in res["station_metrics"]:
        print(f"  [{st['station_id']:2d}] {st['station_name'][:30]:30s} | ArrRate: {st['arrival_rate_per_min']:4.1f}/min | Boarded: {st['total_boarded']:4d} | Denied: {st['total_denied']:3d} | AvgWait: {st['avg_wait_min']:4.1f} min")

    print("\nSimulating Peak Heavy Bottleneck on Dan Ryan Link (traffic_multiplier = 3.5)...")
    res_congested = sim.run_simulation(traffic_overrides={(6, 7): 3.5})
    print(f"Congested Corridor Runtime: {res_congested['avg_corridor_runtime_min']} minutes")
    print(f"Bunching Events Spike: {res_congested['total_bunching_events']} events!")


#!/usr/bin/env python3
"""
System Dynamics Model for Urban Bus Transit Digital Twin (Chicago CTA Case)
Implements 4 coupled subsystems:
  1. Passenger Subsystem (Stocks: regular_passengers, Flows: acquisition, churn)
  2. Fleet Subsystem (Stocks: buses_in_service, buses_maintenance, buses_on_order)
  3. Service Quality Subsystem (Smooth delay: perceived_satisfaction, Headway, Crowding)
  4. Finance Subsystem (Stock: financial_reserve, Flows: farebox_revenue, opex, capex, subsidy)

Coupled through 5 primary causal feedback loops:
  - R1: Word-of-Mouth Growth (Satisfaction -> Referral -> Ridership)
  - R2: Revenue-Reinvestment Virtuous Cycle (Ridership -> Fares -> Capital -> Fleet -> Quality)
  - B1: Crowding Balancing Loop (Ridership -> Load Factor -> Discomfort -> Churn)
  - B2: Fleet Wear & Maintenance (Service Fleet -> Breakdowns -> Depot Backlog -> Out of Service)
  - B3: Operating Cost Financial Limit (Fleet/VRH -> Opex Outflow -> Reserve Depletion -> Capital Cap)

Features rigorous Euler numerical integration (dt = 0.25 mo), extreme-condition safeguards,
and comprehensive transit operational KPI accounting across every simulated time step.
"""

import math
from typing import Dict, Any, List, Optional

class CTABusTransitModel:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.dt = float(config.get("simulation", {}).get("dt", 0.25))  # 0.25 month (approx 1 week)
        self.saveper = float(config.get("simulation", {}).get("saveper", 1.0))
        self.params = dict(config.get("parameters", {}))
        self.init_state = dict(config.get("initial_conditions", {}))
        
        self.reset()
        
    def reset(self):
        """Initialize all stocks and state variables to initial conditions."""
        self.time = 0.0  # months from start
        self.step_count = 0
        
        # Core Stocks (6 physical and perceptual state variables)
        self.regular_passengers = float(self.init_state.get("regular_passengers", 20556420.0))
        self.buses_in_service = float(self.init_state.get("buses_in_service", 1533.0))
        self.buses_under_maintenance = float(self.init_state.get("buses_under_maintenance", 250.0))
        self.buses_on_order = float(self.init_state.get("buses_on_order", 100.0))
        self.financial_reserve = float(self.init_state.get("financial_reserve", 50000000.0))
        self.perceived_satisfaction = float(self.init_state.get("perceived_satisfaction", 0.75))
        
        # History log for output recording
        self.history: List[Dict[str, float]] = []
        
        # Record initial condition (t=0.0) with fully computed auxiliaries
        init_aux = self._compute_auxiliaries(external_demand_mult=1.0)
        self._record_state(**init_aux)

    def update_parameters(self, overrides: Dict[str, Any]):
        """Update model parameters dynamically (used by twin calibration & scenario engine)."""
        for k, v in overrides.items():
            if k in self.params:
                self.params[k] = float(v)

    def set_stock(self, stock_name: str, value: float):
        """Twin sync hook: directly align model stock to observed sensor/NTD ground truth."""
        if hasattr(self, stock_name):
            setattr(self, stock_name, max(0.0, float(value)))

    def _compute_auxiliaries(self, external_demand_mult: float = 1.0) -> Dict[str, float]:
        """
        Calculates all intermediate rates, auxiliary indicators, and financial flows
        at the current state without advancing time.
        """
        p = self.params
        active_buses = max(0.0, self.buses_in_service)
        maint_buses = max(0.0, self.buses_under_maintenance)
        total_fleet = active_buses + maint_buses

        # 1. Fleet & Capacity Auxiliaries
        hours_per_bus = p.get("monthly_revenue_hours_per_bus", 312.3)
        monthly_vrh = active_buses * hours_per_bus
        
        # Benchmark network density determines average headway (nominal: 12 min at 1,533 buses)
        nominal_buses = 1533.0
        nominal_headway = 12.0
        headway_minutes = nominal_headway * (nominal_buses / max(active_buses, 10.0))
        headway_minutes = min(60.0, max(2.5, headway_minutes))
        avg_wait_time_min = headway_minutes * 0.5  # Standard random arrival wait formula
        
        # Total monthly passenger capacity offered
        bus_cap = p.get("average_bus_capacity", 65.0)
        trips_per_bus_per_month = hours_per_bus / 1.5  # ~1.5 hours per one-way route cycle
        total_monthly_capacity = active_buses * trips_per_bus_per_month * bus_cap

        # 2. Service Quality & Crowding Auxiliaries
        actual_demand = max(0.0, self.regular_passengers * external_demand_mult)
        load_factor = actual_demand / max(total_monthly_capacity, 1000.0)
        
        crowding_thresh = p.get("crowding_threshold", 0.80)
        if load_factor > crowding_thresh:
            crowding_penalty = min(0.60, (load_factor - crowding_thresh) * 1.5)
        else:
            crowding_penalty = 0.0
            
        frequency_score = max(0.2, min(1.0, 1.2 - (headway_minutes / 25.0)))
        target_satisfaction = max(0.05, min(1.0, frequency_score - crowding_penalty))
        
        tau_s = max(0.5, p.get("satisfaction_adj_time", 3.0))
        d_satisfaction = (target_satisfaction - self.perceived_satisfaction) / tau_s

        # 3. Passenger Flows
        g_w = p.get("word_of_mouth_gain", 0.045)
        satisfaction_factor = (self.perceived_satisfaction / 0.75) ** p.get("service_elasticity", 0.5)
        
        fare = p.get("fare_per_trip", 2.25)
        base_fare = 2.25
        relative_fare = max(0.05, fare / base_fare)
        fare_factor = relative_fare ** p.get("fare_elasticity", -0.40)
        
        passenger_acquisition_rate = self.regular_passengers * g_w * satisfaction_factor * fare_factor
        
        base_churn = p.get("passenger_churn_base", 0.045)
        dissatisfaction = max(0.0, 1.0 - self.perceived_satisfaction)
        effective_churn_rate = base_churn * (1.0 + (dissatisfaction * 1.8))
        passenger_loss_rate = self.regular_passengers * effective_churn_rate

        # 4. Fleet Flows
        b_r = p.get("breakdown_rate", 0.035)
        bus_breakdown_flow = active_buses * b_r
        
        tau_r = max(0.2, p.get("repair_delay", 1.0))
        bus_repair_flow = maint_buses / tau_r
        
        tau_p = max(2.0, p.get("procurement_delay", 15.0))
        bus_delivery_flow = self.buses_on_order / tau_p
        
        reserve_cushion = 30000000.0  # $30M baseline operating buffer
        cost_per_bus = 600000.0        # $600k capital replacement cost per modern clean-diesel/electric bus
        investable_funds = max(0.0, self.financial_reserve - reserve_cushion)
        reinvest_share = p.get("reinvestment_fraction", 0.20)
        bus_ordering_rate = (investable_funds * reinvest_share) / (cost_per_bus * 12.0)

        # 5. Financial Flows
        monthly_fare_revenue = actual_demand * fare
        operational_subsidy = p.get("operational_subsidy_per_month", 25000000.0)  # Historical RTA sales tax assistance
        total_inflow = monthly_fare_revenue + operational_subsidy
        
        c_h = p.get("operating_cost_per_vrh", 125.0)
        monthly_vehicle_opex = monthly_vrh * c_h
        depot_overhead_cost = maint_buses * 3500.0  # $3.5k depot maintenance bay cost per vehicle/month
        total_opex = monthly_vehicle_opex + depot_overhead_cost
        
        monthly_capex = bus_ordering_rate * cost_per_bus
        net_financial_flow = total_inflow - total_opex - monthly_capex
        cost_recovery_ratio = monthly_fare_revenue / max(1.0, total_opex)

        # Operational Ratios
        fleet_availability_ratio = active_buses / max(1.0, total_fleet)
        depot_spare_ratio = maint_buses / max(1.0, active_buses)

        return {
            "monthly_vrh": round(monthly_vrh, 1),
            "headway_minutes": round(headway_minutes, 2),
            "waiting_time_min": round(avg_wait_time_min, 2),
            "load_factor": round(load_factor, 3),
            "monthly_capacity": round(total_monthly_capacity, 0),
            "target_satisfaction": round(target_satisfaction, 3),
            "d_satisfaction": d_satisfaction,
            "passenger_acquisition_rate": round(passenger_acquisition_rate, 1),
            "passenger_loss_rate": round(passenger_loss_rate, 1),
            "bus_breakdown_flow": round(bus_breakdown_flow, 2),
            "bus_repair_flow": round(bus_repair_flow, 2),
            "bus_delivery_flow": round(bus_delivery_flow, 2),
            "bus_ordering_rate": round(bus_ordering_rate, 2),
            "monthly_fare_revenue": round(monthly_fare_revenue, 1),
            "operational_subsidy": round(operational_subsidy, 1),
            "total_inflow": round(total_inflow, 1),
            "monthly_vehicle_opex": round(monthly_vehicle_opex, 1),
            "total_opex": round(total_opex, 1),
            "monthly_capex": round(monthly_capex, 1),
            "net_financial_flow": round(net_financial_flow, 1),
            "cost_recovery_ratio": round(cost_recovery_ratio, 3),
            "fleet_availability_ratio": round(fleet_availability_ratio, 3),
            "depot_spare_ratio": round(depot_spare_ratio, 3)
        }

    def step(self, external_demand_mult: float = 1.0):
        """Execute one Euler numerical integration step (dt = 0.25 month)."""
        dt = self.dt
        aux = self._compute_auxiliaries(external_demand_mult=external_demand_mult)

        # Integration: dStock/dt = Inflows - Outflows
        # Passenger Stock
        dP = (aux["passenger_acquisition_rate"] - aux["passenger_loss_rate"]) * dt
        self.regular_passengers = max(0.0, self.regular_passengers + dP)

        # Fleet Stocks (Conserved physical vehicle system)
        dB = (aux["bus_repair_flow"] + aux["bus_delivery_flow"] - aux["bus_breakdown_flow"]) * dt
        self.buses_in_service = max(0.0, self.buses_in_service + dB)

        dM = (aux["bus_breakdown_flow"] - aux["bus_repair_flow"]) * dt
        self.buses_under_maintenance = max(0.0, self.buses_under_maintenance + dM)

        dO = (aux["bus_ordering_rate"] - aux["bus_delivery_flow"]) * dt
        self.buses_on_order = max(0.0, self.buses_on_order + dO)

        # Financial Reserve Stock
        dFR = aux["net_financial_flow"] * dt
        self.financial_reserve = self.financial_reserve + dFR

        # Perceived Satisfaction Stock (Continuous First-Order Information Delay)
        dS = aux["d_satisfaction"] * dt
        self.perceived_satisfaction = max(0.0, min(1.0, self.perceived_satisfaction + dS))

        self.time += dt
        self.step_count += 1

        # Check if output recording step reached (SAVEPER = 1.0 month)
        if abs(round(self.time / self.saveper) * self.saveper - self.time) < (dt * 0.5):
            current_aux = self._compute_auxiliaries(external_demand_mult=external_demand_mult)
            self._record_state(**current_aux)

    def _record_state(self, **auxiliaries):
        """Append state snapshot to history."""
        snapshot = {
            "month": round(self.time, 2),
            "regular_passengers": round(self.regular_passengers, 1),
            "buses_in_service": round(self.buses_in_service, 1),
            "buses_under_maintenance": round(self.buses_under_maintenance, 1),
            "buses_on_order": round(self.buses_on_order, 1),
            "financial_reserve": round(self.financial_reserve, 1),
            "perceived_satisfaction": round(self.perceived_satisfaction, 4),
            "total_fleet": round(self.buses_in_service + self.buses_under_maintenance, 1),
        }
        snapshot.update(auxiliaries)
        self.history.append(snapshot)

    def run_simulation(self, total_months: int, demand_series: Optional[List[float]] = None) -> List[Dict[str, float]]:
        """Run continuous open-loop simulation over designated horizon."""
        steps = int(total_months / self.dt)
        for s in range(steps):
            current_month_idx = int(self.time)
            ext_mult = 1.0
            if demand_series and current_month_idx < len(demand_series):
                ext_mult = demand_series[current_month_idx]
            self.step(external_demand_mult=ext_mult)
        return self.history

    def run_extreme_condition_tests(self) -> Dict[str, bool]:
        """Verify model stability, physical conservation, and non-negativity under extreme conditions."""
        results = {}
        
        # Test 1: Zero Fleet Test (Bus service collapse)
        m_zero = CTABusTransitModel(self.config)
        m_zero.buses_in_service = 0.0
        m_zero.step()
        results["zero_fleet_non_negative"] = (
            m_zero.regular_passengers >= 0 and m_zero.buses_in_service >= 0
        )
        
        # Test 2: Huge Demand Spike Test (1 Billion passengers)
        m_huge = CTABusTransitModel(self.config)
        m_huge.regular_passengers = 1e9
        m_huge.step()
        results["huge_demand_stability"] = (
            not math.isnan(m_huge.regular_passengers) and 0.0 <= m_huge.perceived_satisfaction <= 1.0
        )
        
        # Test 3: Zero Revenue / Subsidy Exhaustion Test
        m_zero_rev = CTABusTransitModel(self.config)
        m_zero_rev.params["fare_per_trip"] = 0.0
        m_zero_rev.params["operational_subsidy_per_month"] = 0.0
        m_zero_rev.financial_reserve = 0.0
        m_zero_rev.step()
        results["zero_revenue_bounds"] = not math.isnan(m_zero_rev.financial_reserve)

        # Test 4: Fleet Conservation Test (Orders -> Deliveries -> Fleet)
        m_cons = CTABusTransitModel(self.config)
        init_total = m_cons.buses_in_service + m_cons.buses_under_maintenance + m_cons.buses_on_order
        # Freeze new orders and run 1 step
        m_cons.params["reinvestment_fraction"] = 0.0
        m_cons.step()
        final_total = m_cons.buses_in_service + m_cons.buses_under_maintenance + m_cons.buses_on_order
        # Change in total should equal zero when orders=0 and no scrapping
        results["fleet_conservation_check"] = abs(final_total - init_total) < 0.1
        
        return results

if __name__ == "__main__":
    import os
    config = {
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
    
    model = CTABusTransitModel(config)
    print("Running System Dynamics Extreme Condition Tests...")
    test_results = model.run_extreme_condition_tests()
    for tname, passed in test_results.items():
        print(f"  {tname:30s}: {'PASS' if passed else 'FAIL'}")
        
    print("\nRunning 12-Month Test Simulation...")
    results = model.run_simulation(total_months=12)
    print(f"Simulation completed with {len(results)} snapshots.")
    print(f"Month 0 Ridership: {results[0]['regular_passengers']:,.0f} | Headway: {results[0]['headway_minutes']} min | Recovery: {results[0]['cost_recovery_ratio']*100:.1f}%")
    print(f"Month 12 Ridership: {results[-1]['regular_passengers']:,.0f} | Headway: {results[-1]['headway_minutes']} min | Recovery: {results[-1]['cost_recovery_ratio']*100:.1f}%")

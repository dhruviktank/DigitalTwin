#!/usr/bin/env python3
"""
System Dynamics Model for Urban Bus Transit Digital Twin (Chicago CTA Case)
Implements 4 coupled subsystems:
  1. Passenger Subsystem (Stocks: regular_passengers, Flows: acquisition, churn)
  2. Fleet Subsystem (Stocks: buses_in_service, buses_maintenance, buses_on_order)
  3. Service Quality Subsystem (Smooth delay: perceived_satisfaction, Headway, Crowding)
  4. Finance Subsystem (Stock: financial_reserve, Flows: farebox_revenue, opex, capex)

Coupled through 5 primary causal feedback loops:
  - R1: Word-of-Mouth Growth (Satisfaction -> Referral -> Ridership)
  - R2: Revenue-Reinvestment Virtuous Cycle (Ridership -> Fares -> Capital -> Fleet -> Quality)
  - B1: Crowding Balancing Loop (Ridership -> Load Factor -> Discomfort -> Churn)
  - B2: Fleet Wear & Maintenance (Service Fleet -> Breakdowns -> Depot Backlog -> Out of Service)
  - B3: Operating Cost Financial Limit (Fleet/VRH -> Opex Outflow -> Reserve Depletion -> Capital Cap)
"""

import math
from typing import Dict, Any, List

class CTABusTransitModel:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.dt = config.get("simulation", {}).get("dt", 0.25) # 0.25 month (approx 1 week)
        self.saveper = config.get("simulation", {}).get("saveper", 1.0)
        self.params = dict(config.get("parameters", {}))
        self.init_state = dict(config.get("initial_conditions", {}))
        
        self.reset()
        
    def reset(self):
        """Initialize all stocks and state variables."""
        self.time = 0.0 # months from start
        self.step_count = 0
        
        # Core Stocks (6 stocks total)
        self.regular_passengers = float(self.init_state.get("regular_passengers", 20556420.0))
        self.buses_in_service = float(self.init_state.get("buses_in_service", 1533.0))
        self.buses_under_maintenance = float(self.init_state.get("buses_under_maintenance", 250.0))
        self.buses_on_order = float(self.init_state.get("buses_on_order", 100.0))
        self.financial_reserve = float(self.init_state.get("financial_reserve", 50000000.0))
        self.perceived_satisfaction = float(self.init_state.get("perceived_satisfaction", 0.75))
        
        # History log for output recording
        self.history: List[Dict[str, float]] = []
        self._record_state()

    def update_parameters(self, overrides: Dict[str, Any]):
        """Update model parameters dynamically (used by twin calibration & scenario engine)."""
        for k, v in overrides.items():
            if k in self.params:
                self.params[k] = float(v)

    def set_stock(self, stock_name: str, value: float):
        """Twin sync hook: directly align model stock to observed sensor/NTD data."""
        if hasattr(self, stock_name):
            setattr(self, stock_name, max(0.0, float(value)))

    def step(self, external_demand_mult: float = 1.0):
        """Execute one Euler numerical integration step (dt)."""
        dt = self.dt
        p = self.params

        # ---------------------------------------------------------
        # 1. FLEET & CAPACITY AUXILIARIES
        # ---------------------------------------------------------
        # Active in-service fleet
        active_buses = max(0.0, self.buses_in_service)
        
        # Monthly vehicle revenue hours (VRH) generated
        monthly_vrh = active_buses * p.get("monthly_revenue_hours_per_bus", 312.3)
        
        # Headway and capacity
        # Benchmark network route miles / bus density determines average headway
        # More buses in service -> lower headway -> higher frequency
        nominal_buses = 1533.0
        nominal_headway = 12.0 # minutes nominal headway
        headway_minutes = nominal_headway * (nominal_buses / max(active_buses, 10.0))
        headway_minutes = min(60.0, max(3.0, headway_minutes))
        
        # Total monthly passenger capacity offered
        bus_cap = p.get("average_bus_capacity", 65.0)
        trips_per_bus_per_month = (p.get("monthly_revenue_hours_per_bus", 312.3) / 1.5) # approx 1.5 hrs per route run
        total_monthly_capacity = active_buses * trips_per_bus_per_month * bus_cap

        # ---------------------------------------------------------
        # 2. SERVICE QUALITY & PASSENGER SATISFACTION
        # ---------------------------------------------------------
        # Load factor (crowding)
        actual_demand = max(0.0, self.regular_passengers * external_demand_mult)
        load_factor = (actual_demand / max(total_monthly_capacity, 1000.0))
        
        # Crowding discomfort penalty (B1 loop)
        crowding_thresh = p.get("crowding_threshold", 0.80)
        if load_factor > crowding_thresh:
            crowding_penalty = min(0.60, (load_factor - crowding_thresh) * 1.5)
        else:
            crowding_penalty = 0.0
            
        # Frequency satisfaction reward (Headway sensitivity)
        # Optimal headway is 6-10 min; long headways > 20 min degrade satisfaction
        frequency_score = max(0.2, min(1.0, 1.2 - (headway_minutes / 25.0)))
        
        # Target instantaneous satisfaction (0.0 to 1.0)
        target_satisfaction = max(0.05, min(1.0, frequency_score - crowding_penalty))
        
        # Perceived satisfaction adjustment flow (Smooth delay tau_s)
        tau_s = max(0.5, p.get("satisfaction_adj_time", 3.0))
        d_satisfaction = (target_satisfaction - self.perceived_satisfaction) / tau_s

        # ---------------------------------------------------------
        # 3. PASSENGER FLOWS (R1 Word-of-Mouth & Churn)
        # ---------------------------------------------------------
        # Acquisition: Referral by existing satisfied riders + baseline market demand
        g_w = p.get("word_of_mouth_gain", 0.045)
        satisfaction_factor = (self.perceived_satisfaction / 0.75) ** p.get("service_elasticity", 0.5)
        
        # Price elasticity effect (safeguarded against zero fare)
        fare = p.get("fare_per_trip", 2.25)
        base_fare = 2.25
        relative_fare = max(0.05, fare / base_fare)
        fare_factor = relative_fare ** p.get("fare_elasticity", -0.40)
        
        passenger_acquisition_rate = (self.regular_passengers * g_w * satisfaction_factor * fare_factor)
        
        # Loss / Attrition rate
        base_churn = p.get("passenger_churn_base", 0.05)
        # Dissatisfaction increases churn exponentially
        dissatisfaction = max(0.0, 1.0 - self.perceived_satisfaction)
        effective_churn_rate = base_churn * (1.0 + (dissatisfaction * 1.8))
        passenger_loss_rate = self.regular_passengers * effective_churn_rate

        # ---------------------------------------------------------
        # 4. FLEET FLOWS (Breakdowns, Repairs, Deliveries, Orders)
        # ---------------------------------------------------------
        # Breakdown rate (B2 loop)
        b_r = p.get("breakdown_rate", 0.040)
        bus_breakdown_flow = active_buses * b_r
        
        # Repair completion rate
        tau_r = max(0.2, p.get("repair_delay", 1.0))
        bus_repair_flow = self.buses_under_maintenance / tau_r
        
        # Delivery of newly ordered buses
        tau_p = max(2.0, p.get("procurement_delay", 15.0))
        bus_delivery_flow = self.buses_on_order / tau_p
        
        # Capital ordering rate (R2 loop): Driven by financial reserve & reinvestment fraction
        reserve_cushion = 30000000.0 # $30M baseline operating buffer
        cost_per_bus = 600000.0 # $600k modern transit bus
        investable_funds = max(0.0, self.financial_reserve - reserve_cushion)
        reinvest_share = p.get("reinvestment_fraction", 0.20)
        bus_ordering_rate = (investable_funds * reinvest_share) / (cost_per_bus * 12.0) # monthly order pace

        # ---------------------------------------------------------
        # 5. FINANCIAL FLOWS (Revenue, Opex, Capex)
        # ---------------------------------------------------------
        # Farebox revenue
        monthly_fare_revenue = actual_demand * fare
        subsidy = p.get("operational_subsidy_per_month", 0.0)
        total_inflow = monthly_fare_revenue + subsidy
        
        # Operating costs (B3 loop): Cost per vehicle revenue hour * hours operated
        c_h = p.get("operating_cost_per_vrh", 125.0)
        monthly_opex = monthly_vrh * c_h
        
        # Maintenance overhead per bus under repair
        depot_cost = self.buses_under_maintenance * 3500.0 # $3.5k depot cost per bus/month
        total_opex = monthly_opex + depot_cost
        
        # Capital expenditure for new buses
        monthly_capex = bus_ordering_rate * cost_per_bus
        net_financial_flow = total_inflow - total_opex - monthly_capex

        # ---------------------------------------------------------
        # 6. EULER INTEGRATION & NON-NEGATIVITY CONSTRAINTS
        # ---------------------------------------------------------
        self.regular_passengers = max(0.0, self.regular_passengers + (passenger_acquisition_rate - passenger_loss_rate) * dt)
        
        d_service_fleet = (bus_repair_flow + bus_delivery_flow - bus_breakdown_flow) * dt
        self.buses_in_service = max(0.0, self.buses_in_service + d_service_fleet)
        
        d_maintenance_fleet = (bus_breakdown_flow - bus_repair_flow) * dt
        self.buses_under_maintenance = max(0.0, self.buses_under_maintenance + d_maintenance_fleet)
        
        d_orders = (bus_ordering_rate - bus_delivery_flow) * dt
        self.buses_on_order = max(0.0, self.buses_on_order + d_orders)
        
        self.financial_reserve = self.financial_reserve + net_financial_flow * dt
        self.perceived_satisfaction = max(0.0, min(1.0, self.perceived_satisfaction + d_satisfaction * dt))

        self.time += dt
        self.step_count += 1

        # Check if output recording step reached
        if abs(round(self.time / self.saveper) * self.saveper - self.time) < (dt * 0.5):
            self._record_state(
                monthly_vrh=monthly_vrh,
                headway_minutes=headway_minutes,
                load_factor=load_factor,
                monthly_fare_revenue=monthly_fare_revenue,
                total_opex=total_opex,
                net_financial_flow=net_financial_flow
            )

    def _record_state(self, **auxiliaries):
        """Append state snapshot to history."""
        snapshot = {
            "month": round(self.time, 2),
            "regular_passengers": self.regular_passengers,
            "buses_in_service": self.buses_in_service,
            "buses_under_maintenance": self.buses_under_maintenance,
            "buses_on_order": self.buses_on_order,
            "financial_reserve": self.financial_reserve,
            "perceived_satisfaction": self.perceived_satisfaction,
            "total_fleet": self.buses_in_service + self.buses_under_maintenance,
        }
        snapshot.update(auxiliaries)
        self.history.append(snapshot)

    def run_simulation(self, total_months: int, demand_series: List[float] = None) -> List[Dict[str, float]]:
        """Run full simulation over designated horizon."""
        steps = int(total_months / self.dt)
        for s in range(steps):
            current_month_idx = int(self.time)
            ext_mult = 1.0
            if demand_series and current_month_idx < len(demand_series):
                ext_mult = demand_series[current_month_idx]
            self.step(external_demand_mult=ext_mult)
        return self.history

    def run_extreme_condition_tests(self) -> Dict[str, bool]:
        """Verify model stability and non-negativity under extreme conditions."""
        results = {}
        
        # Test 1: Zero Fleet Test
        m_zero = CTABusTransitModel(self.config)
        m_zero.buses_in_service = 0.0
        m_zero.step()
        results["zero_fleet_non_negative"] = (
            m_zero.regular_passengers >= 0 and m_zero.buses_in_service >= 0
        )
        
        # Test 2: Huge Demand Spike Test
        m_huge = CTABusTransitModel(self.config)
        m_huge.regular_passengers = 1e9
        m_huge.step()
        results["huge_demand_stability"] = (
            not math.isnan(m_huge.regular_passengers) and 0 <= m_huge.perceived_satisfaction <= 1.0
        )
        
        # Test 3: Zero Revenue / Subsidy Exhaustion Test
        m_zero_rev = CTABusTransitModel(self.config)
        m_zero_rev.params["fare_per_trip"] = 0.0
        m_zero_rev.financial_reserve = 0.0
        m_zero_rev.step()
        results["zero_revenue_bounds"] = not math.isnan(m_zero_rev.financial_reserve)
        
        return results

if __name__ == "__main__":
    import os
    try:
        import yaml
        with open(os.path.join(os.path.dirname(__file__), "..", "configs", "baseline.yaml")) as f:
            config = yaml.safe_load(f)
    except Exception:
        # Standard library fallback config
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
                "procurement_delay": 15.0,
                "repair_delay": 1.0,
                "satisfaction_adj_time": 3.0,
                "word_of_mouth_gain": 0.045,
                "passenger_churn_base": 0.05,
                "breakdown_rate": 0.040,
                "crowding_threshold": 0.80,
                "reinvestment_fraction": 0.20
            }
        }
    
    model = CTABusTransitModel(config)
    print("Running Extreme Condition Tests...")
    test_results = model.run_extreme_condition_tests()
    for tname, passed in test_results.items():
        print(f"  {tname}: {'PASS' if passed else 'FAIL'}")
        
    print("\nRunning 12-month test simulation...")
    results = model.run_simulation(total_months=12)
    print(f"Simulation completed with {len(results)} recorded points.")
    print("Initial Month Snapshot:", results[0])
    print("Month 12 Snapshot:", results[-1])

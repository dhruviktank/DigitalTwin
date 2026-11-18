# Transit Digital Twin: Complete Variable Dictionary & Units

This document establishes the official variable list, unit standards, and subsystem classification for the Chicago Transit Authority (CTA) Bus Transit System Dynamics Digital Twin model.

---

## 1. System-Level Settings & Time Variables

| Variable Symbol | Variable Name | Role | Unit | Base Value / Range | Definition / Equation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $t$ | Simulation Time | Independent | month | $[0, 153]$ | Simulation clock since January 2014 |
| $dt$ | Integration Time Step | Parameter | month | $0.25$ | Euler integration interval ($\approx 1$ week) |
| $SAVEPER$ | Output Record Interval | Parameter | month | $1.0$ | Sampling period for time series logging |

---

## 2. Subsystem 1: Passenger Dynamics

| Variable Symbol | Variable Name | Role | Unit | Base Value | Equation / Formula | Feedback Loops |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| $P$ | Regular Passengers (Monthly UPT) | **Stock** | trips/month | $20,556,420$ | $\frac{dP}{dt} = AR - LR$ | R1, R2, B1 |
| $AR$ | Passenger Acquisition Rate | Flow | trips/month$^2$ | $\approx 925,000$ | $P \cdot g_w \cdot \left(\frac{S}{S_0}\right)^{e_s} \cdot \left(\frac{f}{f_0}\right)^{e_f}$ | R1, R2 |
| $LR$ | Passenger Loss / Churn Rate | Flow | trips/month$^2$ | $\approx 925,000$ | $P \cdot \text{churn\_base} \cdot [1 + 1.8(1 - S)]$ | B1 |
| $g_w$ | Word-of-Mouth Referral Gain | Parameter | $1/\text{month}$ | $0.053$ | Calibrated from pre-COVID stable baseline | R1 |
| $e_s$ | Service Elasticity of Demand | Parameter | dimensionless | $0.50$ | Literature benchmark (Simpson-Curtin rule) | R2 |
| $e_f$ | Short-Run Fare Elasticity | Parameter | dimensionless | $-0.40$ | Literature standard (APTA / TRB) | Policy |
| $\text{churn\_base}$ | Natural Baseline Churn Rate | Parameter | $1/\text{month}$ | $0.045$ | Calibrated monthly baseline rider turnover | B1 |

---

## 3. Subsystem 2: Fleet Dynamics

| Variable Symbol | Variable Name | Role | Unit | Base Value | Equation / Formula | Feedback Loops |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| $B$ | Buses in Service (VOMS) | **Stock** | buses | $1,533$ | $\frac{dB}{dt} = RR + DR - BR$ | R2, B2, B3 |
| $M$ | Buses Under Maintenance | **Stock** | buses | $250$ | $\frac{dM}{dt} = BR - RR$ | B2 |
| $O$ | Buses on Order (Procurement) | **Stock** | buses | $100$ | $\frac{dO}{dt} = OR - DR$ | R2 |
| $BR$ | Bus Breakdown Rate | Flow | buses/month | $\approx 54$ | $B \cdot b_r$ | B2 |
| $RR$ | Maintenance Repair Rate | Flow | buses/month | $\approx 54$ | $M / \tau_r$ | B2 |
| $OR$ | Bus Ordering Rate | Flow | buses/month | $\approx 6.7$ | $(\text{Funds} \cdot \alpha) / (\text{Cost}_{\text{bus}} \cdot 12)$ | R2 |
| $DR$ | Bus Delivery Rate | Flow | buses/month | $\approx 6.7$ | $O / \tau_p$ | R2 |
| $b_r$ | Fleet Breakdown Probability | Parameter | $1/\text{month}$ | $0.035$ | Empirical failure rate per active bus-month | B2 |
| $\tau_r$ | Depot Repair Delay | Parameter | month | $1.0$ | Turnaround time for maintenance overhaul | B2 |
| $\tau_p$ | Procurement Delivery Delay | Parameter | month | $15.0$ | Capital order lead time for new buses | R2 |

---

## 4. Subsystem 3: Service Quality & Headway

| Variable Symbol | Variable Name | Role | Unit | Base Value | Equation / Formula | Feedback Loops |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| $S$ | Perceived Passenger Satisfaction | **Stock** | dimensionless $[0,1]$ | $0.75$ | $\frac{dS}{dt} = (S^* - S) / \tau_s$ | R1, R2, B1 |
| $S^*$ | Instantaneous Target Satisfaction | Auxiliary | dimensionless $[0,1]$ | $0.75$ | $\text{FrequencyScore} - \text{CrowdingPenalty}$ | B1 |
| $H$ | Average Network Headway | Auxiliary | minutes | $12.0$ | $H_0 \cdot (B_0 / B)$ | R2 |
| $LF$ | Average Vehicle Load Factor | Auxiliary | dimensionless | $0.65$ | $\text{Demand} / \text{Capacity}_{\text{offered}}$ | B1 |
| $\tau_s$ | Satisfaction Perception Lag | Parameter | month | $3.0$ | Passenger delay in adapting to quality shifts | R1, B1 |
| $lf_c$ | Crowding Discomfort Threshold | Parameter | dimensionless | $0.80$ | Occupancy ratio above which comfort drops | B1 |

---

## 5. Subsystem 4: Finance & Reserve Dynamics

| Variable Symbol | Variable Name | Role | Unit | Base Value | Equation / Formula | Feedback Loops |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| $FR$ | Financial Reserve Cushion | **Stock** | USD (\$) | $\$50,000,000$ | $\frac{dFR}{dt} = \text{Rev} + \text{Sub} - \text{Opex} - \text{Capex}$ | R2, B3 |
| $\text{Rev}$ | Farebox Revenue Inflow | Flow | \$/month | $\approx \$46.2\text{M}$ | $P \cdot f$ | R2 |
| $\text{Opex}$ | Operating & Maintenance Expense | Flow | \$/month | $\approx \$59.8\text{M}$ | $VRH \cdot c_h + M \cdot c_m$ | B3 |
| $\text{Capex}$ | Capital Expenditure Outflow | Flow | \$/month | $\approx \$4.0\text{M}$ | $OR \cdot \text{Cost}_{\text{bus}}$ | R2 |
| $f$ | Base Fare per Passenger Trip | Parameter | \$/trip | $\$2.25$ | Official CTA bus base fare | R2, Policy |
| $c_h$ | Operating Cost per VRH | Parameter | \$/hour | $\$125.0$ | Total labor + fuel expense per revenue hour | B3 |
| $\alpha$ | Capital Reinvestment Fraction | Parameter | dimensionless | $0.20$ | Surplus reserve allocated to fleet expansion | R2 |

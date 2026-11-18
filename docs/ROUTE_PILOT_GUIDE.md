# Micro-Corridor Pilot Simulation Guide: Chicago CTA Route #79

This document details the discrete-event corridor simulation developed for **Chicago CTA Route #79 (79th Street)**, addressing the tactical and operational phenomena previously set as out-of-scope in the macro model.

---

## 1. Objectives of the Route Pilot

While the primary System Dynamics twin models the entire transit agency at a **macro-strategic level** (monthly city-wide fleet, budget, and ridership), this corridor model demonstrates how the twin scales to **micro-corridor dynamics**:
1. **Sub-Route Traffic Bottlenecks:** Simulating specific congested road links and signal delays (e.g., Dan Ryan Expressway interchange ramps).
2. **Station-Specific Passenger Demands:** Modeling varying arrival intensities ($\lambda_i$) across 11 key stations (e.g., rapid transit rail transfer hubs vs. local stops).
3. **Emergent Phenomena:** Demonstrating **vehicle capacity limits (65 riders)**, **platform crowding / denied boardings**, and **bus bunching**.

---

## 2. Corridor Configuration & Station Profiles

Route 79 runs East-West along 79th Street across South Side Chicago ($\approx 11$ miles):

| Station ID | Station Name | Role / Land Use | Arrival Rate ($\lambda_i$) | Alighting Prob ($p_i$) |
| :---: | :--- | :--- | :---: | :---: |
| **1** | Ford City Mall (Terminal) | Western Terminal & Shopping Center | $2.0\text{ pax/min}$ | $0.00$ |
| **2** | 79th & Pulaski | Commercial arterial | $3.5\text{ pax/min}$ | $0.08$ |
| **3** | 79th & Kedzie | Residential transfer point | $3.0\text{ pax/min}$ | $0.10$ |
| **4** | 79th & Western (Major Hub) | Multi-line bus transfer terminal | $7.5\text{ pax/min}$ | $0.25$ |
| **5** | 79th & Ashland | Dense commercial hub | $5.0\text{ pax/min}$ | $0.18$ |
| **6** | 79th & Halsted | Commercial & transfer street | $6.0\text{ pax/min}$ | $0.20$ |
| **7** | **79th & Dan Ryan (Red Line)** | **Major Rapid Transit Rail Station** | **$15.0\text{ pax/min}$** | **$0.60$** |
| **8** | 79th & King Drive | Residential corridor | $4.0\text{ pax/min}$ | $0.15$ |
| **9** | 79th & Cottage Grove | Commercial transfer | $5.5\text{ pax/min}$ | $0.22$ |
| **10** | 79th & Stony Island | Metra Electric commuter rail station | $6.5\text{ pax/min}$ | $0.35$ |
| **11** | 79th & South Shore / Lakefront | Eastern Terminal & Lakefront | $0.5\text{ pax/min}$ | $1.00$ |

---

## 3. Mathematical & Algorithmic Formulation

### 3.1 Link Travel Time & Traffic Multiplier
For a road segment $(i, i+1)$ connecting Station $i$ to Station $i+1$:
$$T_{\text{travel}}(i, i+1) = \left( T_{\text{base}}(i, i+1) \times \mu_{\text{traffic}} \right) + \sum_{k=1}^{N_{\text{signals}}} D_{\text{signal}, k}$$

Where:
* $T_{\text{base}}$: Free-flow link travel time (minutes).
* $\mu_{\text{traffic}}$: Traffic congestion multiplier (e.g. $1.0 = \text{free flow}$; $2.2 = \text{rush hour bottleneck}$).
* $D_{\text{signal}}$: Signal queue delay, sampled when a red light is encountered ($p_{\text{red}} = 0.55$).

### 3.2 Dynamic Station Dwell Time
When bus $b$ arrives at Station $i$:
$$T_{\text{dwell}} = T_{\text{doors}} + \max\left( N_{\text{board}} \cdot t_{\text{board}}, \; N_{\text{alight}} \cdot t_{\text{alight}} \right)$$

* $T_{\text{doors}} = 4.0\text{ seconds}$
* $t_{\text{board}} = 2.5\text{ seconds/passenger}$
* $t_{\text{alight}} = 1.5\text{ seconds/passenger}$

### 3.3 Capacity Constraints & Denied Boardings
Let $C_{\max} = 65\text{ passengers}$ and $O_b$ be current onboard riders:
$$\text{Available Seats} = \max\left(0, \; C_{\max} - (O_b - N_{\text{alight}})\right)$$
$$N_{\text{board}} = \min\left(Q_i, \; \text{Available Seats}\right)$$
$$N_{\text{denied}} = \max\left(0, \; Q_i - N_{\text{board}}\right)$$

### 3.4 Bus Bunching Detection
Let $t_{\text{arr}}(b, i)$ and $t_{\text{arr}}(b-1, i)$ be the arrival times of two consecutive buses at Station $i$. The observed headway is:
$$H_{\text{obs}} = t_{\text{arr}}(b, i) - t_{\text{arr}}(b-1, i)$$

A **Bunching Event** is flagged when $H_{\text{obs}} < 0.35 \times H_{\text{planned}}$ (e.g., $< 2.1\text{ minutes}$ when planned headway is $6.0\text{ minutes}$).

---

## 4. How to Run the Route Pilot

1. **CLI Standalone Simulation:**
   ```bash
   python3 route_pilot/corridor_simulator.py
   ```

2. **Interactive Streamlit Dashboard:**
   ```bash
   streamlit run dashboard/app.py
   ```
   Select **"Route 79 Corridor Pilot (Traffic & Station Demand)"** from the sidebar radio menu. You can move the sliders for Dan Ryan bottleneck traffic and station arrival rates to visually watch buses bunch together on the Time-Space diagram in real-time.

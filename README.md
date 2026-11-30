# Urban Bus Transit Digital Twin: Setup & Reproducibility Guide

**Course:** IT433 — Digital Twin  
**Institution:** Dhirubhai Ambani Institute of Information and Communication Technology (DA-IICT)  
**Students:** Dhruvik Tank (202511063) & Parth Brahmbhatt (202511003)  
**Case Study Authority:** Chicago Transit Authority (CTA), Chicago, Illinois, USA  
**Dataset Reference:** US National Transit Database (NTD) Agency ID #50066 (Motorbus Mode, Direct Operation)

---

## 1. Environment Requirements

- **Python Version:** Python 3.9, 3.10, 3.11, 3.12, 3.13, or 3.14
- **Operating System:** Platform independent (macOS, Linux, Windows)
- **External Dependencies:** Zero required binary drivers, zero database servers, and zero cloud API keys. The simulation engines run 100% locally and offline.

---

## 2. Quick Installation

1. **Clone or Navigate to the Workspace:**
   ```bash
   cd DigitalTwin
   ```

2. **(Optional) Create and Activate a Virtual Environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate    # On Windows: .venv\Scripts\activate
   ```

3. **Install Dashboard & Plotting Packages:**
   ```bash
   pip install -r requirements.txt
   ```
   *Note:* The core simulation models (`model/transit_model.py`, `route_pilot/corridor_simulator.py`, `data/clean_cta_data.py`) use only Python standard library modules (`math`, `random`, `heapq`, `json`, `csv`, `datetime`, `xml.etree.ElementTree`) and execute even in bare Python environments without third-party packages installed.

---

## 3. Step-by-Step Execution Pipeline

### Step 1: Ingest & Clean Empirical Transit Data
Extracts 153 continuous historical months (January 2014 through September 2026) directly from official US FTA National Transit Database monthly releases:
```bash
python3 data/clean_cta_data.py
```
- **Input:** Raw NTD releases in `data/raw/`
- **Output:** Clean standardized database in `data/clean/cta_bus_monthly_2014_2026.csv`

---

### Step 2: Validate System Dynamics Model & Extreme Condition Tests
Executes unit consistency checks, asset conservation proofs, and boundary stress tests (zero fleet, infinite demand, zero fare):
```bash
python3 model/transit_model.py
```
- **Output:** All 4 extreme-condition tests pass (`PASS`), followed by a 12-month test simulation.

---

### Step 3: Run Historical Calibration & Held-Out Replay
Executes Nelder-Mead simplex calibration over the 72-month pre-COVID baseline (2014–2019), followed by closed-loop state synchronization over the 57-month held-out validation window (2022–2026):
```bash
python3 twin/replay_engine.py
```
- **Output:** Generates `twin/twin_metrics.json` containing RMSE, MAPE, MAE, $R^2$, and Theil's inequality statistics ($U^M, U^S, U^C$).

---

### Step 4: Run Micro-Corridor Queueing Simulation (Route 79)
Executes discrete-event queueing simulation of Chicago CTA Route #79 (11 GPS stations, 10 links):
```bash
python3 route_pilot/corridor_simulator.py
```
- **Output:** Console summary of bus trajectories, runtime, passenger boardings, platform denied riders, and bus bunching events.

---

### Step 5: Run Operational Optimization & Decision Support Solver
Executes the candidate fleet size optimization sweep and evaluates the 17-hour multi-period full-day baseline vs. optimized schedule:
```bash
python3 route_pilot/optimizer.py
```
- **Output:** Evaluates candidate fleet sizes ($N=12$ to $34$), identifies $N_{\min} = 28\text{ buses}$, and prints comparative full-day performance metrics.

---

### Step 6: Launch Interactive Digital Twin Cockpit
Launches the 10-section research dashboard:
```bash
streamlit run dashboard/app.py
```
Open your browser to `http://localhost:8501`.

---

## 4. Navigating the 10 Cockpit Dashboard Sections

Use the sidebar radio selector to explore the platform:

1. **`1. Executive Overview`**: High-level digital twin cockpit displaying active telemetry, fleet health, financial reserve trajectory, and live telemetry status.
2. **`2. Physical & Digital Representation`**: Visual flow diagrams explaining how physical CTA operations feed telemetry into the virtual twin.
3. **`3. System Dynamics Architecture`**: Interactive Causal Loop Diagram ($R_1, R_2, B_1, B_2, B_3$) and formal differential equations.
4. **`4. Data & Calibration Engine`**: 153-month empirical data audit, parameter confidence ranking, Nelder-Mead optimization curves, and Theil inequality decomposition.
5. **`5. Simulation & Historical Replay`**: Side-by-side time-series comparison between Open-Loop model drift and Closed-Loop digital twin state synchronization.
6. **`6. Scenario Laboratory`**: Interactive forward policy stress testing (Policies S1–S5, fuel shock, demand collapse, subsidy freeze) with custom sliders.
7. **`7. Multi-KPI Performance Analytics`**: Comprehensive multi-metric trade-off evaluation (ridership vs. operating cost vs. headway regularity).
8. **`8. Route 79 Corridor Pilot`**: 5 dedicated tabs featuring geospatial Mapbox visualizations, bus time-space trajectory diagrams, station demand heatmaps, congestion bottleneck analysis, and fleet VRH allocation.
9. **`9. Assumptions & Limitations`**: Formal academic audit of modeling boundaries, unmodeled factors, and data provenance.
10. **`10. Operational Optimisation & Decision Support`**: Interactive fleet sizing solver, Pareto frontier charts, multi-period fleet allocation tables, congestion buffer demonstrations, full-day baseline comparisons, and 1-click timetable CSV export.

---

## 5. Reproducibility Guarantee

All numerical figures, statistical calibration outputs, and optimization recommendations presented in the project technical report and presentation are generated directly by the underlying Python code. You can reproduce every single result on any computer with Python 3.9+ by following Steps 1 through 6 above.


## 🚀 Quick Execution Commands

To execute all tests and launch the dashboard:

```bash
# 1. Run model tests and verification
python3 model/transit_model.py

# 2. Run calibration & validation replay
python3 twin/replay_engine.py

# 3. Run micro-corridor simulation
python3 route_pilot/corridor_simulator.py

# 4. Run optimization solver & timetable generator
python3 route_pilot/optimizer.py

# 5. Launch interactive cockpit dashboard
streamlit run dashboard/app.py
```

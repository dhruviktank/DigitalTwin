# Final Academic Project Submission Package

**Course:** IT433 — Digital Twin  
**Institution:** Dhirubhai Ambani University, Gandhinagar  
**Academic Term:** Autumn 2026  
**Project Title:** Digital Twin of an Urban Transit System: Modelling Passenger Demand, Service Frequency and Financial Sustainability  
**Students:**  
- **Dhruvik Tank** (Student ID: 202511063)  
- **Parth Brahmbhatt** (Student ID: 202511003)

---

## 📁 Directory Structure of Deliverables

The complete submission package is organized in this `submission/` directory:

```
submission/
├── 01_Problem_Statement/
│   └── PROBLEM_STATEMENT.md              # Problem definition, motivation, research objectives, scope
├── 02_Solution_Overview/
│   └── SOLUTION_OVERVIEW.md              # System architecture, digital twin workflow, modeling methodology
├── 03_Technical_Report/
│   └── TECHNICAL_REPORT.md               # Complete academic technical paper (equations, results, discussion)
├── 04_Presentation/
│   ├── presentation.tex                  # Compilable LaTeX Beamer academic slides (15 slides, 16:9)
│   └── SLIDES_OVERVIEW.md                # Slide-by-slide speaker notes, talking points, defense guide
├── 05_Implementation_Artefacts/
│   ├── ARCHITECTURE_AND_DESIGN.md        # Source code organization, class diagram, Vensim mapping
│   ├── cld_diagram.mermaid               # Causal Loop Diagram (R1, R2, B1, B2, B3) code
│   ├── stock_flow_diagram.mermaid        # Stock-and-Flow diagram specification
│   └── route79_corridor_spec.json        # Route 79 geometry, station GPS coordinates, signals, demand
├── 06_Test_Data_and_Results/
│   ├── VALIDATION_AND_TEST_RESULTS.md    # Summary of all test suites, calibration, and validation
│   ├── empirical_validation_metrics.json # Full calibration and held-out validation metrics
│   ├── macro_scenario_results.csv        # 24-month forward simulation results across Policies S1-S5
│   ├── route79_fleet_sweep_results.csv   # Optimization candidate sweep results (N=12 to 34 buses)
│   └── route79_full_day_comparison.json  # 17-hour full-day comparison (Baseline vs. Optimized)
├── 07_README_and_Setup_Guide/
│   └── README.md                         # Step-by-step installation, execution, and reproducibility guide
└── FINAL_SUBMISSION_INDEX.md             # This document (Master Index & Portfolio Summary)
```

---

## 🏆 Key Scientific & Operational Contributions

1. **Dual-Resolution Digital Twin Architecture:**
   - Unites a **macro-strategic policy engine** (System Dynamics: 6 state stocks, 10 rate flows, 5 feedback loops) with a **micro-corridor operational pilot** (Discrete-event simulation of CTA Route #79 with 11 stations, physical vehicle capacity limits of 65 riders, and emergent bus bunching).
2. **Empirical Grounding on 153 Continuous Months (2014–2026):**
   - 100% reproducible data ingestion pipeline extracting historical CTA motorbus operational data from the US FTA National Transit Database without external binary dependencies.
3. **Rigorous Scientific Calibration & Held-Out Validation:**
   - Calibrated via Nelder-Mead optimization on pre-COVID baseline (2014–2019, 72 months).
   - Validated on a held-out post-COVID recovery dataset (2022–2026, 57 months):
     - **Closed-Loop Twin MAPE:** **$6.53\%$** (outperforming open-loop model at $17.52\%$).
     - **Theil Inequality Decomposition:** Bias $U^M = 0.1345$, Variance $U^S = 0.0001$, Covariance $U^C = 0.8654$. Over **$86.5\%$** of residual error represents unsystematic historical noise, satisfying Sterman’s (2000) criterion for model structural integrity.
4. **Actionable Operational Optimization on Route #79:**
   - Evaluated candidate operating strategies through repeated full-day discrete-event simulations.
   - Identified Pareto-optimal minimum fleet size ($N_{\min} = 28\text{ buses}$) under peak bottleneck traffic.
   - Designed a dynamic multi-period dispatch schedule with off-peak depot layups that conserves **$44.0\text{ Vehicle Revenue Hours}$** daily, cutting passenger wait times by **$-17.0\%$** ($3.93 \to 3.26\text{ min}$) and reducing bus bunching by **$-62\%$** ($21 \to 8\text{ incidents}$) under a negligible $+5.86\%$ operational cost variance.
   - Generated actionable passenger timetables with 1-click CSV export ready for transit CAD/AVL systems.
5. **Interactive 10-Section Cockpit Dashboard:**
   - Comprehensive Streamlit application with explicit visual data provenance badging (🟢 Inputs, 🟡 Assumptions, 🔵 Outputs, 🟣 Optimisation).

---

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

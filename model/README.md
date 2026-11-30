# Transit System Dynamics Model (Vensim PLE & PySD Integration)

This directory houses the mathematical formulation and simulation logic of the Urban Bus Transit System Dynamics model.

## Implementation Architecture

1. **Pure Python SD Engine (`transit_model.py`)**:
   - Zero external binary dependencies; runs in standard Python environments.
   - Euler numerical integration with $\Delta t = 0.25$ months (approx. 1 week), output sampling $SAVEPER = 1.0$ month.
   - Includes rigorous extreme-condition boundary tests (zero active fleet, demand spikes, zero revenue/subsidy exhaustion).
   - Serves as the core engine powering the Digital Twin replay loop and Streamlit dashboard.

2. **Vensim PLE Compatibility**:
   - For graphical stock-and-flow diagrams and Causal Loop Diagrams (CLD), the model structure maps 1-to-1 with Vensim PLE equations.
   - Variable names, units, and auxiliary equations in `docs/VARIABLE_LIST.md` are designed to directly export to `.mdl` format.

3. **PySD Wrapper Integration**:
   - If importing from a Vensim `.mdl` file, PySD can translate the model:
     ```python
     import pysd
     model = pysd.read_vensim("model/transit_model.mdl")
     stocks = model.run()
     ```
   - Because PySD can occasionally face C-extension or syntax differences across Vensim versions, `transit_model.py` provides a drop-in pure Python alternative that guarantees exact synchronization with empirical data.


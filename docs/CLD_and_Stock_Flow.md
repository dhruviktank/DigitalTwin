# Causal Loop Diagram (CLD) & Stock-and-Flow Specification

This document details the causal feedback mechanisms, stock-and-flow architecture, and mathematical formulation for the Chicago CTA Urban Bus Transit Digital Twin.

---

## 1. Causal Loop Diagram (CLD)

The dynamics of the urban bus system are governed by 5 interconnected feedback loops:

```mermaid
flowchart TD
    %% Feedback loops
    Ridership["Regular Ridership (P)"]
    WordOfMouth["Word-of-Mouth Referral (AR)"]
    Satisfaction["Perceived Satisfaction (S)"]
    FareRevenue["Farebox Revenue (Rev)"]
    Reserve["Financial Reserve (FR)"]
    BusOrders["Bus Orders (OR)"]
    ActiveFleet["Buses in Service (B)"]
    Frequency["Service Frequency & Headway (H)"]
    Crowding["Vehicle Crowding & Load Factor (LF)"]
    LossRate["Passenger Churn (LR)"]
    Breakdowns["Bus Breakdowns (BR)"]
    Maintenance["Buses in Maintenance (M)"]
    Opex["Operating Cost (Opex)"]

    %% R1: Word of Mouth Loop
    Ridership -->|"+"| WordOfMouth
    WordOfMouth -->|"+"| Ridership
    Satisfaction -->|"+"| WordOfMouth
    R1(["[R1] Word-of-Mouth Growth"]) -.-> WordOfMouth

    %% R2: Reinvestment Loop
    Ridership -->|"+"| FareRevenue
    FareRevenue -->|"+"| Reserve
    Reserve -->|"+"| BusOrders
    BusOrders -->|"+"| ActiveFleet
    ActiveFleet -->|"+"| Frequency
    Frequency -->|"+"| Satisfaction
    Satisfaction -->|"+"| Ridership
    R2(["[R2] Reinvestment Virtuous Cycle"]) -.-> Reserve

    %% B1: Crowding Balancing Loop
    Ridership -->|"+"| Crowding
    ActiveFleet -->|"-"| Crowding
    Crowding -->|"-"| Satisfaction
    Satisfaction -->|"-"| LossRate
    LossRate -->|"-"| Ridership
    B1(["[B1] Passenger Crowding"]) -.-> Crowding

    %% B2: Fleet Wear Loop
    ActiveFleet -->|"+"| Breakdowns
    Breakdowns -->|"+"| Maintenance
    Maintenance -->|"-"| ActiveFleet
    B2(["[B2] Fleet Wear & Maintenance"]) -.-> Breakdowns

    %% B3: Operating Cost Drag
    ActiveFleet -->|"+"| Opex
    Opex -->|"-"| Reserve
    B3(["[B3] Opex Financial Drain"]) -.-> Opex
```

### Loop Explanations:
1. **[R1] Word-of-Mouth Reinforcing Loop**: Satisfied passengers advocate for public transit, driving organic passenger acquisition.
2. **[R2] Farebox-Reinvestment Reinforcing Loop**: Growing ridership increases revenue, swelling financial reserves and enabling capital procurement of new vehicles, which enhances frequency, customer satisfaction, and ridership.
3. **[B1] Crowding Balancing Loop**: Rapid ridership growth without fleet expansion raises the load factor, causing vehicle crowding and delays that diminish perceived satisfaction and drive passenger churn.
4. **[B2] Fleet Wear & Breakdown Balancing Loop**: Intensified fleet utilization accelerates maintenance failure events, temporarily trapping vehicles in depot repair pipelines and capping active capacity.
5. **[B3] Operating Cost Financial Balancing Loop**: Expanding vehicle revenue hours increases labor and fuel expenses, draining financial reserves and enforcing budget discipline on further expansion.

---

## 2. Stock and Flow Architecture

The model is built with **6 core stocks** (state variables) and **10 flows** (rates of change):

```mermaid
graph LR
    subgraph Passenger_Subsystem
        CloudIn1((Source)) -->|Acquisition Rate| P[Regular Passengers]
        P -->|Loss Rate| CloudOut1((Sink))
    end

    subgraph Fleet_Subsystem
        CloudIn2((Orders)) -->|Order Rate| O[Buses on Order]
        O -->|Delivery Rate| B[Buses in Service]
        B -->|Breakdown Rate| M[Buses in Maintenance]
        M -->|Repair Rate| B
    end

    subgraph Service_Quality_Subsystem
        S_Target[Instantaneous Quality] -.->|Information| S[Perceived Satisfaction]
    end

    subgraph Finance_Subsystem
        CloudIn3((Farebox & Subsidies)) -->|Revenue Inflow| FR[Financial Reserve]
        FR -->|Opex & Capex| CloudOut2((Expenses))
    end
```

---

## 3. Mathematical Equations and Units Balance

### 3.1 Passenger Stock Equation
$$\frac{dP}{dt} = AR(t) - LR(t)$$
* **Units**: $\frac{\text{trips}}{\text{month}} = \frac{\text{trips}}{\text{month}} - \frac{\text{trips}}{\text{month}}$ *(Balanced)*

### 3.2 Fleet Stocks System
$$\frac{dB}{dt} = RR(t) + DR(t) - BR(t)$$
$$\frac{dM}{dt} = BR(t) - RR(t)$$
$$\frac{dO}{dt} = OR(t) - DR(t)$$
* **Total Fleet Conservation**: $\frac{d(B + M)}{dt} = DR(t)$ (fleet grows strictly via new vehicle delivery).
* **Units**: $\frac{\text{buses}}{\text{month}}$ *(Balanced)*

### 3.3 Satisfaction Perception Smoothing
$$\frac{dS}{dt} = \frac{S^*(t) - S(t)}{\tau_s}$$
* **Units**: $\frac{\text{dimensionless}}{\text{month}} = \frac{\text{dimensionless} - \text{dimensionless}}{\text{month}}$ *(Balanced)*

### 3.4 Financial Reserve Flow
$$\frac{dFR}{dt} = \text{Revenue}(t) + \text{Subsidy}(t) - \text{Opex}(t) - \text{Capex}(t)$$
* **Units**: $\frac{\text{USD}}{\text{month}} = \frac{\text{USD}}{\text{month}}$ *(Balanced)*

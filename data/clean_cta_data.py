#!/usr/bin/env python3
"""
Extract and clean Chicago Transit Authority (CTA) Motorbus (MB-DO) monthly data
from the raw National Transit Database (NTD) monthly time series spreadsheet.
Uses pure Python standard library (zipfile, xml.etree.ElementTree, csv).
"""

import os
import csv
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime

RAW_FILE = os.path.join(os.path.dirname(__file__), "raw", "September 2026 Raw Monthly Ridership (no adjustments or estimates)_261102.xlsx")
OUT_FILE = os.path.join(os.path.dirname(__file__), "clean", "cta_bus_monthly_2014_2026.csv")

TARGET_AGENCY_ID = "50066"  # CTA
TARGET_MODE = "MB"          # Motorbus
TARGET_TOS = "DO"           # Directly Operated

METRIC_SHEETS = {
    "UPT": "rId3",   # Unlinked Passenger Trips
    "VRM": "rId4",   # Vehicle Revenue Miles
    "VRH": "rId5",   # Vehicle Revenue Hours
    "VOMS": "rId6"   # Vehicles Operated in Maximum Service
}

def load_shared_strings(z):
    shared_strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        tree = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in tree.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
            shared_strings.append("".join(si.itertext()))
    return shared_strings

def extract_metric_data(z, sheet_rid, shared_strings):
    rels_tree = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rels = {r.attrib.get("Id"): r.attrib.get("Target") for r in rels_tree}
    sheet_path = "xl/" + rels[sheet_rid]
    
    s_tree = ET.fromstring(z.read(sheet_path))
    rows = s_tree.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheetData/{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row")
    
    # Extract header (month labels start at column index 10)
    header = []
    for c in rows[0].findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
        v = c.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
        t = c.attrib.get("t")
        val = shared_strings[int(v.text)] if (t == "s" and v is not None and v.text.isdigit()) else (v.text if v is not None else "")
        header.append(val)
        
    date_cols = header[10:]
    
    # Find CTA MB DO row
    cta_vals = None
    for r in rows[1:]:
        row_vals = []
        for c in r.findall("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
            v = c.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
            t = c.attrib.get("t")
            val = shared_strings[int(v.text)] if (t == "s" and v is not None and v.text.isdigit()) else (v.text if v is not None else "")
            row_vals.append(val)
            
        if len(row_vals) > 9 and row_vals[0] == TARGET_AGENCY_ID and row_vals[7] == TARGET_MODE and row_vals[8] == TARGET_TOS:
            cta_vals = row_vals[10:]
            break
            
    if not cta_vals:
        raise ValueError(f"CTA MB-DO row not found for sheet {sheet_rid}")
        
    # Map date_col -> float value
    data = {}
    for d, v in zip(date_cols, cta_vals):
        val_clean = float(v) if v and v.strip() else 0.0
        data[d.strip()] = val_clean
        
    return data, date_cols

def parse_month_key(k):
    # Expect format like '1/2014' (month/year)
    parts = k.split("/")
    if len(parts) == 2:
        m, y = int(parts[0]), int(parts[1])
        return datetime(y, m, 1)
    return datetime(1900, 1, 1)

def main():
    print(f"Reading raw NTD data from: {RAW_FILE}")
    with zipfile.ZipFile(RAW_FILE) as z:
        shared_strings = load_shared_strings(z)
        
        all_metrics = {}
        date_keys = None
        for metric, rid in METRIC_SHEETS.items():
            print(f"Extracting {metric}...")
            data, d_cols = extract_metric_data(z, rid, shared_strings)
            all_metrics[metric] = data
            if date_keys is None:
                date_keys = d_cols

    # Filter to 2014-01 through 2026-09
    parsed_dates = []
    for k in date_keys:
        dt = parse_month_key(k)
        if dt.year >= 2014:
            parsed_dates.append((dt, k))
            
    parsed_dates.sort(key=lambda x: x[0])
    
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    with open(OUT_FILE, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "date", "year", "month", "month_index", 
            "ridership_upt", "vehicle_revenue_miles_vrm", "vehicle_revenue_km_vrkm",
            "vehicle_revenue_hours_vrh", "buses_in_service_voms",
            "revenue_hours_per_bus", "miles_per_bus", "split_regime"
        ])
        
        MILES_TO_KM = 1.609344
        month_idx = 0
        
        for dt, raw_key in parsed_dates:
            upt = all_metrics["UPT"].get(raw_key, 0.0)
            vrm = all_metrics["VRM"].get(raw_key, 0.0)
            vrh = all_metrics["VRH"].get(raw_key, 0.0)
            voms = all_metrics["VOMS"].get(raw_key, 0.0)
            vrkm = vrm * MILES_TO_KM
            
            hours_per_bus = (vrh / voms) if voms > 0 else 0.0
            miles_per_bus = (vrm / voms) if voms > 0 else 0.0
            
            # Split regime as defined in Assumptions Log:
            # 2014-01 to 2019-12 (72 months): Calibration (stable baseline)
            # 2020-01 to 2021-12: Exogenous Shock (COVID)
            # 2022-01 to 2026-09: Validation (Held-out recovery)
            if dt.year < 2020:
                regime = "calibration"
            elif dt.year < 2022:
                regime = "covid_shock"
            else:
                regime = "validation"
                
            writer.writerow([
                dt.strftime("%Y-%m-%d"),
                dt.year,
                dt.month,
                month_idx,
                round(upt, 1),
                round(vrm, 1),
                round(vrkm, 1),
                round(vrh, 1),
                round(voms, 1),
                round(hours_per_bus, 2),
                round(miles_per_bus, 2),
                regime
            ])
            month_idx += 1
            
    print(f"Successfully cleaned and wrote {len(parsed_dates)} monthly records to:\n  {OUT_FILE}")
    print(f"Date range: {parsed_dates[0][0].strftime('%Y-%m')} to {parsed_dates[-1][0].strftime('%Y-%m')}")
    print(f"Calibration months: {sum(1 for d, _ in parsed_dates if d.year < 2020)}")
    print(f"COVID shock months: {sum(1 for d, _ in parsed_dates if 2020 <= d.year < 2022)}")
    print(f"Validation months: {sum(1 for d, _ in parsed_dates if d.year >= 2022)}")

if __name__ == "__main__":
    main()


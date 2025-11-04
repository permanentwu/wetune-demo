#!/usr/bin/env python3
"""
calibrate_energy.py
Scan results/ directory for saved JSON results, extract (t,l,v) and measured energy (if available),
perform linear regression to fit Energy = a_t*t + a_l*l + a_v*v + c
Usage:
  python calibrate_energy.py --results_dir results --out model.json
"""
import os, json, argparse
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from glob import glob

def extract_samples(results_dir):
    rows = []
    for p in glob(os.path.join(results_dir, "*.json")):
        try:
            with open(p,'r',encoding='utf8') as f:
                data = json.load(f)
            # expected structure: data contains optimize or simulate with chosen etc.
            # Try to find "chosen" with t,l,v and an accompanying measured_energy if exists
            chosen = data.get('chosen') or data.get('applied') or (data.get('candidates') or [None])[0]
            # try to find measured energy field or stored meter reading
            measured = data.get('measured_energy') or data.get('meter') or data.get('energy_measured')
            if chosen:
                t = chosen.get('t') if isinstance(chosen, dict) else None
                l = chosen.get('l') if isinstance(chosen, dict) else None
                v = chosen.get('v') if isinstance(chosen, dict) else None
                if t is None or l is None or v is None:
                    continue
                # if no measured energy in file, skip for calibration (unless simulate included)
                energy = None
                if measured:
                    energy = float(measured)
                # try simulate energy_series average
                if energy is None and data.get('simulate') and data['simulate'].get('energy_series'):
                    energy = float(np.mean(data['simulate']['energy_series']))
                if energy is None and data.get('simulate_full') and data['simulate_full'].get('energy_series'):
                    energy = float(np.mean(data['simulate_full']['energy_series']))
                if energy is not None:
                    rows.append({'t':t,'l':l,'v':v,'energy':energy})
        except Exception as e:
            print("skip", p, e)
    return pd.DataFrame(rows)

def fit_model(df, out):
    if df.empty:
        print("no samples found for calibration")
        return None
    X = df[['t','l','v']].values
    y = df['energy'].values
    model = LinearRegression()
    model.fit(X,y)
    coefs = {'a_t':model.coef_[0],'a_l':model.coef_[1],'a_v':model.coef_[2],'intercept':model.intercept_}
    with open(out,'w',encoding='utf8') as f:
        json.dump(coefs,f,ensure_ascii=False,indent=2)
    print("Saved model to", out, coefs)
    return coefs

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--results_dir', default='results')
    parser.add_argument('--out', default='energy_model.json')
    args = parser.parse_args()
    df = extract_samples(args.results_dir)
    print("samples:", len(df))
    if len(df) < 10:
        print("Warning: few samples (<10). Calibration may be inaccurate.")
    fit_model(df, args.out)

if __name__ == '__main__':
    main()
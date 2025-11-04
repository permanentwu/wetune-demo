#!/usr/bin/env python3
"""
stats_analysis.py
Compute RMSE between predicted energy (using energy model) and actual measured energy,
and perform a simple two-sample t-test for before/after (baseline vs treatment) groups.
Usage example:
  python stats_analysis.py --results_dir results --model energy_model.json --out report.json
"""
import os, json, argparse
import numpy as np
import pandas as pd
from glob import glob
from scipy import stats
from sklearn.metrics import mean_squared_error

def load_model(path):
    with open(path,'r',encoding='utf8') as f:
        return json.load(f)

def gather_energy_pairs(results_dir):
    # collects rows with fields: group, measured_energy, predicted_energy
    rows = []
    for p in glob(os.path.join(results_dir,'*.json')):
        try:
            with open(p,'r',encoding='utf8') as f:
                data = json.load(f)
            chosen = data.get('chosen') or data.get('applied') or (data.get('candidates') or [None])[0]
            if not chosen: continue
            measured = data.get('measured_energy') or (data.get('simulate') and np.mean(data['simulate'].get('energy_series',[]))) or None
            if measured is None: continue
            # assume group tag in file if available
            group = data.get('group', 'unknown')
            rows.append({'group':group,'t':chosen.get('t'),'l':chosen.get('l'),'v':chosen.get('v'),'measured':measured})
        except Exception as e:
            continue
    return pd.DataFrame(rows)

def predict_energy(df, model):
    return model['a_t']*df['t'] + model['a_l']*df['l'] + model['a_v']*df['v'] + model.get('intercept',0)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--results_dir', default='results')
    parser.add_argument('--model', default='energy_model.json')
    parser.add_argument('--out', default='stats_report.json')
    args = parser.parse_args()
    if not os.path.exists(args.model):
        print("Model not found:", args.model)
        return
    model = load_model(args.model)
    df = gather_energy_pairs(args.results_dir)
    if df.empty:
        print("No measured samples found")
        return
    df['pred'] = predict_energy(df, model)
    rmse = mean_squared_error(df['measured'], df['pred'], squared=False)
    # group-based t-test if groups exist
    groups = df['group'].unique()
    report = {'rmse':rmse, 'n_samples':len(df)}
    if len(groups) >= 2:
        g1 = df[df['group']==groups[0]]['measured']
        g2 = df[df['group']==groups[1]]['measured']
        tstat, pval = stats.ttest_ind(g1,g2, equal_var=False, nan_policy='omit')
        report['t_test'] = {'groups':[groups[0],groups[1]], 'tstat':float(tstat),'pval':float(pval)}
    with open(args.out,'w',encoding='utf8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    print("Report saved to", args.out, report)

if __name__ == '__main__':
    main()
#!/usr/bin/env python3
"""
optimize_lp.py
Simple LP optimizer implementing the linearized Balanced objective described in the doc.
Usage:
  python optimize_lp.py --users users.json --out candidates.json --alpha 0.7 --beta 0.3
"""
import json
import argparse
import random
import pulp

def load_users(path):
    with open(path,'r',encoding='utf8') as f:
        return json.load(f).get('users', [])

def generate_candidates_lp(users, baseline_energy=1.2, alpha=0.7, beta=0.3, count=8):
    # For demo: we will produce 'count' candidates by solving LP multiple times with slight perturbations
    candidates = []
    # simple energy coeffs (could be calibrated)
    a_t, a_l, a_v = 0.03, 0.2, 0.1
    # derive avg preferences
    avg_t_pref = sum([u.get('semantic_weights',{}).get('t',0.33) for u in users]) / max(1,len(users))
    avg_l_pref = sum([u.get('semantic_weights',{}).get('l',0.33) for u in users]) / max(1,len(users))
    avg_v_pref = sum([u.get('semantic_weights',{}).get('v',0.34) for u in users]) / max(1,len(users))

    for i in range(count):
        # build LP
        prob = pulp.LpProblem(f"cand_{i}", pulp.LpMinimize)
        t = pulp.LpVariable('t', lowBound=18, upBound=26)  # degrees Celsius mapping
        l = pulp.LpVariable('l', lowBound=0.0, upBound=1.0)
        v = pulp.LpVariable('v', lowBound=0.0, upBound=1.0)
        # slack vars for each user to linearize abs; sum over users
        slack_terms = []
        for idx,u in enumerate(users):
            pref = u.get('semantic_weights', {})
            t_pref = 19 + pref.get('t',0.33)*6
            l_pref = pref.get('l',0.33)
            v_pref = pref.get('v',0.34)
            s_t_pos = pulp.LpVariable(f"s_{idx}_t_pos", lowBound=0)
            s_t_neg = pulp.LpVariable(f"s_{idx}_t_neg", lowBound=0)
            prob += t - t_pref <= s_t_pos
            prob += t_pref - t <= s_t_neg
            s_l_pos = pulp.LpVariable(f"s_{idx}_l_pos", lowBound=0)
            s_l_neg = pulp.LpVariable(f"s_{idx}_l_neg", lowBound=0)
            prob += l - l_pref <= s_l_pos
            prob += l_pref - l <= s_l_neg
            s_v_pos = pulp.LpVariable(f"s_{idx}_v_pos", lowBound=0)
            s_v_neg = pulp.LpVariable(f"s_{idx}_v_neg", lowBound=0)
            prob += v - v_pref <= s_v_pos
            prob += v_pref - v <= s_v_neg
            # weighted dissatisfaction
            w_t = pref.get('t',0.33); w_l = pref.get('l',0.33); w_v = pref.get('v',0.34)
            slack_terms.append(w_t*(s_t_pos + s_t_neg) + w_l*(s_l_pos + s_l_neg) + w_v*(s_v_pos + s_v_neg))

        energy_expr = a_t * (t-18) + a_l * l + a_v * v
        # Add small randomized perturbation to allow multiple distinct candidates
        perturb = (random.random()-0.5)*0.02
        # objective
        prob += alpha*(energy_expr*(1+perturb)) + beta * pulp.lpSum(slack_terms)
        # solve
        prob.solve(pulp.PULP_CBC_CMD(msg=False))
        cand = {
            "id": f"cand_{i+1}",
            "t": round(pulp.value(t),2),
            "l": round(pulp.value(l),3),
            "v": round(pulp.value(v),3),
            "energy_kwh": round(a_t * (pulp.value(t)-18) + a_l * pulp.value(l) + a_v * pulp.value(v), 4),
            "satisfaction": None,
            "explain": "LP candidate"
        }
        candidates.append(cand)
    return candidates

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--users', required=True)
    parser.add_argument('--out', default='candidates.json')
    parser.add_argument('--alpha', type=float, default=0.7)
    parser.add_argument('--beta', type=float, default=0.3)
    args = parser.parse_args()
    users = load_users(args.users)
    cands = generate_candidates_lp(users, alpha=args.alpha, beta=args.beta)
    with open(args.out,'w',encoding='utf8') as f:
        json.dump({"candidates":cands}, f, ensure_ascii=False, indent=2)
    print("Wrote", args.out)

if __name__ == '__main__':
    main()
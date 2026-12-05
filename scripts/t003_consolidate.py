import argparse
from pathlib import Path

import pandas as pd


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('experiments/t003'))
    p.add_argument('--out',type=Path,required=True);args=p.parse_args(); root=args.root;out=args.out
    out.mkdir(parents=True)
    c=pd.read_csv(root/'outcomes/contrasts.csv'); c=c[(c.month_a==6)&(c.month_b==7)]
    c.sort_values(['dimension','contribution'],ascending=[True,False]).to_csv(out/'july_contributions.csv',index=False,mode='x')
    s=pd.read_csv(root/'predictive-v2/signals.csv'); monthly=s.pivot(index='variable',columns='month',values=['rho','tail_share','tail_rate'])
    lead=pd.DataFrame(dict(rho_june=monthly['rho'][6],rho_july=monthly['rho'][7],rho_august=monthly['rho'][8],
                           tail_share_june=monthly['tail_share'][6],tail_share_july=monthly['tail_share'][7],
                           tail_share_delta_june_july=monthly['tail_share'][7]-monthly['tail_share'][6]))
    lead['mean_abs_rho_june_august']=lead[['rho_june','rho_august']].abs().mean(axis=1)
    lead.sort_values('mean_abs_rho_june_august',ascending=False).to_csv(out/'signal_ranking.csv',mode='x')
    m=pd.read_csv(root/'predictive-v2/models.csv')
    m.groupby(['protocol','method']).mae.agg(['mean','max']).to_csv(out/'model_summary.csv',mode='x')


if __name__=='__main__': main()

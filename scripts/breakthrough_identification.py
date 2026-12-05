"""Known-world controls: stable historically does not imply stable at destination."""
import argparse
from pathlib import Path
import csv


def cases():
    # Each view has a unit class gap; parallel target drift has the units of a rate.
    for name,rate,drift,rev in [('pure_low',.15,(0,0),.15),('pure_high',.30,(0,0),.30),
                                 ('historically_unstable_view_drifts',.20,(0,.12),.20),
                                 ('historically_stable_view_drifts',.20,(.12,0),.22),
                                 ('common_bias',.20,(.12,.12),.32),
                                 ('invisible_low',.15,(.05,.05),.20),('invisible_high',.30,(-.10,-.10),.20)]:
        rates=[rate+x for x in drift]; equal=sum(rates)/2; stable=.8*rates[0]+.2*rates[1]; anchor=.20
        a,b=stable-anchor,rev-anchor; confirmed=anchor+(min(abs(a),abs(b))*(1 if a>0 else -1) if a*b>0 else 0)
        yield dict(case=name,truth=rate,view_stable=rates[0],view_noisy=rates[1],equal=equal,weighted=stable,revolution_proxy=rev,confirmed=confirmed)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    rows=list(cases()); assert abs(rows[-1]['weighted']-rows[-2]['weighted'])<1e-12
    with a.out.open('x',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)

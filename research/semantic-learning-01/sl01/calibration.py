"""Illustrative empirical acceptance policy, independent of graph ranking.
Not a calibrated probability for out-of-domain inputs. Fit on calibration only.
"""
from math import sqrt, isfinite


def lower_bound(correct,total,z=1.96):
    if not total:return 0.
    p=correct/total;d=1+z*z/total
    return (p+z*z/(2*total)-z*sqrt((p*(1-p)+z*z/(4*total))/total))/d


def group_key(row):
    # Fixed bins, declared before calibration. Low support means uncertainty.
    score=float(row['score']);margin=float(row.get('margin') or 0.)
    if not isfinite(score) or not isfinite(margin):raise ValueError('nonfinite score')
    return (row['task'],bool(row['limited']),0 if score<1 else 1 if score<3 else 2,
            0 if margin<.05 else 1 if margin<.25 else 2)


def fit(rows,min_support=30,min_precision=.85):
    counts={}
    for row in rows:
        if row['split']!='calibration':raise ValueError('calibration-only')
        if type(row.get('correct')) is not bool:raise ValueError('missing label')
        k=group_key(row);c,n=counts.get(k,(0,0));counts[k]=(c+int(row['correct']),n+1)
    return {k:{'correct':c,'total':n,'rate':c/n,'lower':lower_bound(c,n),
               'accept':n>=min_support and lower_bound(c,n)>=min_precision} for k,(c,n) in counts.items()}


def decision(table,row):
    # No permission to assert facts or act is conferred by calibrated acceptance.
    rec=table.get(group_key(row))
    return {'accepted':bool(rec and rec['accept']),'calibration_bin':rec,
            'verified_world':False,'external_actions':False}

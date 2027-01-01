#!/usr/bin/env python3
"""usage: analyze.py RAW_DIR [RESULTS.csv]. Turns each event file into one row. It only counts events; no run is dropped."""
import csv, glob, gzip, json, os, re, statistics, sys

NOPOOL = 'no usable database connection found'

def lines(path): return gzip.open(path, 'rt') if path.endswith('.gz') else open(path)

def analyze(path):
    ev = [json.loads(l) for l in lines(path)]
    run = ev[0]['d']; K = lambda *k: [e for e in ev if e['kind'] in k]
    first = lambda k, **m: next((e for e in ev if e['kind'] == k and all(e['d'].get(a) == b for a, b in m.items())), None)
    t = lambda e: round(e['t_ms'], 1) if e else ''
    frozen, resumed = first('server_frozen'), first('resume_requested')
    scen = run['scenario']
    begin = first('server_frozen') or first('rows_locked') or first('pool_exhausted')
    end = first('resume_requested') or first('rows_released') or first('pool_released')
    healthy = first('database_healthy')
    u0 = first('unrelated_start')
    target = [e for e in K('call_end') if e['d']['phase'] == 'target']
    hist = run['path'] == 'History shard'
    # the call that waits in the driver: for the History path it is the manager call, which has the production deadline
    lo = (begin or u0)['t_ms'] if (begin or u0) else 0
    starts = {}
    if begin: # target calls that were open when the stall began or started after it
        target = [e for e in target if e['d']['start_ms'] + e['d']['took_ms'] > lo]
    exp = [e for e in K('deadline_expired') if not e.get('caller', '').startswith('unrelated')]
    exp_u = [e for e in K('deadline_expired') if e.get('caller', '').startswith('unrelated')]
    hi = end['t_ms'] if end else None
    conv = [e for e in K('convert_in', 'convert_ctx_in') if e['t_ms'] >= lo]
    bad = [e for e in conv if e['d']['is_bad_conn']]
    states = sorted({e['d']['err_sqlstate'] for e in conv if e['d'].get('err_sqlstate')})
    forced = [e for e in K('reconnect_enter') if e['d']['force'] and e['t_ms'] >= lo and e['d']['since_last_refresh_ms'] < 1e9]
    removed = [e for e in K('pool_removed') if e['t_ms'] >= lo]
    inst = [e for e in K('pool_installed') if e['t_ms'] >= lo]
    thr = [e for e in K('refresh_throttled') if e['t_ms'] >= lo]
    attempts = [e for e in K('metric') if e['d']['name'].endswith('attempts') and e['t_ms'] >= lo]
    thr_metric = [e for e in K('metric') if e['d']['name'].endswith('failures') and e['t_ms'] >= lo]
    # periods without a pool, from the observation points
    gaps, open_ = [], None
    for e in ev:
        if e['t_ms'] < lo: continue
        if e['kind'] == 'pool_removed': open_ = e['t_ms'] if open_ is None else open_
        if e['kind'] == 'pool_installed' and open_ is not None: gaps.append(e['t_ms'] - open_); open_ = None
    after = [e for e in K('call_end') if e['d']['phase'] == 'after' and (not healthy or e['d']['start_ms'] >= healthy['t_ms'])]
    fail = [e for e in after if not e['d']['ok']]
    nop = [e for e in fail if NOPOOL in e['d']['err']]
    hc = [e for e in K('health_connect', 'health_query') if u0 and e['d']['start_ms'] >= u0['t_ms'] and not e['d']['ok']]
    hc_ok = [e for e in K('health_connect') if u0 and e['d']['start_ms'] >= u0['t_ms'] and e['d']['ok']]
    st = first('stages', at='50 ms after the freeze') or first('stages', at='freeze') or first('stages', at='1 s into the wait')
    st2 = first('stages', at='5.5 s into the stall')
    pick = lambda s: [w for w in (s['d']['waiting'] or []) if w['stage'] != 'PING'] if s else []
    count = lambda l: ' '.join(f'{k}={l.count(k)}' for k in sorted(set(l)))
    src = [e for e in K('manager_return') if e['t_ms'] >= lo and not e['d']['acquire'] and e['d']['took_ms'] > 1000] if hist else target
    errs = {}
    for e in src:
        m = e['d'].get('err', 'ok' if not hist else None); m = 'ok' if m in ('<nil>', None) else m
        errs[m] = errs.get(m, 0) + 1
    ret = [e['t_ms'] for e in src]
    fe = {}
    for e in fail: m = re.sub(r'\d{4,}', 'N', e['d']['err'])[:110]; fe[m] = fe.get(m, 0) + 1
    base = u0['t_ms'] if u0 else 0
    lastfail = max((e['t_ms'] for e in fail), default=None)
    acq = [e for e in K('log') if e['d']['msg'] == 'Acquired shard' and e['t_ms'] > lo and u0]
    frozen_ok = [e for e in K('docker_state')]
    row = dict(
        run=os.path.basename(path).split('.jsonl')[0], version=run['version'], scenario=scen, path=run['path'], instrumented=run['instrumented'], rep=run['rep'], target_calls=run['k'],
        invalid=len(K('invalid')), server_paused_confirmed=(frozen_ok[0]['d']['paused'] if frozen_ok else ''),
        stall_ms=round(hi - lo, 1) if begin and end else 0,
        stages_waiting_at_start=count([w['stage'] for w in pick(st)]), stages_waiting_at_5_5s=count([w['stage'] for w in pick(st2)]),
        deadlines_expired=len({e['caller'] for e in exp}), first_expiry_after_call_start_s='',
        returned_before_resume=sum(1 for x in ret if hi and x < hi), returned_after_resume=sum(1 for x in ret if hi and x >= hi),
        first_return_minus_resume_ms=round(min(ret) - hi, 1) if ret and hi else '', last_return_minus_resume_ms=round(max(ret) - hi, 1) if ret and hi else '',
        target_results=json.dumps(errs, sort_keys=True), sqlstates_in_converterror=' '.join(states),
        badconn_in_converterror=len(bad), forced_reconnects=len(forced), refresh_attempts_metric=len(attempts), refresh_throttled_metric=len(thr_metric),
        pools_removed=len(removed), pools_installed=len(inst), refreshes_throttled=len(thr),
        forced_gap_first_to_second_ms=round(forced[1]['t_ms'] - forced[0]['t_ms'], 2) if len(forced) > 1 else '',
        no_pool_ms=round(sum(gaps), 1), no_pool_longest_ms=round(max(gaps), 1) if gaps else 0,
        unrelated_calls_after_healthy=len(after), unrelated_failed=len(fail), unrelated_failed_no_pool=len(nop), unrelated_failed_callers=len({e['caller'] for e in nop}),
        unrelated_deadlines_expired=len(exp_u), last_unrelated_failure_after_healthy_ms=round(lastfail - base, 1) if lastfail else 0,
        independent_checks_ok_after_healthy=len(hc_ok), independent_checks_failed_after_healthy=len(hc), unrelated_errors=json.dumps(fe, sort_keys=True))
    m = {}
    for e in K('call_start', 'manager_call'):
        if 'deadline_ms' in e['d']: m.setdefault(e['caller'], []).append(e['t_ms'])
    d = [e['t_ms'] - max(x for x in m[e['caller']] if x < e['t_ms']) for e in exp if e['caller'] in m]
    row['first_expiry_after_call_start_s'] = round(min(d) / 1000, 3) if d else ''
    if hist:
        ok = {}
        for e in acq:
            i = e['d'].get('tag_shard-id', e.get('caller', '')); ok.setdefault(i, e['t_ms'] - base)
        row['shard_reacquired'] = len(acq); row['slowest_reacquire_after_healthy_ms'] = round(max(ok.values()), 1) if ok else ''
    else: row['shard_reacquired'] = row['slowest_reacquire_after_healthy_ms'] = ''
    return row

def rows(d): return [analyze(p) for p in sorted(glob.glob(d + '/**/*.jsonl*', recursive=True))]

if __name__ == '__main__':
    r = rows(sys.argv[1])
    out = open(sys.argv[2], 'w', newline='') if len(sys.argv) > 2 else None
    if out:
        w = csv.DictWriter(out, fieldnames=list(r[0])); w.writeheader(); w.writerows(r)
    else:
        for x in r:
            print('\n' + x.pop('run')); print('  ' + '; '.join(f'{k}={v}' for k, v in x.items() if v not in ('', 0, None)))

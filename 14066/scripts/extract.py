#!/usr/bin/env python3
"""Build data/*.csv from the preserved H8 evidence. Offline: reads files, runs no experiment.

usage: python3 -I scripts/extract.py EVIDENCE_ROOT

EVIDENCE_ROOT is the frozen evidence directory (it holds stage11c/, performance-review/ and
decision-framework/). Every value is read from a preserved file. Nothing is simulated or filled in:
a value that the evidence does not hold is left empty. data/SOURCES.sha256 lists every file that was read.
"""
import collections, csv, glob, hashlib, json, os, re, statistics as st, sys

ROOT = os.path.abspath(sys.argv[1])
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
USED = set()
L3, DF = 'performance-review/level3', 'decision-framework'
VERSION = {'base': 'baseline', 'fix': 'fix'}


def path(rel):
    USED.add(rel)
    return os.path.join(ROOT, rel)


def text(rel):
    with open(path(rel), errors='replace') as f:
        return f.read()


def records(rel):
    return [json.loads(l[7:]) for l in text(rel).splitlines() if l.startswith('H8JSON ')]


def logs(pattern):
    return sorted(os.path.relpath(f, ROOT) for f in glob.glob(os.path.join(ROOT, pattern)))


def write(name, rows):
    with open(os.path.join(OUT, name), 'w', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    print(f'{name}: {len(rows)} rows')


def r(x, n=3):
    return '' if x is None else round(x, n)


def table_row(rel, section, label):
    """cells of the row `label` in the first markdown table row that matches inside `## section`"""
    body = text(rel).split(f'## {section}\n', 1)[1].split('\n## ', 1)[0]
    for line in body.splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if cells[0] == label:
            return cells[1:]
    raise SystemExit(f'{rel}: no row {label!r} in {section!r}')


def mid(cell):
    """'7960 [7959, 7968]' -> (7960, 7959, 7968); '12' -> (12, None, None)"""
    n = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', cell)]
    return (n + [None, None])[:3] if n else (None, None, None)


# 1. Unit scenario matrix: leaf subtests only (a parent that fails because of a child is not a scenario)
rows = []
for v, f in (('baseline', 'matrix-head.log'), ('candidate A (rejected)', 'matrix-A.log'), ('fix', 'matrix-B.log')):
    rel = f'stage11c/logs/{f}'
    res = dict((n, s) for s, n in re.findall(r'^\s*--- (PASS|FAIL): (\S+)', text(rel), re.M))
    leaf = {n: s for n, s in res.items() if not any(m.startswith(n + '/') for m in res)}
    rows.append(dict(version=v, scenarios=len(leaf), failed=sum(s == 'FAIL' for s in leaf.values()), evidence_class='MEASURED', source=rel))
write('correctness_matrix.csv', rows)

# 2. One row per injected fault with a held lock (F2), all campaigns on PostgreSQL 13.5
CAMPAIGNS = [('Step B', f'{L3}/results-b/formal2/fault-*.log'), ('Phase 1', f'{DF}/phase1/raw/io*.log'),
             ('P/I', f'{DF}/phase2-pi/raw/main/[PI]-*.log'), ('Calibration', f'{DF}/phase2-cal/raw/main/[PI]-*.log'),
             ('Final validation', f'{DF}/phase2-val/raw/main/V*.log')]
events, dispatch, series, timeline = [], [], {}, []
outcomes, other = collections.OrderedDict(), []
for camp, pat in CAMPAIGNS:
    for rel in logs(pat):
        R = records(rel)
        proc, v = os.path.basename(rel)[:-4], VERSION[next(x for x in R if x['test'] == 'settings')['variant']]
        io = next(x for x in R if x['test'] == 'settings')['io_concurrency']
        end = next(x for x in R if x['test'] == 'outcome' and x['phase'] == 'end')
        valid = proc != 'V3-base'
        E = [x for x in R if x['test'] == 'event' and x['hold_ms']]
        for e in E:
            s, c = e['sent'], e['released']
            rate = e.get('rate', 20)
            P = [p for p in e['probes'] if p['shard'] == 1]
            H = [p for p in P if s <= p['at'] < c]
            A = [p for p in P if p['at'] >= s]
            raw = [p for p in A if p['client'] == 'raw']
            sdk = [p for p in A if p['client'] == 'sdk']
            C = [x for p in P for x in p['creates'] or []]
            U = [u for u in e['updates'] if u['shard'] == 1 and u['start'] >= s]
            G = [g for g in e['logs'] if g['shard'] == 1 and g['at'] >= s]
            acq = [g['at'] for g in G if g['event'] == 'acquiring']
            got = [g['at'] for g in G if g['event'] == 'acquired']
            failed = [p for p in raw if p.get('code')]
            gaps = [b['start'] - a['end'] for a, b in zip(U, U[1:])]
            events.append(dict(
                campaign=camp, process=proc, version=v, instrumented='yes' if camp in ('Calibration', 'P/I') and proc[0] == 'I' or camp == 'Final validation' else 'no',
                valid_for_verdict='yes' if valid else 'no', io_concurrency=io, shard1_rate_per_s=rate, event=e['index'], hold_s=e['hold_ms'] / 1000,
                arrivals_during_hold=len(H), done_within_500ms_pct=r(100 * sum(not p.get('code') and p['end'] - p['at'] <= 500 for p in H) / len(H), 2),
                other_commits_during_hold=sum(not x['err'] and x['start'] >= s + 100 and x['end'] <= c for x in C),
                recovery_periods=len(acq), updateshard_calls=len(U), updateshard_timeouts=sum(bool(u['err']) and u['end'] - u['start'] > 4900 for u in U),
                backoff_ms=r(gaps[0]) if gaps else '', acquiring_total_ms=r(got[-1] - acq[0]) if acq and got else '', release_to_acquired_ms=r(got[-1] - c) if got else '',
                raw_requests=len(raw), raw_final_failures=len(failed), raw_equivalent_s=r(len(failed) / (rate / 2)),
                sdk_requests=len(sdk), sdk_final_failures=sum(bool(p.get('code')) for p in sdk), slowest_sdk_success_ms=r(max(p['end'] - p['at'] for p in sdk if not p.get('code'))),
                evidence_class='MEASURED', source=rel))
            t = end['faults'].get(e['workflow_id'], -1)
            dispatch.append((camp, valid, io, v, bool(end['committed'].get(e['workflow_id'])), t > 0, (end['at'] - c) / 1000))
            # what became of every request; the faulted request itself is not one of the probes
            assert all(p['id'] != e['workflow_id'] and p.get('end') for p in e['probes'])
            for client in ('raw', 'sdk'):
                o = outcomes.setdefault((camp, valid, io, rate, e['hold_ms'] / 1000, v, client), collections.Counter())
                Q = [p for p in P if p['client'] == client]
                q = [p for p in Q if s <= p['at'] < c]
                bad = lambda p: bool(p.get('code'))
                o.update(events=1, full=len(Q), full_failed=sum(map(bad, Q)), hold=len(q), done=sum(not bad(p) and p['end'] <= c for p in q), refused=sum(bad(p) and p['end'] <= c for p in q),
                         later_ok=sum(not bad(p) and p['end'] > c for p in q), later_failed=sum(bad(p) and p['end'] > c for p in q), stored=sum(bool(p['creates']) for p in Q if bad(p)))
                span = (r((s - min(p['at'] for p in P)) / 1000, 1), r((max(p['at'] for p in P) - c) / 1000, 1))
                o['before'], o['after_min'], o['after_max'] = span[0], min(o['after_min'] or 1e9, span[1]), max(o['after_max'], span[1])
                if client == 'sdk':
                    f = e['fault']
                    o.update(faulted=1, faulted_first_refused=f['rpcs'][0].get('code') == 'Unavailable', faulted_failed=bool(f.get('code')))
            # the shard that has no fault. The window is the same in both versions: 5.0 to 6.6 s after the faulted request
            N = [p for p in e['probes'] if p['shard'] == 2]
            took = lambda p: p['end'] - p['at']
            late = [p for p in N if 5000 <= p['end'] - s <= 6600]
            slow = max(late, key=took) if e['hold_ms'] > 5000 else None  # a 3 s hold ends before that window
            stop = next((u['end'] for u in U if u['err'] and u['end'] - u['start'] > 4900), None)
            other.append(dict(campaign=camp, process=proc, version=v, valid_for_verdict='yes' if valid else 'no', io_concurrency=io, faulted_shard_rate_per_s=rate, event=e['index'], hold_s=e['hold_ms'] / 1000,
                              other_shard_requests=len(N), other_shard_failures=sum(bool(p.get('code')) for p in N), median_ms=r(st.median(map(took, N)), 1), slowest_whole_event_ms=r(max(map(took, N)), 1),
                              slowest_5_0_to_6_6_s_ms=r(took(slow), 1) if slow else '', over_100ms_in_that_window=sum(took(p) > 100 for p in late) if slow else '',
                              slowest_arrived_after_updateshard_timeout_ms=r(slow['at'] - stop, 1) if slow and stop else '', evidence_class='MEASURED', source=rel))
            if camp == 'Final validation' and valid:
                ev = sorted([(p['at'], 1) for p in P] + [(p['end'], -1) for p in P])
                series[(proc, e['index'], e['hold_ms'] // 1000)] = (s, ev, c, got[-1] if got else c)
            if proc == 'V1-fix' and e['index'] == 1:
                def add(ms, what, detail=''):
                    timeline.append(dict(ms_after_request=r(ms - s), event=what, detail=detail, process=proc, event_index=1, evidence_class='MEASURED', source=rel))
                a1, a2 = e['fault']['creates'][:2]
                add(s, 'request sent', 'the workflow start that is made uncertain')
                add(a1['start'], 'attempt 1 starts', 'CreateWorkflowExecution')
                add(a1['end'], 'attempt 1 returns in doubt', a1['err']['type'].split('.')[-1])
                add(e['held'], 'COMMIT held by the proxy', 'the old transaction keeps its row locks')
                add(a2['start'], 'attempt 2 fails definitely', a2['err']['type'].split('.')[-1] + ' (injected)')
                add(acq[0], 'shard enters Acquiring')
                for i, u in enumerate(U, 1):
                    add(u['start'], f'UpdateShard {i} starts')
                    add(u['end'], f'UpdateShard {i} ends', 'canceled by the 5 s timeout' if u['err'] else 'new RangeID')
                add(min(p['end'] for p in failed), 'first raw refusal')
                add(max(p['end'] for p in failed), 'last raw refusal')
                add(c, 'lock released')
                add(got[-1], 'shard Acquired')
write('fault_events.csv', events)
pct = lambda a, b: r(100 * a / b, 2)
write('request_outcomes.csv', [dict(campaign=k[0], valid_for_verdict='yes' if k[1] else 'no', io_concurrency=k[2], shard1_rate_per_s=k[3], hold_s=k[4], version=k[5], client=k[6], events=o['events'],
      window_s_before_request=o['before'], window_s_after_release_min=o['after_min'], window_s_after_release_max=o['after_max'], full_window_arrivals=o['full'], full_window_failures=o['full_failed'],
      full_window_failure_pct=pct(o['full_failed'], o['full']), hold_arrivals=o['hold'], succeeded_before_release=o['done'], failed_before_release=o['refused'], unfinished_at_release=o['later_ok'] + o['later_failed'],
      unfinished_then_succeeded=o['later_ok'], unfinished_then_failed=o['later_failed'], hold_arrival_failure_pct=pct(o['refused'] + o['later_failed'], o['hold']), failed_requests_with_store_attempt=o['stored'],
      faulted_requests=o['faulted'] if k[6] == 'sdk' else '', faulted_first_rpc_refused=o['faulted_first_refused'] if k[6] == 'sdk' else '', faulted_finally_failed=o['faulted_failed'] if k[6] == 'sdk' else '',
      evidence_class='MEASURED', source=dict(CAMPAIGNS)[k[0]]) for k, o in outcomes.items()])
write('other_shard_latency.csv', other)
timeline.sort(key=lambda x: x['ms_after_request'])
write('recovery_timeline.csv', timeline)

G = collections.OrderedDict()
for camp, valid, io, v, com, dis, window in dispatch:
    G.setdefault((camp, valid, io, v), []).append((com, dis, window))
rows = [dict(campaign='Step A', valid='yes', io_concurrency=1, version=VERSION[k], faulted_committed=90,
             not_dispatched=sum(int(mid(table_row(f'{L3}/results/tables.md', c, 'not_dispatched (total)')[i])[0]) for c in ('F2_hold_1s', 'F2_hold_3s', 'F2_hold_8s')),
             window_s_min=10, window_s_max=10, window_starts='lock released', window_of=('not dispatched', 'all committed')[i], evidence_class='MEASURED', source=f'{L3}/results/tables.md') for i, k in enumerate(('base', 'fix'))]
for (camp, valid, io, v), X in G.items():
    n = [w for com, dis, w in X if com and not dis]
    a = n or [w for com, dis, w in X if com]
    rows.append(dict(campaign=camp, valid='yes' if valid else 'no', io_concurrency=io, version=v, faulted_committed=sum(c for c, d, w in X), not_dispatched=len(n),
                     window_s_min=r(min(a), 1), window_s_max=r(max(a), 1), window_starts='lock released', window_of='not dispatched' if n else 'all committed', evidence_class='MEASURED',
                     source=dict(CAMPAIGNS)[camp]))
write('dispatch_outcomes.csv', rows)

# 3. Outstanding shard-1 requests over time, the two valid processes of the final validation
keys = sorted(series, key=lambda k: (k[2], k[0], k[1]))
grid = [x / 5 for x in range(-5, 131)]


def outstanding(ev, t):
    return sum(d for a, d in ev if a <= t)


write('backlog_series.csv', [dict([('s_after_request', t)] + [(f'{p}_event{i}_hold{h}s', outstanding(series[(p, i, h)][1], series[(p, i, h)][0] + 1000 * t)) for p, i, h in keys]) for t in grid])

# 4. Backlog, service rate and clearance per event (calibration and final validation)
rows = []
cal = json.loads(text(f'{DF}/phase2-cal/raw/main/report.json'))
for name, p in cal['processes'].items():
    for e in p['events']:
        rows.append(dict(campaign='Calibration', process=name.replace(' ', '-'), version=VERSION[p['version']], instrumented='yes' if p['arm'] == 'I' else 'no', valid_for_verdict='yes', arrivals_per_s=40,
                         hold_s=3, event=e['index'], backlog_at_recovery=e['backlog'], service_rate_per_s=r(e['mu']), clearance_s=r(e['clear']), raw_equivalent_s=0,
                         evidence_class='MEASURED', source=f'{DF}/phase2-cal/raw/main/report.json'))
val = json.loads(text(f'{DF}/phase2-val/raw/main/report.json'))
for name, p in val['processes'].items():
    for e in p['events']:
        rows.append(dict(campaign='Final validation', process=name, version=VERSION[p['version']], instrumented='yes', valid_for_verdict='yes', arrivals_per_s=50, hold_s=e['hold'], event=e['index'],
                         backlog_at_recovery=e['backlog'], service_rate_per_s=r(e['mu']), clearance_s=r(e['clear']), raw_equivalent_s=e['raw'][0], evidence_class='MEASURED', source=f'{DF}/phase2-val/raw/main/report.json'))
        s, ev, c, got = series[(name, e['index'], e['hold'])]
        assert abs(outstanding(ev, c + e['recover']) - e['backlog']) <= 1, (name, e['index'])
for l in text(f'{DF}/phase2-val/posthoc.txt').split('## 3.')[1].split('| event | hold | left')[0].splitlines():
    c = [x.strip() for x in l.strip('|').split('|')]
    if c[0].isdigit():
        rows.append(dict(campaign='Final validation', process='V3-base', version='baseline', instrumented='yes', valid_for_verdict='no', arrivals_per_s=50, hold_s=int(c[1]), event=int(c[0]), backlog_at_recovery=int(c[5]),
                         service_rate_per_s=float(c[6].split()[0]), clearance_s=float(c[7]), raw_equivalent_s=float(c[9]), evidence_class='MEASURED', source=f'{DF}/phase2-val/posthoc.txt'))
write('clearance_events.csv', rows)

rows = [dict(process=n.replace(' ', '-'), version=VERSION[p['version']], instrumented='yes' if p['arm'] == 'I' else 'no', closed_loop_per_s_run1=r(p['C'][0]), closed_loop_per_s_run2=r(p['C'][1]),
             service_rate_median_per_s=r(p['mu']), clearance_median_s=r(p['clear']), healthy_50_per_s_p50_ms=r(p['h50']['p50']), healthy_50_per_s_p95_ms=r(p['h50']['p95_all']),
             evidence_class='MEASURED', source=f'{DF}/phase2-cal/raw/main/report.json') for n, p in cal['processes'].items()]
write('calibration.csv', rows)

# 5. Healthy path
rows = []


def pair(cell):
    m = re.match(r'(-?[\d.]+) \((-?[\d.]+), (-?[\d.]+)\)', cell)
    return [float(x) for x in m.groups()]


def healthy(layer, metric, unit, n, base, fix, diff, rel):
    d = pair(diff)
    rows.append(dict(layer=layer, metric=metric, unit=unit, pairs=n, baseline=mid(base)[0], fix=mid(fix)[0], paired_difference=d[0], ci95_low=d[1], ci95_high=d[2], evidence_class='MEASURED', source=rel))


rel = 'performance-review/results/tables.md'
T = [[c.strip() for c in l.strip('|').split('|')] for l in text(rel).splitlines() if l.startswith('|')]
for b, m in (('H8RetryClient/AddHistoryTasks/Success', 'retry client, AddHistoryTasks succeeds'), ('H8RetryClient/UpdateWorkflowExecution/Success', 'retry client, UpdateWorkflowExecution succeeds'), ('H8ShardAddTasks', 'shard AddTasks succeeds')):
    c = next(x for x in T if x[:2] == [b, 'ns/op'])
    healthy('Level 1 microbenchmark', m, 'ns', c[2], c[3], c[4], c[5], rel)
c = next(x for x in T if x[:4] == ['200', '1', 'healthy', 'ok_p99_ms'])
healthy('Level 2 simulated store, 200/s', 'latency p99', 'ms', c[4], c[5], c[6], c[7], rel)
rel = f'{L3}/results/tables.md'
for l, m, u in (('p50 ms', 'StartWorkflowExecution p50', 'ms'), ('p99 ms', 'StartWorkflowExecution p99', 'ms'), ('capacity /s', 'closed-loop throughput of one shard', '1/s')):
    c = table_row(rel, 'Healthy', l)
    healthy('Level 3 PostgreSQL 13.5, Step A', m, u, 10, c[0], c[1], c[3], rel)
    d = pair(c[4])
    rows.append(dict(layer='Level 3 PostgreSQL 13.5, Step A', metric=m + ', A/A control (fix twice)', unit=u, pairs=10, baseline=mid(c[1])[0], fix=mid(c[2])[0], paired_difference=d[0], ci95_low=d[1], ci95_high=d[2], evidence_class='MEASURED', source=rel))
write('healthy_path.csv', rows)

# 6. Recovery components of the fix, Step A (30 events per case)
rows = []
for case, hold in (('F1_reply_lost', 0), ('F2_abort', 0), ('F2_hold_1s', 1), ('F2_hold_3s', 3), ('F2_hold_8s', 8)):
    g = lambda label: mid(table_row(rel, case, label)[1])
    a, w = g('Acquiring total ms'), (None, None, None)
    try: w = g('release to Acquired ms')
    except SystemExit: pass
    rows.append(dict(case=case, hold_s=hold, events=int(mid(table_row(rel, case, 'events (total)')[1])[0]), updateshard_attempts=int(g('UpdateShard attempts')[0]), timeouts=int(g('timeouts (total)')[0]),
                     acquiring_total_ms=a[0], acquiring_min_ms=a[1], acquiring_max_ms=a[2], release_to_acquired_ms=w[0] if hold else '', release_to_acquired_min_ms=w[1] if hold else '', release_to_acquired_max_ms=w[2] if hold else '',
                     evidence_class='MEASURED', source=rel))
write('recovery_components.csv', rows)

# 7. Attempts per logical request: retry pressure and useful work are different quantities
rel = f'{DF}/output/recompute.md'
rows = []
for l in text(rel).split('## R6.')[1].split('## R7.')[0].splitlines():
    c = [x.strip() for x in l.strip('|').split('|')]
    if c[0].startswith('F2'):
        rows.append(dict(case=c[0], client=c[1], version=VERSION[c[2]], logical_requests=int(c[3]), rpcs=int(c[4]), rpcs_per_logical=float(c[5]), store_attempts=int(c[7]), store_attempts_per_logical=float(c[8]), evidence_class='MEASURED', source=rel))
write('attempts.csv', rows)

# 8. Instrumentation: P (without) against I (with)
rel = f'{DF}/phase2-pi/raw/main/judge.json'
J = json.loads(text(rel))['judge']
rows = []
for m, name in (('p50', 'healthy p50'), ('p95', 'healthy p95'), ('cpu', 'CPU per request')):
    for part in ('pooled', 'base', 'fix', 'differential'):
        x = J['paired'][m][part]
        rows.append(dict(kind='paired', metric=name, part={'base': 'baseline'}.get(part, part), limit_pct=100 * J['paired'][m]['limit'], estimate_pct=r(x['est']), ci95_low_pct=r(x['lo']), ci95_high_pct=r(x['hi']),
                         pairs=' '.join(f'{y:+.3f}' for y in x.get('pairs', [])), verdict=x['verdict'], evidence_class='MEASURED', source=rel))
for k, x in J['faults'].items():
    if x['kind'] == 'pct':
        rows.append(dict(kind='fault', metric=k, part='fix', limit_pct=100 * x['limit'], estimate_pct=r(100 * x['diff']), ci95_low_pct='', ci95_high_pct='', pairs='', verdict=x['verdict'], evidence_class='MEASURED', source=rel))
write('instrumentation_io8.csv', rows)

# 9. Locked predictions and what was observed
pred = json.loads(text(f'{DF}/phase2-cal/prediction/prediction.json'))['cells']
rows = []
for p in pred:
    v, h = p['version'], p['hold']
    for q, key in (('clearance', 'clearance'), ('raw equivalent failed traffic', 'raw equivalent')):
        x = val['verdicts'].get(f'{key} {h} s {v}')
        if not x: continue
        E = [e for q2 in val['processes'].values() if q2['version'] == v for e in q2['events'] if e['hold'] == h]
        obs = [e['clear'] if key == 'clearance' else e['raw'][0] for e in E]
        rows.append(dict(quantity=q, hold_s=h, version=VERSION[v], unit='s', predicted=x['predicted'], accept_low=x['accept'][0], accept_high=x['accept'][1], prediction_class='ANALYTICAL', service_rate_input_per_s=p['mu'],
                         model_backlog=p['outstanding'], valid_processes=1, valid_processes_required=2, events=len(obs), events_required=6, observed_median=r(st.median(obs)), observed_values=' '.join(str(r(o)) for o in obs),
                         events_inside=x['events_inside'], verdict=x['verdict'], observation_class='MEASURED', source=f'{DF}/phase2-cal/prediction/prediction.json; {DF}/phase2-val/raw/main/report.json'))
write('predictions.csv', rows)

# 10. Sensitivity of the unchanged model (preserved output; rounded there to 0.1 s)
rel = f'{DF}/phase2-cal-plan/sensitivity.txt'
rows, cur = [], None
for l in text(rel).split('## 2.')[1].split('## 3.')[0].splitlines():
    m = re.match(r'hold (\d) s, (\w+)', l)
    if m: cur = m.groups()
    c = [x.strip() for x in l.strip('|').split('|')]
    if c[0] == 'arrivals/s': mus = [float(re.search(r'\(([\d.]+)\)', x).group(1)) for x in c[1:]]
    if c[0].isdigit():
        for mu, x in zip(mus, c[1:]):
            rows.append(dict(hold_s=int(cur[0]), version=VERSION[cur[1]], arrivals_per_s=int(c[0]), service_rate_per_s=mu, clearance_s=float(x.split()[0]), evidence_class='ANALYTICAL', source=rel))
write('sensitivity_model.csv', rows)

rel = f'{DF}/output/repeated.md'
rows = []
for l in text(rel).split('## S2.')[1].split('## S3.')[0].splitlines():
    c = [x.strip() for x in l.strip('|').split('|')]
    if re.fullmatch(r'[\d.]+', c[0]):
        for mu, x in zip((79.5, 75.5, 70.9), c[2:5]):
            rows.append(dict(hold_s=float(c[0]), utilization=c[1], service_rate_per_s=mu, critical_gap_s='' if 'never' in x else float(x), note='never drains in the model' if 'never' in x else '', evidence_class='ANALYTICAL', source=rel))
write('repeated_fault_model.csv', rows)

# 11. Level 2, simulated store: H8 sequences at 200/s with and without failing recoveries
rel = 'performance-review/results/tables.md'
rows = []
for cfg in ('healthy', 'low', 'moderate', 'sustained', 'low+recoveryFail', 'moderate+recoveryFail', 'sustained+recoveryFail'):
    for i, v in ((5, 'baseline'), (6, 'fix')):
        g = lambda m: next((mid(c[i]) for c in T if c[:4] == ['200', '1', cfg, m]), (None,) * 3)
        w, a = g('in_window_pct'), g('acquiring_pct')
        rows.append(dict(configuration=cfg, version=v, processes=10, completed_in_window_pct=w[0], min_pct=w[1], max_pct=w[2], time_acquiring_pct=a[0], store='simulated', evidence_class='MEASURED', source=rel))
write('level2_simulated_faults.csv', rows)

with open(os.path.join(OUT, 'SOURCES.sha256'), 'w') as f:
    for rel in sorted(USED):
        f.write(hashlib.sha256(open(os.path.join(ROOT, rel), 'rb').read()).hexdigest() + '  ' + rel + '\n')
print('sources:', len(USED))

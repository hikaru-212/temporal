#!/usr/bin/env python3
"""Offline check of the H8 evidence. usage: python3 -I -B verify.py [-v]

Recomputes the numbers in results.json from the raw records in evidence.tar.gz, and checks the checksums of both archives.
Needs Python 3 (tested with 3.12.3), no other package, no network, no database and no Temporal source. Nothing is extracted to disk.

Exit code 0: every check of this package passed. 1: a check failed. 2: the package is incomplete.

What a PASS means: the published numbers follow from the published records. It does not prove that the records are true,
that Temporal or the fix is correct in general, or that a rerun on another machine gives the same numbers. Results that the
study itself recorded as FAIL, INCONCLUSIVE or not valid are listed separately and stay what they are.
"""
import collections, hashlib, json, os, random, re, statistics, sys, tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
median = statistics.median


class Unavailable(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(name):
    """every file of an archive in memory: {path without the top directory: bytes}"""
    out = {}
    try:
        with tarfile.open(os.path.join(HERE, name)) as t:
            for m in t:
                top, _, rel = m.name.partition('/')
                if m.isdir():
                    continue
                if not m.isreg() or top != name.split('.')[0] or not rel or '..' in rel.split('/') or rel in out:
                    raise ValueError(f'unexpected member {m.name}')
                out[rel] = t.extractfile(m).read()
    except FileNotFoundError:
        raise Unavailable(f'{name} is missing')
    return out


class Evidence:
    def __init__(self, files):
        self.files, self.provenance = files, json.loads(files['PROVENANCE.json'])

    def text(self, name):
        if name not in self.files:
            raise Unavailable(f'{name} is not in the evidence archive')
        return self.files[name].decode(errors='replace')

    def names(self, prefix, suffix=''):
        found = sorted(f for f in self.files if f.startswith(prefix) and f.endswith(suffix))
        if not found:
            raise Unavailable(f'no {prefix}* in the evidence archive')
        return found

    def records(self, name):
        return [json.loads(l[7:]) for l in self.text(name).splitlines() if l.startswith('H8JSON ')]

    def events(self, name, **where):
        return [r for r in self.records(name) if r['test'] == 'event' and all(r[k] == v for k, v in where.items())]


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def leaves(text):
    """leaf tests only: a parent that fails because of a child is not counted"""
    result = {n: s for s, n in re.findall(r'^\s*--- (PASS|FAIL): (\S+)', text, re.M)}
    return {n: s for n, s in result.items() if not any(m.startswith(n + '/') for m in result)}


def failed(p):
    return bool(p.get('code'))


def took(x):
    return x['end'] - x['start']


# ---- correctness

def matrix(e):
    out = {}
    for v in ('baseline', 'candidate-a', 'fix'):
        x = leaves(e.text(f'correctness/matrix-{v}.log'))
        out[v] = dict(scenarios=len(x), failed=sum(s == 'FAIL' for s in x.values()))
        need(v == 'baseline' or set(x) == names, 'the versions ran different scenarios')
        names = set(x)
    return out


def classification(e):
    """the scenarios that call the retry client directly: what the caller gets, and whether the write may have been committed"""
    out = {}
    for v in ('baseline', 'candidate-a', 'fix'):
        x = {n: s for n, s in leaves(e.text(f'correctness/matrix-{v}.log')).items() if n.startswith('TestExecutionRetryableClientTaskWriteError/')}
        out[v] = dict(scenarios=len(x), failed=sum(s == 'FAIL' for s in x.values()))
    return out


def mutants(e):
    summary = dict((l.split()[1], l.split()) for l in e.text('correctness/mutants.summary').splitlines() if l.strip())
    logs = {os.path.basename(f)[:-4]: e.text(f) for f in e.names('correctness/mutants/', '.log')}
    need(set(summary) == set(logs), 'the summary and the logs name different mutations')
    caught = 0
    for name, log in logs.items():
        n = sum(s == 'FAIL' for s in leaves(log).values())
        need('build failed' not in log, f'{name} did not compile')
        need(n == int(summary[name][2]), f'{name}: {n} failing tests in the log')
        caught += n > 0
    return dict(mutations=len(logs), caught=caught)


def database(e, store):
    out = {}
    for v in ('baseline', 'candidate-a', 'fix'):
        t = e.text(f'correctness/database/{store}-{v}.log')
        x = leaves(t)
        out[v] = dict(passed=sorted(n for n, s in x.items() if s == 'PASS'), failed=sorted(n for n, s in x.items() if s == 'FAIL'))
        for n in out[v]['failed']:
            # a failure is the defect only if the write was committed and the run exists without a dispatched task
            part = t.split(f'=== RUN   {n}\n')[1].split('=== RUN')[0]
            need(re.search(r'S10 RESULT .*(continued=true|a run exists=true).* dispatched=false', part), f'{store} {v} {n}: not the defect')
            need(re.search(r'(delayed commit reply: "C.*COMMIT|\[applied\])', part), f'{store} {v} {n}: no confirmation of the commit')
            need('S10 store' in part and 'Unavailable' in part.split('S10 store')[1], f'{store} {v} {n}: attempt 1 was not uncertain')
    return out


def dispatch(e):
    """faulted writes with a held lock that were committed, and how many first tasks were not dispatched"""
    out, windows = collections.OrderedDict(), collections.defaultdict(list)

    def add(campaign, valid, version, committed, dispatched, window):
        x = out.setdefault((campaign, valid), {}).setdefault(version, dict(committed=0, not_dispatched=0))
        x['committed'] += committed
        x['not_dispatched'] += committed and not dispatched
        if valid and committed:
            windows[version].append(window)

    for f in e.names('step-a/base-', '.log') + e.names('step-a/fix-', '.log'):
        for r in e.events(f):
            if r['hold_ms'] and r['case'].startswith('F2'):
                add('Step A', True, {'base': 'baseline'}.get(r['variant'], r['variant']), r['runs_in_db'] == 1, r['dispatched'] > 0, 10)  # the test waits 10 s
    rows = [json.loads(l) for l in e.text('dispatch/faulted-writes.jsonl').splitlines()]
    process = {r['source']: r for r in rows if r['kind'] == 'process'}
    for r in rows:
        if r['kind'] == 'faulted-write':
            need((r['workflow_id'] in process[r['source']]['not_dispatched']) == (r['committed'] and r['dispatched_at'] < 0), f"{r['workflow_id']}: contradicting records")
            add(r['campaign'], r['valid'], r['version'], r['committed'], r['dispatched_at'] > 0, (r['observed_until'] - r['released']) / 1000)
    pooled = {v: {k: sum(x[v][k] for (_, valid), x in out.items() if valid) for k in ('committed', 'not_dispatched')} for v in ('baseline', 'fix')}
    invalid = {c: x for (c, valid), x in out.items() if not valid}
    return dict(pooled=pooled, campaigns={c: x for (c, valid), x in out.items() if valid}, excluded_invalid_process=invalid,
                window_s={v: [round(min(w)), round(max(w))] for v, w in windows.items()})


def no_lock(e):
    """the first attempt had already committed or aborted when the retry failed"""
    out = {}
    for v, short in (('baseline', 'base'), ('fix', 'fix')):
        x = [r for f in e.names(f'step-a/{short}-', '.log') for r in e.events(f) if r['case'] in ('F1_reply_lost', 'F2_abort')]
        out[v] = dict(workflows=sum(r['runs_in_db'] for r in x), dispatched=sum(r['dispatched'] > 0 for r in x))
    return out


# ---- healthy path

def interval(d, rounds=10000):
    """95% bootstrap interval of the median, with the method and seed of the study"""
    g = random.Random(14066)
    m = sorted(median(g.choices(d, k=len(d))) for _ in range(rounds))
    return [m[int(.025 * rounds)], m[int(.975 * rounds) - 1]]


def paired(a, b, digits):
    d = [y - x for x, y in zip(a, b)]
    return dict(difference=round(median(d), digits), ci95=[round(x, digits) for x in interval(d)])


def microbenchmark(e):
    rows = collections.defaultdict(dict)
    for v, rep, bench, ns, allocs in re.findall(r'^(\S+) (\d+) Benchmark(\S+?)-\d+\s+\d+\s+([\d.]+) ns/op.*?(\d+) allocs/op', e.text('healthy/level1.txt'), re.M):
        rows[bench][v, int(rep)] = float(ns), int(allocs)
    out = {}
    for bench in ('H8RetryClient/AddHistoryTasks/Success', 'H8RetryClient/UpdateWorkflowExecution/Success'):
        x = rows[bench]
        reps = sorted({r for _, r in x})
        a, b = ([x[v, r][0] for r in reps] for v in ('base', 'fix'))
        out[bench] = dict(pairs=len(reps), baseline_ns=round(median(a), 1), fix_ns=round(median(b), 1), **paired(a, b, 2),
                          allocations=sorted({x[k][1] for k in x}))
    return out


def postgres_healthy(e):
    def quantile(v, p):
        return sorted(v)[min(len(v) - 1, int(p * len(v)))]

    x = collections.defaultdict(lambda: collections.defaultdict(list))
    for v in ('base', 'fix', 'aa'):
        for f in e.names(f'step-a/{v}-', '.log'):
            R = {r['test']: r for r in e.records(f) if r['test'] in ('healthy', 'capacity')}
            ms = [p['end'] - p['at'] for p in R['healthy']['probes'] if not p.get('err')]
            need(len(ms) == len(R['healthy']['probes']), f'{f}: a request failed without a fault')
            x['p50_ms'][v].append(quantile(ms, .5))
            x['p99_ms'][v].append(quantile(ms, .99))
            x['throughput_per_s'][v].append(R['capacity']['ok_per_s'])
    return {m: dict(pairs=len(g['fix']), baseline=round(median(g['base']), 1), fix=round(median(g['fix']), 1), fix_minus_baseline=paired(g['base'], g['fix'], 1),
                    aa_control=paired(g['fix'], g['aa'], 1)) for m, g in x.items()}


# ---- availability

def hold(r, shard=1, client=None):
    return [p for p in r['probes'] if p['shard'] == shard and r['sent'] <= p['at'] < r['released'] and client in (None, p['client'])]


def scope(e):
    """other requests of the faulted shard that arrived during an 8 s hold; the faulted request is not one of them"""
    out = {}
    for v, short in (('baseline', 'base'), ('fix', 'fix')):
        E = [r for f in e.names(f'scope/io8-{short}-', '.jsonl') for r in e.events(f, hold_ms=8000)]
        H = [hold(r) for r in E]
        fast = [sum(not failed(p) and p['end'] - p['at'] <= 500 for p in h) for h in H]
        stored = sum(any(not c['err'] and c['end'] <= r['released'] for c in p['creates'] or []) for r, h in zip(E, H) for p in h)
        other = [p for r in E for p in r['probes'] if p['shard'] == 2]
        need(all(p['id'] != r['workflow_id'] for r in E for p in r['probes']), 'the faulted request is among the others')
        out[v] = dict(events=len(E), arrivals=sum(map(len, H)), succeeded_within_500ms=sum(fast), per_event_pct=[round(100 * min(f / len(h) for f, h in zip(fast, H)), 1), round(100 * max(f / len(h) for f, h in zip(fast, H)), 1)],
                      committed_during_hold=stored, finally_failed=sum(failed(p) for h in H for p in h), other_shard=dict(requests=len(other), failed=sum(map(failed, other))))
    return out


def client(e):
    out = {}
    for v, f in (('baseline', 'client/V2-base.jsonl'), ('fix', 'client/V1-fix.jsonl')):
        E = e.events(f, hold_ms=8000)
        need({r['rate'] for r in E} == {50} and len(E) == 3, f'{f}: not three events at 50/s')
        x = dict(events=len(E), full_window_s=E[0]['window_ms'] / 1000)
        for c in ('raw', 'sdk'):
            H = [(r['released'], p) for r in E for p in hold(r, client=c)]
            full = [p for r in E for p in r['probes'] if p['shard'] == 1 and p['client'] == c]
            need(all(p.get('end') for p in full), f'{f}: a request has no end')
            x[c] = dict(hold_arrivals=len(H), hold_arrivals_failed=sum(failed(p) for _, p in H), succeeded_before_release=sum(not failed(p) and p['end'] <= t for t, p in H),
                        unfinished_at_release=sum(p['end'] > t for t, p in H), unfinished_then_succeeded=sum(not failed(p) and p['end'] > t for t, p in H),
                        full_window_arrivals=len(full), full_window_failed=sum(map(failed, full)), codes=sorted({p['code'] for p in full if failed(p)}))
        out[v] = x
    return out


def faulted_request(e):
    """the request whose write was made uncertain; an SDK client, not counted in AVA-2"""
    out = {}
    for v, f in (('baseline', 'client/V2-base.jsonl'), ('fix', 'client/V1-fix.jsonl')):
        E = e.events(f, hold_ms=8000)
        rows = {r['workflow_id']: r for r in map(json.loads, e.text('dispatch/faulted-writes.jsonl').splitlines()) if r['kind'] == 'faulted-write'}
        out[v] = dict(requests=len(E), first_rpc_refused=sum(r['fault']['rpcs'][0].get('code') == 'Unavailable' for r in E), finally_failed=sum(failed(r['fault']) for r in E),
                      committed=sum(rows[r['workflow_id']]['committed'] for r in E), dispatched=sum(rows[r['workflow_id']]['dispatched_at'] > 0 for r in E))
    return out


# ---- recovery

def recovery(r, attempts):
    """the steps of one recovery in ms after the request; checks their order"""
    logs = [g for g in r['logs'] if g.get('shard', 1) == 1]
    acquiring, acquired = ([g['at'] for g in logs if g['event'] == x] for x in ('acquiring', 'acquired'))
    U = [u for u in r['updates'] if u.get('shard', 1) == 1]
    need(len(acquiring) == len(acquired) == 1 and len(U) == 2, 'not one recovery with two UpdateShard calls')
    a, b = attempts[:2]
    need(a['err']['possibly_succeeded'] and not a.get('injected') and b.get('injected') and not b['err']['possibly_succeeded'], 'attempts are not uncertain, then definite')
    need(U[0]['err'] and '57014' in U[0]['err']['msg'] and not U[1]['err'], 'UpdateShard did not time out and then succeed')
    steps = [('request sent', r['sent']), ('write attempt 1 starts', a['start']), ('attempt 1 ends uncertain: connection lost at COMMIT', a['end']),
             ('attempt 2 fails definitely: rate limit (injected)', b['end']), ('shard enters Acquiring', acquiring[0]), ('UpdateShard 1 starts', U[0]['start']),
             ('UpdateShard 1 ends: timeout while waiting for the row lock', U[0]['end']), ('UpdateShard 2 starts after the backoff', U[1]['start']),
             ('old transaction commits, lock released', r['released']), ('UpdateShard 2 succeeds: new RangeID', U[1]['end']), ('shard Acquired, writes are accepted again', acquired[0])]
    need(all(x[1] <= y[1] for x, y in zip(steps, steps[1:])), 'events are out of order')
    return steps, U


def timeline(e):
    r = e.events('client/V1-fix.jsonl', index=1)[0]
    steps, U = recovery(r, r['fault']['creates'])
    refused = [p['end'] for p in r['probes'] if p['shard'] == 1 and p['client'] == 'raw' and failed(p)]
    need(U[0]['end'] <= min(refused) and max(refused) <= r['released'], 'requests were refused outside the recovery')
    steps += [('first other raw request refused', min(refused)), ('last other raw request refused', max(refused))]
    return [dict(ms=round(t - r['sent'], 1), event=n) for n, t in sorted(steps, key=lambda x: x[1])]


def lock_wait(e):
    """the 8 s holds of Step A with the fix, compared with the lock waits that PostgreSQL logged itself"""
    log = collections.defaultdict(list)
    for pid, db, ms in re.findall(r'\[(\d+)\] (\S+) LOG:  process \d+ acquired \w+ on \w+ \d+ after ([\d.]+) ms', e.text('step-a/postgres.log')):
        log[db, int(pid)].append(float(ms))
    x, n, seen = collections.defaultdict(lambda: collections.defaultdict(list)), 0, 0
    for f in e.names('step-a/fix-', '.log'):
        db = next(r['database'] for r in e.records(f) if r['test'] == 'settings')
        for r in e.events(f, case='F2_hold_8s'):
            steps, U = recovery(r, r['creates'])
            t = dict(steps)
            holders = [{h['pid'] for h in s['holders'] if h['state'] == 'idle in transaction'} for s in r['row_locks']]
            old = holders[0] & holders[1]
            need(len(old) == 1, 'the old transaction did not hold the row lock from start to end')
            waiting = [s for s in r['sessions'] if 'FOR UPDATE' in s['query'] and str(min(old)) in s['blockers'] and s['last'] >= U[1]['start']]
            need(waiting, 'the old transaction did not block UpdateShard')
            seen += any(abs(ms - took(U[1])) < 25 for ms in log[db, waiting[0]['pid']])
            n += 1
            for k, ms in (('updateshard_1_ms', took(U[0])), ('backoff_ms', U[1]['start'] - U[0]['end']), ('release_to_acquired_ms', t['shard Acquired, writes are accepted again'] - r['released']),
                          ('acquiring_total_ms', t['shard Acquired, writes are accepted again'] - t['shard enters Acquiring'])):
                x[k][f].append(ms)
    # median and range of the medians of the processes, as in the report
    out = {k: [round(median(median(v) for v in g.values()), 1), round(min(map(median, g.values())), 1), round(max(map(median, g.values())), 1)] for k, g in x.items()}
    return dict(events=n, second_wait_confirmed_by_postgresql_log=seen, **out)


def no_wait(e):
    out = {}
    for case in ('F1_reply_lost', 'F2_abort'):
        g = []
        for f in e.names('step-a/fix-', '.log'):
            g.append(median(next(a['at'] for a in r['logs'] if a['event'] == 'acquired') - next(a['at'] for a in r['logs'] if a['event'] == 'acquiring') for r in e.events(f, case=case)))
        out[case] = dict(processes=len(g), acquiring_total_ms=[round(median(g), 1), round(min(g), 1), round(max(g), 1)])
    return out


# ---- results that the study recorded as not passed; they are read, never upgraded

def predictions(e):
    t = e.text('client/report.txt').split('## Verdicts')[1]
    v = re.findall(r'^\| ((?:clearance|raw equivalent)[^|]*?) \|.*\| (PASS|FAIL|INCONCLUSIVE) \|', t, re.M)
    return {k: x for k, x in v}


def invalid_process(e):
    t = e.text('client/V3-base.judge')
    return dict(process='V3-base', validity='INVALID' if t.startswith('EXPERIMENT VALIDITY: healthy period') else 'UNKNOWN', not_run=re.findall(r'^(\S+): not run', e.text('client/report.txt'), re.M))


def gate_violation(e):
    out = {}
    for f in e.names('scope/', '.gates'):
        n = int(re.search(r'events, (\d+) violations', e.text(f)).group(1))
        out[os.path.basename(f)[:-6]] = dict(violations=n, detail=e.text(f).split('violations\n')[1].split())
        out[os.path.basename(f)[:-6]]['detail'] = ' '.join(out[os.path.basename(f)[:-6]]['detail'])
    return out


def instrumentation(e):
    j = json.loads(e.text('client/instrumentation-verdict.json'))
    return dict(verdict=j['verdict'], paired=j['paired'])


def undispatched(x):
    return len(x['failed'])


# The sentence of each result, written from the recomputed values. results.json must hold the same sentence.
SAY = {
    'COR-1': lambda x: f"{x['fix']['scenarios']} regression scenarios: {x['baseline']['failed']} fail in the baseline, {x['candidate-a']['failed']} with candidate A, {x['fix']['failed']} with the fix",
    'COR-2': lambda x: f"{x['fix']['scenarios']} of these scenarios test the error that the caller gets and its uncertainty: {x['baseline']['failed']} fail in the baseline, {x['candidate-a']['failed']} with candidate A, {x['fix']['failed']} with the fix",
    'COR-3': lambda x: f"{x['caught']} of {x['mutations']} single mutations of the fix make a regression test fail",
    'COR-4': lambda x: f"PostgreSQL, real transactions: cases with an existing run whose first task was not dispatched: {undispatched(x['baseline'])} in the baseline, {undispatched(x['candidate-a'])} with candidate A, {undispatched(x['fix'])} with the fix",
    'COR-5': lambda x: f"Cassandra, real writes, the same: {undispatched(x['baseline'])} in the baseline, {undispatched(x['candidate-a'])} with candidate A (its counterexample), {undispatched(x['fix'])} with the fix",
    'COR-6': lambda x: 'Lock held while the retry fails: first task not dispatched in the observed window for ' + ', '.join(f"{x['pooled'][v]['not_dispatched']} of {x['pooled'][v]['committed']} committed workflows {n}" for v, n in (('baseline', 'in the baseline'), ('fix', 'with the fix'))) + f" (windows of {x['window_s']['baseline'][0]} to {x['window_s']['baseline'][1]} s)",
    'COR-7': lambda x: f"First attempt already committed or aborted when the retry fails: {x['baseline']['dispatched']} of {x['baseline']['workflows']} workflows dispatched in the baseline, {x['fix']['dispatched']} of {x['fix']['workflows']} with the fix",
    'HEA-1': lambda x: 'Retry client, successful write, fix minus baseline: ' + ' and '.join(f"{b['difference']:+.2f} ns ({b['baseline_ns']} to {b['fix_ns']} ns)" for b in x.values()) + f"; allocations per write in both versions: {max(max(b['allocations']) for b in x.values())}",
    'HEA-2': lambda x: 'PostgreSQL without faults, baseline and fix: ' + ', '.join(f"{n} {x[m]['baseline']} and {x[m]['fix']} {u} (difference {x[m]['fix_minus_baseline']['difference']:+}, A/A control {x[m]['aa_control']['difference']:+})" for m, n, u in (('p50_ms', 'p50', 'ms'), ('p99_ms', 'p99', 'ms'), ('throughput_per_s', 'throughput', 'requests/s'))),
    'AVA-1': lambda x: 'The fix blocks more. Other requests to the shard during an 8 s hold that succeeded within 500 ms: ' + ', '.join(f"{x[v]['succeeded_within_500ms']} of {x[v]['arrivals']} {n}" for v, n in (('baseline', 'in the baseline'), ('fix', 'with the fix'))),
    'AVA-2': lambda x: 'Requests that arrived during an 8 s hold at 50/s and finally failed: ' + '; '.join(f"{n}: {x[v]['raw']['hold_arrivals_failed']} of {x[v]['raw']['hold_arrivals']} raw, {x[v]['sdk']['hold_arrivals_failed']} of {x[v]['sdk']['hold_arrivals']} SDK" for v, n in (('fix', 'fix'), ('baseline', 'baseline'))),
    'AVA-3': lambda x: 'The faulted requests themselves: ' + '; '.join(f"{n}: {x[v]['requests']} requests, first RPC refused {x[v]['first_rpc_refused']}, finally failed {x[v]['finally_failed']}, workflow committed {x[v]['committed']}, dispatched {x[v]['dispatched']}" for v, n in (('fix', 'fix'), ('baseline', 'baseline'))),
    'REC-1': lambda x: 'One 8 s event with the fix, ms after the request: ' + ', '.join(f'{n} {t[w]:.0f}' for t in [{y['event']: y['ms'] for y in x}] for w, n in (('shard enters Acquiring', 'Acquiring'), ('UpdateShard 1 ends: timeout while waiting for the row lock', 'UpdateShard timeout'), ('UpdateShard 2 starts after the backoff', 'next UpdateShard'), ('old transaction commits, lock released', 'lock released'), ('shard Acquired, writes are accepted again', 'Acquired'))),
    'REC-2': lambda x: f"{x['events']} events with an 8 s hold, medians: first UpdateShard {x['updateshard_1_ms'][0]:.0f} ms (timeout), backoff {x['backoff_ms'][0]:.0f} ms, Acquired {x['release_to_acquired_ms'][0]} ms after the lock release; the PostgreSQL log confirms the second lock wait in {x['second_wait_confirmed_by_postgresql_log']} of {x['events']}",
    'REC-3': lambda x: 'The same recovery without a held lock: ' + ' and '.join(f"{c['acquiring_total_ms'][0]} ms" for c in x.values()) + '. The seconds are lock waiting and backoff',
}

COMPUTE = {
    'COR-1': matrix, 'COR-2': classification, 'COR-3': mutants, 'COR-4': lambda e: database(e, 'postgres'), 'COR-5': lambda e: database(e, 'cassandra'), 'COR-6': dispatch, 'COR-7': no_lock,
    'HEA-1': microbenchmark, 'HEA-2': postgres_healthy, 'AVA-1': scope, 'AVA-2': client, 'AVA-3': faulted_request, 'REC-1': timeline, 'REC-2': lock_wait, 'REC-3': no_wait,
    'LIM-1': predictions, 'LIM-2': invalid_process, 'LIM-3': gate_violation, 'LIM-4': instrumentation,
}


def check_archive(name, want):
    files = load(name)
    with open(os.path.join(HERE, name), 'rb') as f:
        need(sha(f.read()) == want, f'{name} is not the archive of results.json')
    listed = dict(reversed(l.split('  ', 1)) for l in files['MANIFEST.sha256'].decode().splitlines())
    need(set(listed) == set(files) - {'MANIFEST.sha256'}, f'{name}: the manifest does not name exactly the files of the archive')
    for f, h in listed.items():
        need(sha(files[f]) == h, f'{name}: {f} has another checksum')
    return files


def check_provenance(e, results):
    P = {p['file']: p for p in e.provenance['files']}
    need(set(P) == set(e.files) - {'MANIFEST.sha256', 'PROVENANCE.json', 'select_evidence.py', 'LICENSE'}, 'PROVENANCE.json does not name exactly the evidence files')
    original = {}
    for p in P.values():
        need(sha(e.files[p['file']]) == p['sha256'], f"{p['file']}: other checksum than in PROVENANCE.json")
        need(p['transformation'] != 'verbatim' or p['sources'][0]['sha256'] == p['sha256'], f"{p['file']}: not verbatim")
        for s in p['sources']:
            need(original.setdefault(s['path'], s['sha256']) == s['sha256'], f"{s['path']}: two checksums")
    for r in results['results']:
        for s in r['sources']:
            need(original.get(s['path']) == s['sha256'], f"{r['id']}: source {s['path']} is not in PROVENANCE.json")
    return len(P), len(original)


def main():
    verbose, count = '-v' in sys.argv[1:], collections.Counter()

    def report(status, name, text):
        count[status] += 1
        print(f'{status:<13} {name:<6} {text}')

    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    print('CHECKS OF THIS PACKAGE\n')
    evidence = None
    for name, a in results['archives'].items():
        try:
            files = check_archive(name, a['sha256'])
            report('PASS', 'files', f'{name}: archive and {len(files) - 1} files match their checksums')
            if name == 'evidence.tar.gz':
                evidence = Evidence(files)
                report('PASS', 'files', 'provenance: {} evidence files from {} original files; the results name the same sources'.format(*check_provenance(evidence, results)))
        except Unavailable as x:
            report('UNAVAILABLE', 'files', str(x))
        except (AssertionError, ValueError, KeyError, tarfile.TarError, OSError, EOFError) as x:
            report('FAIL', 'files', f'{type(x).__name__}: {x}')
    if not set(COMPUTE) <= {r['id'] for r in results['results']}:
        report('FAIL', 'files', 'results.json lacks a result: ' + ', '.join(sorted(set(COMPUTE) - {r['id'] for r in results['results']})))
    recorded = []
    for r in results['results']:
        if r['id'] not in COMPUTE:
            recorded.append(('UNAVAILABLE', r))
            continue
        try:
            if evidence is None:
                raise Unavailable('no usable evidence archive')
            got = json.loads(json.dumps(COMPUTE[r['id']](evidence)))
            need(got == r['observed'], f'recomputed {json.dumps(got)}, results.json has {json.dumps(r["observed"])}')
        except Unavailable as x:
            report('UNAVAILABLE', r['id'], f"{r['title']}: {x}")
            continue
        except Exception as x:  # a damaged record must be a failed check, not a crash
            report('FAIL', r['id'], f"{r['title']}: {type(x).__name__}: {x}")
            continue
        if r['study_status'] == 'VALID':
            same = r['id'] in SAY and SAY[r['id']](got) == r['summary']  # a LIM result can never become a PASS
            report('PASS' if same else 'FAIL', r['id'], r['summary'] if same else 'the summary in results.json does not match the recomputed values')
        else:
            recorded.append((r['study_status'], r))
        if verbose:
            print(json.dumps(got, indent=1))
    print('\nRECORDED BY THE STUDY AS NOT PASSED OR NOT AVAILABLE HERE (unchanged by this check)\n')
    for status, r in recorded:
        print(f"{status:<13} {r['id']:<6} {r['summary']}")
    print(f"\n{count['PASS']} PASS, {count['FAIL']} FAIL, {count['UNAVAILABLE']} UNAVAILABLE in this package; "
          + ', '.join(f'{n} {s}' for s, n in collections.Counter(s for s, _ in recorded).items()) + ' recorded by the study')
    print('A PASS means that the number follows from the published records. It is not a proof that Temporal or the fix is correct.')
    return 1 if count['FAIL'] else 2 if count['UNAVAILABLE'] else 0


if __name__ == '__main__':
    sys.exit(main())

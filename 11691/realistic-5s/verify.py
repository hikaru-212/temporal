#!/usr/bin/env python3
"""usage: python3 -I -B verify.py. Offline check, Python standard library only. It checks:
1. checksums, and that no file is missing or additional  2. RESULTS.csv, EXECUTION_TRACE.md and the main figures in README.md and
FINDINGS.md follow from the raw logs  3. every run is valid (the calls were at the intended stage, the server was frozen)
4. the expectations, which were written while the first batch was running (EXPECTATIONS.txt has the original wording).
Codes: A one call in PREPARE, E two or four, E2 random freeze, B row lock, C no free connection, D 30 s deadline, N1/N2 no stall.
A failed check is printed and makes the exit code 1."""
import csv, glob, hashlib, json, os, subprocess, sys, collections
D = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, D + '/harness'); sys.dont_write_bytecode = True
import analyze
bad = 0
def ok(name, cond, detail=''):
    global bad; bad += not cond
    print(('PASS  ' if cond else 'FAIL  ') + name + (f'  [{detail}]' if detail else ''))
L = [l.split('  ', 1) for l in open(D + '/SHA256SUMS').read().splitlines()] if os.path.exists(D + '/SHA256SUMS') else []
present = {os.path.relpath(os.path.join(d, f), D) for d, _, fs in os.walk(D) for f in fs} - {'SHA256SUMS'}
ok('checksums; no file is missing or additional', present == {p for _, p in L} and all(hashlib.sha256(open(f'{D}/{p}', 'rb').read()).hexdigest() == h for h, p in L), f'{len(L)} files')
rows = analyze.rows(D + '/raw')
ok('RESULTS.csv equals the raw logs', [{k: str(v) for k, v in r.items()} for r in rows] == list(csv.DictReader(open(D + '/RESULTS.csv'))), f'{len(rows)} runs')
ok('EXECUTION_TRACE.md equals the raw logs', subprocess.run([sys.executable, '-I', '-B', D + '/harness/trace.py', D], capture_output=True).stdout == open(D + '/EXECUTION_TRACE.md', 'rb').read())
exits = [l for f in glob.glob(D + '/raw/**/runs.txt', recursive=True) for l in open(f)]
ok('every started run ended normally and is in the results', len(exits) == len(rows) and all('exit=0' in l for l in exits), f'{len(exits)} started')
ok('no run is invalid, and the independent check never failed after the server was healthy', all(r['invalid'] == 0 and r['independent_checks_failed_after_healthy'] == 0 and r['independent_checks_ok_after_healthy'] > 20 for r in rows))
G = collections.defaultdict(list)
for r in rows: G[(r['version'], r['scenario'], r['path'], r['instrumented'], r['target_calls'])].append(r)
sel = lambda **m: [r for r in rows if all(r[a] == b for a, b in m.items())]
def every(name, rs, f, d=None): ok(name, bool(rs) and all(f(r) for r in rs), f'{sum(map(bool, map(f, rs)))} of {len(rs)} runs' + (f', {d(rs)}' if d else ''))
paused = [r for r in rows if r['scenario'] in ('A', 'D', 'E', 'E2')]
every('A, D, E, E2: Docker confirmed the freeze, which lasted 6.0 to 6.2 s', paused, lambda r: r['server_paused_confirmed'] is True and 6000 <= r['stall_ms'] <= 6200)
every('A, D, E: every target waited in PREPARE of UPDATE shards, both at the start and 5.5 s into the stall', [r for r in rows if r['scenario'] in ('A', 'D', 'E')],
      lambda r: r['stages_waiting_at_start'] == r['stages_waiting_at_5_5s'] == f"UPDATE_SHARD.PREPARE={r['target_calls']}")
every('A, B, C, E, E2: the deadline expired 5.0 s after the call began', [r for r in rows if r['scenario'] in 'A B C E E2'.split()], lambda r: 4.99 <= r['first_expiry_after_call_start_s'] <= 5.05 and r['deadlines_expired'] >= r['target_calls'])
every('A, E, E2: no call returned at its deadline; all returned after the resume', [r for r in rows if r['scenario'] in 'A E E2'.split()], lambda r: r['returned_before_resume'] == 0 and r['returned_after_resume'] >= r['target_calls'])
M = dict(version='main'); I = dict(version='main', instrumented=True)
every('A main: one ErrBadConn, one pool replaced, no unrelated call failed for lack of a pool', sel(scenario='A', **I), lambda r: (r['badconn_in_converterror'], r['pools_removed'], r['refreshes_throttled'], r['unrelated_failed_no_pool']) == (1, 1, 0, 0))
E_ = sel(scenario='E', **I)
every('E main: every target ended as ErrBadConn; a second refresh came within 1 s and was throttled', E_, lambda r: r['badconn_in_converterror'] == r['target_calls'] and r['forced_gap_first_to_second_ms'] < 1000 and r['refreshes_throttled'] > 0)
every('E main: there was no pool for 0.9 to 1.1 s, and unrelated calls failed on a healthy server', E_, lambda r: 900 <= r['no_pool_longest_ms'] <= 1100 and r['unrelated_failed_no_pool'] > 0,
      lambda rs: f"{min(r['no_pool_longest_ms'] for r in rs)}-{max(r['no_pool_longest_ms'] for r in rs)} ms, {min(r['unrelated_failed_no_pool'] for r in rs)}-{max(r['unrelated_failed_no_pool'] for r in rs)} failures")
E2 = sel(scenario='E2', **I)
prep = lambda r: int(dict(x.split('=') for x in r['stages_waiting_at_start'].split()).get('UPDATE_SHARD.PREPARE', 0))
every('E2 main: the number of ErrBadConn equals the number of calls in PREPARE of UPDATE shards at the freeze', E2, lambda r: r['badconn_in_converterror'] == prep(r), lambda rs: f'{[prep(r) for r in rs]}')
every('E2 main: unrelated calls failed for lack of a pool if, and only if, two or more calls were in that stage', E2, lambda r: (r['unrelated_failed_no_pool'] > 0) == (prep(r) >= 2), lambda rs: f"outage in {sum(r['unrelated_failed_no_pool'] > 0 for r in rs)}")
P = sel(version='main', instrumented=False)
ok('E2 main without proxy and without observation points: at least one run had the outage', any(r['unrelated_failed_no_pool'] > 0 for r in P), f"outage in {sum(r['unrelated_failed_no_pool'] > 0 for r in P)} of {len(P)} runs")
every('B: PostgreSQL answered with 57014 before the lock was released; no refresh', sel(scenario='B', **M), lambda r: r['sqlstates_in_converterror'] == '57014' and r['returned_before_resume'] >= r['target_calls'] and r['badconn_in_converterror'] == r['forced_reconnects'] == 0)
every('C: the calls ended at the deadline without a connection; no refresh', sel(scenario='C', **M), lambda r: 'context deadline exceeded' in r['target_results'] and r['returned_before_resume'] >= r['target_calls'] and r['badconn_in_converterror'] == r['forced_reconnects'] == 0)
every('D: with 30 s, every call succeeded after the same stall; no refresh', sel(scenario='D', **M), lambda r: r['target_results'] == json.dumps({'ok': r['target_calls']}) and r['forced_reconnects'] == 0 and r['unrelated_failed'] == 0)
every('N1, N2 (no stall): no failure, no refresh', sel(scenario='N1', **M) + sel(scenario='N2', **M), lambda r: r['forced_reconnects'] == 0 and r['unrelated_failed'] == 0 and r['deadlines_expired'] == 0)
every('#11730, E: one pool replaced, the other refreshes throttled, no unrelated call failed for lack of a pool', sel(version='11730', scenario='E'), lambda r: r['pools_removed'] == 1 and r['refreshes_throttled'] > 0 and r['unrelated_failed_no_pool'] == 0)
for v in ('13763', 'both'):
    every(f'{v}, E: ErrBadConn still arrived, but no refresh was forced and no unrelated call failed', sel(version=v, scenario='E'), lambda r: r['badconn_in_converterror'] == r['target_calls'] and r['forced_reconnects'] == r['pools_removed'] == r['unrelated_failed'] == 0)
every('patched versions, E2: no unrelated call failed for lack of a pool', [r for r in rows if r['version'] != 'main' and r['scenario'] == 'E2'], lambda r: r['unrelated_failed_no_pool'] == 0)
# the rows of the two main tables and some other figures, as they must stand in the documents
def span(rs, c, f=1, d=0): a, b = (f'{g(r[c] for r in rs) * f:.{d}f}' for g in (min, max)); return a if a == b else f'{a}–{b}'
inst = lambda v, s, p='ShardManager', k=4: [r for r in rows if (r['version'], r['scenario'], r['path'], r['target_calls'], r['instrumented']) == (v, s, p, k, True)]
def gone(rs): m = max(r['no_pool_longest_ms'] for r in rs); return 'none' if not m else span(rs, 'no_pool_longest_ms', 1e-3, 2) + ' s' if m > 500 else span(rs, 'no_pool_longest_ms') + ' ms'
readme, findings = (open(f'{D}/{n}', encoding='utf-8').read() for n in ('README.md', 'FINDINGS.md')); want = []
for v, name in (('main', 'main'), ('11730', 'main + #11730'), ('13763', 'main + #13763'), ('both', 'main + both')):
    e, h, n = inst(v, 'E'), inst(v, 'E', 'History shard'), inst(v, 'E2', k=20); t = e + h + n; f = span(e, 'unrelated_failed')
    want.append((readme, f"| {name} | {len(e)} | {gone(e)} | {f if f == '0' else f + ' per run'} |"))
    want.append((findings, f"| {name} | {len(e)} runs: {gone(e)} | {len(h)} runs: {gone(h)} | {len(n)} runs: {gone(n)} | {sum(r['unrelated_failed'] for r in t):,} of {sum(r['unrelated_calls_after_healthy'] for r in t):,} |"))
two, h, n = inst('main', 'E', k=2), inst('main', 'E', 'History shard'), inst('main', 'E2', k=20); seen = [r for r in rows if r['instrumented'] and r['scenario'] in ('A', 'E', 'E2')]
re_ = [r['slowest_reacquire_after_healthy_ms'] for r in h]; gap = [r['forced_gap_first_to_second_ms'] for r in rows if r['forced_gap_first_to_second_ms'] != '']
want += [(findings, f"| A. One call in PREPARE | {len(inst('main', 'A', k=1))} | 1.05–1.07 s late | `driver.ErrBadConn` | replaced once, missing for {gone(inst('main', 'A', k=1))} | 0 |"),
         (findings, f"missing for {gone(two)} | {span(two, 'unrelated_failed')} per run |"), (findings, f"missing for {gone(h)} | {span(h, 'unrelated_failed')} per run |"),
         (findings, f"for {span(n, 'badconn_in_converterror').replace('–', ' to ')} of 20 calls | missing for {gone(n)} | {span(n, 'unrelated_failed')} per run |"),
         (findings, f"{sum(r['badconn_in_converterror'] for r in seen)} of {sum(r['target_calls'] if r['scenario'] != 'E2' else prep(r) for r in seen)} calls at this stage"),
         (findings, f'{min(gap):.0f} to {max(gap):.0f} ms later'), (findings, f'{min(re_) / 1e3:.1f} to {max(re_) / 1e3:.1f} s after PostgreSQL had'), (findings, f'more than 2.6 s in {sum(x > 2600 for x in re_)} of {len(re_)} runs'),
         (findings, f"{span([r for r in P if r['unrelated_failed']], 'unrelated_failed')} in {sum(r['unrelated_failed'] > 0 for r in P)} runs, 0 in {sum(r['unrelated_failed'] == 0 for r in P)}"),
         (readme, f"{sum(r['unrelated_failed'] > 0 for r in P)} of {len(P)} runs"), (readme, f'{min(re_) / 1e3:.1f} to {max(re_) / 1e3:.1f} s to get it back')]
# Documentation-only cohort check: first reacquisition of each unrelated shard per run.
unrelated_recovery = []
for path in sorted(glob.glob(D + '/raw/baseline/hist-main-E-k4-r*.jsonl.gz')):
    events = [json.loads(line) for line in analyze.lines(path)]
    healthy = next(e['t_ms'] for e in events if e['kind'] == 'database_healthy')
    acquired = {}
    for e in events:
        if e['kind'] == 'log' and e['d']['msg'] == 'Acquired shard' and e['t_ms'] > healthy:
            shard = str(e['d'].get('tag_shard-id'))
            if shard in ('41', '42', '43'):
                acquired.setdefault(shard, e['t_ms'] - healthy)
    assert len(acquired) == 3, path
    unrelated_recovery.append(max(acquired.values()))
cohort_span = f'{min(unrelated_recovery) / 1000:.3f} to {max(unrelated_recovery) / 1000:.3f} s'
want += [(readme, 'Across all seven shards (four targets and unrelated shards 41–43)'),
         (findings, 'Across all seven shards (four targets and unrelated shards 41–43)'),
         (readme, f'Among unrelated shards alone, the slowest needed {cohort_span}'),
         (findings, f'Among unrelated shards 41–43 alone, the slowest needed {cohort_span} after recovery, more than 2.6 s in {sum(x > 2600 for x in unrelated_recovery)} of {len(unrelated_recovery)} runs')]
missing = [w for doc, w in want if w not in doc]
ok('the tables and main figures in README.md and FINDINGS.md follow from the raw logs', not missing, f'{len(want)} passages' + (f'; not found: {missing}' if missing else ''))
print(f'\n{len(rows)} runs; {"all checks passed" if not bad else str(bad) + " CHECKS FAILED"}'); sys.exit(bad > 0)

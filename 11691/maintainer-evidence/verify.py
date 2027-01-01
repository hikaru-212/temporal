#!/usr/bin/env python3
"""Two different checks. Both need Python 3 (tested with 3.12.3) and nothing else, and write nothing.

1. THE ARCHIVE:  python3 -I -B verify.py [-v]
   The files of this package do not change, so everything must match exactly. Recomputes every result in results.json from the
   raw logs of all probe runs, and checks the logs against the probe, each other and the PostgreSQL log. A log with an unknown,
   damaged or repeated line fails. Also checks the tables and the sentences with measured numbers in README.md and FINDINGS.md
   (see phrases()); other text is not checked.

2. YOUR OWN RUNS:  python3 -I -B verify.py --compare run.log
   The numbers of a new run depend on the machine, so only its behavior is compared with this study:
   AS EXPECTED   as in this study
   RARE          one new pool with pgx, without #13763: this study saw it in few runs and does not know the cause
   DIFFERENT     not seen in this study. That does not mean wrong: it may be a limit of this study
   INVALID       damaged, repeated or impossible records, or no calls: this log cannot be compared

Exit code 0: every check passed, or every run is AS EXPECTED or RARE. 1: a check failed, or a run is DIFFERENT or INVALID.
2: a file is missing, or wrong usage.

A PASS means that the published numbers follow from the published logs. It does not prove that the logs are true, that
either pull request is correct in general, or that another machine gives the same numbers.
"""
import collections, datetime, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERSIONS = ('main', '11730', '13763', 'both')
NAMES = {'main': 'main', '11730': 'main + #11730', '13763': 'main + #13763', 'both': 'main + both'}
PLUGINS = {'postgres12': 'lib/pq', 'postgres12_pgx': 'pgx'}
COMPLETE = ('runs', 'repeat-all', 'repeat-main', 'reproduce-quick', 'reproduce-rerun', 'pgx-logged')  # the whole test output was kept
COUNTED = ('logged-errors', 'logged-errors-rerun')  # only the result lines and the counted errors were kept
NO_POOL = 'UpdateShard: failed to start transaction: no usable database connection found'
BAD = 'driver: bad connection'
# The texts of all other logged errors. None of them is a connection error for ConvertError, so none asks for a refresh.
OTHER = re.compile(r'(timeout: )?(context already done: )?context deadline exceeded|sql: no rows in result set|pq: canceling statement due to user request \(57014\)'
                   r'|failed to connect to `user=temporal database=\w+`: 127\.0\.0\.1:5432 \(127\.0\.0\.1\): (failed SASL auth|failed to receive message|failed to write startup message|dial error)'
                   r': timeout: (context deadline exceeded|dial tcp 127\.0\.0\.1:5432: i/o timeout)')
PGX_SEEN = 1  # the most new pools in any pgx run of this package. An observation, not a rule for pgx
UNIT_TESTS = {'unpatched': {'TestTxExecuteCommitAfterContextDone': 'FAIL', 'TestDatabaseHandleThrottledForcedReconnectKeepsPool': 'FAIL'},
              '11730': {'TestDatabaseHandleThrottledForcedReconnectKeepsPool': 'PASS'},
              '13763': {'TestTxExecuteCommitAfterContextDone': 'PASS', 'TestDatabaseHandleConvertErrorContext': 'PASS'}}


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def read(name):
    with open(os.path.join(HERE, name), 'rb') as f:
        return f.read()


def text(name):
    return read(name).decode()


def load(name):
    def no_repeats(pairs):
        need(len(dict(pairs)) == len(pairs), f'{name}: a key occurs twice')
        return dict(pairs)
    return json.loads(text(name), object_pairs_hook=no_repeats)


def when(s):
    return datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')


# ---- reading the logs

def parse(log, version=None, complete=True):
    """One record per probe run, and the lines that are not known. A damaged, repeated or impossible record is an error.

    Two header styles occur: 'TIME version=V plugin=P' and '## V TIME'. version: for the one log that has no header.
    complete=False: a log of which only the result lines and the counted errors were kept."""
    runs, unknown, lines = [], [], log.splitlines()

    def start(version, time, plugin):
        runs.append(dict(version=version, start=time, plugin=plugin, kinds={}, handle={}, context={}))

    def once(n, **values):
        need(runs, f'line {n}: before the header of the first run')
        for key, value in values.items():
            need(key not in runs[-1], f'line {n}: a second "{key}" in one run')
            runs[-1][key] = value

    def count(n, kind, key, number):
        need(runs, f'line {n}: before the header of the first run')
        need(key not in runs[-1][kind], f'line {n}: the same error is counted twice')
        need(int(number) > 0, f'line {n}: an error with the count 0')
        runs[-1][kind][key] = int(number)

    if version:
        start(version, None, None)
    for n, line in enumerate(lines, 1):
        if m := re.fullmatch(r'(\S+Z) version=(\S+) plugin=(\S+)(?: load=[\d.]+)?', line):
            start(m[2], m[1], m[3])
        elif m := re.fullmatch(r'## (\S+)(?: (\S+Z))?', line):
            start(m[1], m[2], None)
        elif re.fullmatch(r'=== RUN\s+TestProbeExpiredDeadlines', line):
            once(n, began=True)
        elif m := re.fullmatch(r'.*\bPROBE (\S+): (\d+) calls with a short deadline; of (\d+) calls without, (\d+) failed; pool replaced (-?\d+) times in 15 s', line):
            once(n, short=int(m[2]), calls=int(m[3]), failed=int(m[4]), new_pools=int(m[5]))
            need(runs[-1]['plugin'] in (None, m[1]), f'line {n}: the header says {runs[-1]["plugin"]}, the probe ran {m[1]}')
            runs[-1]['plugin'] = m[1]
        elif m := re.fullmatch(r'.*\bPROBE\s+(\d+) x (.+)', line):
            count(n, 'kinds', m[2], m[1])
        elif 'PROBE' in line:
            need(False, f'line {n}: a damaged result line')
        elif m := re.fullmatch(r'\s+(\d+) CE (.+)', line):
            count(n, 'handle', m[2], m[1])
        elif m := re.fullmatch(r'\s+(\d+) CEC conn-error (true|false) ctx-ended (true|false) \| (.+)', line):
            count(n, 'context', (m[2] == 'true', m[3] == 'true', m[4]), m[1])
        elif m := re.fullmatch(r'--- (PASS|FAIL): TestProbeExpiredDeadlines \(([\d.]+)s\)', line):
            once(n, result=m[1], seconds=float(m[2]))
        elif line == 'PASS':
            once(n, passed=True)
        elif m := re.fullmatch(r'exit (\d+)', line):
            once(n, exit=int(m[1]))
        elif not (re.fullmatch(r'ok\s+go\.temporal\.io/server/common/persistence/tests\s+[\d.]+s', line) or n == 1 and line.startswith('# ') or n == len(lines) and line == 'done'):
            unknown.append(f'line {n}: {line}')

    need(runs, 'no probe run in this log')
    seen = set()
    for i, r in enumerate(runs, 1):
        who = f'run {i} ({r["version"]})'
        need(r['version'] in VERSIONS, f'{who}: unknown version')
        need('calls' in r, f'{who}: no result line. Did the build fail?')
        need(r['plugin'] in PLUGINS, f'{who}: unknown plugin {r["plugin"]}')
        need(not complete or r.get('began') and r.get('passed') and r.get('result') == 'PASS', f'{who}: the output of the test is not complete')
        need(r.get('exit', 0) == 0, f'{who}: exit code {r.get("exit")}')
        need(r['short'] > 0 and r['calls'] > 0, f'{who}: no calls, so nothing was measured')
        need(r['failed'] <= r['calls'] and r['new_pools'] >= 0, f'{who}: impossible counts')
        need(sum(r['kinds'].values()) == r['failed'], f'{who}: the error texts do not add up to the failed calls')
        need(r['start'] is None or (r['start'], r['version']) not in seen, f'{who}: the same run occurs twice')
        seen.add((r['start'], r['version']))
    return runs, unknown


def archive(name):
    """the runs of one log of this package. Every line must be known"""
    runs, unknown = parse(text(f'results/{name}.log'), 'main' if name == 'repeat-main' else None, name in COMPLETE)
    need(not unknown, f'{name}.log: {len(unknown)} unknown lines, the first is {unknown[:1]}')
    need(all('exit' in r for r in runs) or name in ('repeat-main', 'logged-errors-rerun'), f'{name}.log: a run without exit code')
    return [dict(r, log=name) for r in runs]


def every_run():
    return [r for name in COMPLETE + COUNTED for r in archive(name)]


def of(plugin, runs):
    return [r for r in runs if r['plugin'] == plugin]


def group(runs):
    out = {}
    for v in VERSIONS:
        x = [r for r in runs if r['version'] == v]
        if x:
            out[v] = dict(runs=len(x), failed=[r['failed'] for r in x], calls=[r['calls'] for r in x], new_pools=[r['new_pools'] for r in x])
    return out


def expected(r):
    """does this study expect failed calls, and new pools?"""
    pq = r['plugin'] == 'postgres12'
    return pq and r['version'] == 'main', pq and r['version'] in ('main', '11730')


def as_published(runs):
    """the published behavior, for every single run"""
    for r in runs:
        fails, pools = expected(r)
        need((r['failed'] > 0) == fails, f"{r['log']}.log, {r['version']}, {r['plugin']}: {r['failed']} failed calls")
        need((r['new_pools'] > 0) == pools or r['plugin'] == 'postgres12_pgx' and r['new_pools'] <= PGX_SEEN and r['version'] in ('main', '11730'),
             f"{r['log']}.log, {r['version']}, {r['plugin']}: {r['new_pools']} new pools")
    return runs


def probe():
    """the constants in the source of the probe"""
    src = text('probe/deadline_pool_test.go')
    c = lambda pattern: int(re.search(pattern, src)[1])
    low, span = c(r'time\.Duration\((\d+)\+'), c(r'r\.Intn\((\d+)\)')
    need('attempts-notDone-1)' in src, 'the probe counts new pools in another way')
    return dict(seconds=c(r'Add\((\d+) \* time\.Second\)'), callers=c(r'id := int32\(1\); id <= (\d+); id\+\+ \{\n\t\twg'),
                short_deadline_callers=c(r'if id <= (\d+) \{\n\t\t\t\t\tctx, cancel'), pool=c(r'cfg\.MaxConns, cfg\.MaxIdleConns = (\d+)'), deadline_us=[low, low + span],
                pause_ms=c(r'\{\}\), (\d+)\*time\.Millisecond'), short_pause_ms=c(r'pause = (\d+) \* time\.Millisecond'))


def possible(runs):
    """counts that the probe cannot exceed"""
    c = probe()
    for r in runs:
        need(r['short'] <= c['short_deadline_callers'] * (c['seconds'] * 1000 // c['short_pause_ms'] + 1), 'more short calls than the pauses allow')
        need(r['calls'] <= (c['callers'] - c['short_deadline_callers']) * (c['seconds'] * 1000 // c['pause_ms'] + 1), 'more calls than the pauses allow')
        need(r['new_pools'] <= c['seconds'] + 1, 'more new pools than one per second')  # sessionRefreshMinInternal = 1 s
        need('seconds' not in r or c['seconds'] <= r['seconds'] <= c['seconds'] + 5, 'a run of the wrong length')
    return c


# ---- results

def inventory():
    """all probe runs of this package: none is listed twice, and none overlaps another"""
    runs = every_run()
    same = collections.Counter(tuple(r[k] for k in ('version', 'plugin', 'short', 'calls', 'failed', 'new_pools')) for r in runs)
    need(max(same.values()) == 1, 'two runs have the same version and the same counts')
    for name in COMPLETE:
        times = [r['start'] for r in runs if r['log'] == name]
        need(None in times or times == sorted(times), f'{name}.log: the runs are not in the order of their times')
    timed = sorted((when(r['start']), int(r['seconds'])) for r in runs if r['start'])
    need(all((b[0] - a[0]).total_seconds() >= a[1] for a, b in zip(timed, timed[1:])), 'two runs overlap')
    return dict(runs=len(runs), by_log=dict(collections.Counter(r['log'] for r in runs)), by_plugin=dict(collections.Counter(r['plugin'] for r in runs)))


def order():
    """the 16 runs of the study: complete, one at a time, each version once per round"""
    runs = archive('runs')
    need(text('results/runs.log').endswith('\ndone\n'), 'the series did not reach its end')
    for a, b in zip(runs, runs[1:]):
        need((when(b['start']) - when(a['start'])).total_seconds() >= int(a['seconds']), 'two runs overlap')
    rounds = [[r['version'] for r in runs[i:i + 4]] for i in range(0, len(runs), 4)]
    need(all(sorted(r) == sorted(VERSIONS) for r in rounds), 'a round without all four versions')
    return dict(runs=len(runs), rounds=rounds, plugins=[sorted({r['plugin'] for r in runs[i:i + 4]}) for i in range(0, len(runs), 4)])


def libpq():
    return group(as_published(of('postgres12', archive('runs'))))


def pgx():
    runs = as_published(of('postgres12_pgx', archive('runs')))
    need(not any(r['new_pools'] for r in runs), 'a new pool in the pgx runs of the study')
    return group(runs)


def errors():
    """the error text of every failed call in every run"""
    runs = as_published(every_run())
    kinds, by_log = collections.Counter(), collections.Counter()
    for r in runs:
        kinds.update(r['kinds'])
        by_log[r['log']] += r['failed']
    need(set(kinds) == {NO_POOL}, f'other errors: {set(kinds) - {NO_POOL}}')
    return dict(runs=len(runs), failed=sum(kinds.values()), failed_by_log=dict(by_log), texts=len(kinds))


def refreshes(r):
    """(connection errors that reach ConvertError and ask for a refresh, connection errors that #13763 stops before that)"""
    who = f"{r['log']}.log, {r['version']}"
    need(r['handle'], f'{who}: no logged error')
    need(bool(r['context']) == (r['version'] == '13763'), f'{who}: the state of the context must be logged with #13763, and only there')
    texts = set(r['handle']) | {t for _, _, t in r['context']}
    need(all(t == BAD or OTHER.fullmatch(t) for t in texts), f'{who}: an unexpected error, {sorted(t for t in texts if t != BAD and not OTHER.fullmatch(t))}')
    asked = r['handle'].get(BAD, 0)
    need(r['new_pools'] <= asked, f'{who}: more new pools than connection errors')
    stopped, rest = 0, collections.Counter()
    for (connection, ended, t), n in r['context'].items():
        need(connection == (t == BAD), f'{who}: "{t}" is logged as the wrong kind of error')
        need(ended or not connection, f'{who}: a connection error while the context of the caller had not ended')
        if connection:
            stopped += n
        else:
            rest[t] += n
    if r['version'] == '13763':
        need(asked == 0, f'{who}: a connection error reached the refresh')
        # what is not a connection error must go on to ConvertError unchanged
        need(rest == r['handle'], f'{who}: the two log points disagree')
    return asked, stopped


def logged(name='logged-errors'):
    """the extra runs that print each error which reaches the database handle"""
    runs = {r['version']: r for r in as_published(archive(name))}
    need(list(runs) == ['main', '13763'] and len(archive(name)) == 2, 'not one run of main and one with #13763')
    main, fixed = runs['main'], runs['13763']
    need(set(main['kinds']) == {NO_POOL}, f'main: other errors: {set(main["kinds"])}')
    asked, stopped = refreshes(fixed)
    return dict(pr13763=dict(connection_errors=asked + stopped, after_context_ended=stopped, texts=sorted({t for c, _, t in fixed['context'] if c}), reached_refresh=asked,
                             new_pools=fixed['new_pools'], failed=fixed['failed'], calls=fixed['calls']),
                main=dict(connection_errors=refreshes(main)[0], new_pools=main['new_pools'], failed=main['failed'], calls=main['calls']))


def logged_again():
    return logged('logged-errors-rerun')


def repeats():
    return dict(all_versions=group(as_published(archive('repeat-all'))), main=group(as_published(archive('repeat-main'))))


def rerun():
    runs = as_published(archive('reproduce-quick') + archive('reproduce-rerun'))
    return dict(libpq=group(of('postgres12', runs)), pgx=group(of('postgres12_pgx', runs)))


def every_pgx():
    """pgx over all runs, and what the logged pgx runs show"""
    runs = as_published(of('postgres12_pgx', every_run()))
    log = archive('pgx-logged')
    need(max(r['new_pools'] for r in runs) == PGX_SEEN, 'PGX_SEEN is not the largest number in the logs')
    return dict(runs=len(runs), failed=sum(r['failed'] for r in runs), calls=sum(r['calls'] for r in runs), replaced=[[r['log'], r['version'], r['new_pools']] for r in runs if r['new_pools']],
                runs_without_13763=sum(r['version'] in ('main', '11730') for r in runs), logged_runs=len(log), logged_connection_errors=sum(sum(refreshes(r)) for r in log))


def database():
    """the PostgreSQL logs show no problem of the server. Also: how far they reach"""
    out = {}
    for name, runs in (('postgres-runs', archive('runs')), ('postgres-repeat', archive('repeat-all'))):
        log = text(f'results/{name}.log')
        need(log.count('PostgreSQL init process complete; ready for start up.') == 1, f'{name}: not exactly one initialization')
        live = log.split('PostgreSQL init process complete; ready for start up.')[1]
        need(live.count('database system is ready to accept connections') == 1, f'{name}: not exactly one start')
        times = [t.replace(' ', 'T') + 'Z' for t in re.findall(r'^(\S+ \S+)\.\d+ UTC \[\d+\] ', live, re.M)]
        ready = re.search(r'(\S+ \S+)\.\d+ UTC \[\d+\] LOG:  database system is ready', live)[1].replace(' ', 'T') + 'Z'
        need(when(ready) <= min(when(r['start']) for r in runs), f'{name}: a run began before the server was ready')
        levels = collections.Counter(re.findall(r'UTC \[\d+\] (\w+):  ', live))
        need(not set(levels) & {'FATAL', 'PANIC', 'WARNING'}, f'{name}: {dict(levels)}')
        need(not re.search(r'terminated|crash|recovery|shutdown|shutting down', live), f'{name}: the server stopped or recovered')
        errs = collections.Counter(re.findall(r'ERROR:  (.+)', live))
        need(set(errs) <= {'canceling statement due to user request'}, f'{name}: {dict(errs)}')
        known = re.compile(r'\S+ \S+ UTC \[\d+\] (LOG:  (starting PostgreSQL .+|listening on .+|database system was shut down at .+|database system is ready to accept connections|PID \d+ in cancel request did not match any process)'
                           r'|ERROR:  canceling statement due to user request|STATEMENT:  .+)|\t (SET|WHERE) .+|')
        strange = [x for x in live.splitlines() if not known.fullmatch(x)]
        need(not strange, f'{name}: unknown lines, the first is {strange[:1]}')
        out[name] = dict(version=re.search(r'starting PostgreSQL (\S+)', live)[1], fatal_or_panic=0, cancelled_statements=sum(errs.values()), last_entry=max(times),
                         runs_started_after_last_entry=sum(when(r['start']) > when(max(times)) for r in runs))
    # The log alone does not prove that it covers the last runs, because it has no entry from them. The script shows when it was copied.
    script = text('results/runner/run.sh')
    steps = [script.rindex('do one $v postgres12_pgx; done'), script.index('docker logs '), script.index('docker stop '), script.index('echo done ')]
    need(steps == sorted(steps) and script.count('docker logs ') == 1, 'run.sh did not copy the log after the last run and before it stopped the server')
    return out


def plausible():
    """all counts are possible for the probe and the one-second limit"""
    runs = every_run()
    c = possible(runs)
    return dict(runs=len(runs), runs_with_duration=sum('seconds' in r for r in runs), **c)


def builds():
    """the four binaries: different code, same drivers, and the patched sources as listed in probe/"""
    info, log = text('results/build-info.txt'), text('results/build.log')
    deps, out = set(), {}
    for part in info.split('## ')[1:]:
        v, digest = re.match(r'(\S+) sha256 ([0-9a-f]{64})', part).groups()
        need(v not in out, f'{v}: listed twice')
        m = re.search(rf'^{v} ([0-9a-f]{{16}}) db_handle\.go ([0-9a-f]{{16}})$', log, re.M)
        need(m and digest.startswith(m[1]), f'{v}: another binary than the one in the build log')
        source = re.search(rf'^([0-9a-f]{{64}})  {v}/common/persistence/sql/sqlplugin/db_handle\.go$', text('probe/tested-sources.sha256'), re.M)
        need(source and source[1].startswith(m[2]), f'{v}: another db_handle.go than the one in the build log')
        out[v] = digest
        deps.add((re.search(r'^go go(\S+)', part, re.M)[1],) + tuple(re.search(rf'{d}\s+v(\S+)', part)[1] for d in ('lib/pq', 'pgx/v5', 'sqlx')))
    need(set(out) == set(VERSIONS) and len(set(out.values())) == 4, 'not four different binaries')
    need(len(deps) == 1, 'the binaries use different drivers')
    return dict(zip(('go', 'lib_pq', 'pgx', 'sqlx'), deps.pop()))


def smoke():
    """the pull requests' own unit tests, without and with their production change"""
    out = {}
    for part in text('results/smoke-rerun.log').split('## ')[1:]:
        title, body = part.split('\n', 1)
        found = re.findall(r'^--- (PASS|FAIL): (\S+)', body, re.M)
        need(title not in out and len({n for _, n in found}) == len(found), f'{title}: a test occurs twice')
        out[title] = {n: s for s, n in found}
    need(out == UNIT_TESTS, f'the tests did not fail on main and pass with the changes: {out}')
    return out


COMPUTE = {'ALL-1': inventory, 'RUN-1': order, 'LIBPQ-1': libpq, 'PGX-1': pgx, 'ERR-1': errors, 'LOG-1': logged, 'REP-1': repeats, 'REP-2': rerun,
           'LOG-2': logged_again, 'PGX-2': every_pgx, 'UNIT-1': smoke, 'DB-1': database, 'PROBE-1': plausible, 'BUILD-1': builds}


# ---- texts

def percents(x):
    return [100 * f / c for f, c in zip(x['failed'], x['calls'])]


def word(n):
    return ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve')[n]


# The summary of each result, from its observed values. results.json must have the same sentence.
SAY = {
    'ALL-1': lambda o: f"{o['runs']} probe runs in {len(o['by_log'])} logs, {o['by_plugin']['postgres12']} with lib/pq and {o['by_plugin']['postgres12_pgx']} with pgx; none is listed twice, and none overlaps another",
    'RUN-1': lambda o: f"{o['runs']} complete runs, one at a time; every round has each of the four versions once",
    'LIBPQ-1': lambda o: f"lib/pq: main {sum(o['main']['failed']):,} of {sum(o['main']['calls']):,} calls without a deadline failed; #11730, #13763 and both: none",
    'PGX-1': lambda o: 'pgx: no failed call and no new pool in any version (one run each)',
    'ERR-1': lambda o: f"all {o['failed']:,} failed calls of all {o['runs']} runs have the same text, \"no usable database connection found\"; they are all from main with lib/pq",
    'LOG-1': lambda o: f"with #13763, {o['pr13763']['after_context_ended']} of {o['pr13763']['connection_errors']} connection errors came after the caller's context had ended, and none reached the refresh",
    'REP-1': lambda o: f"repeats on the same day: main {percents(o['all_versions']['main'])[0]:.0f}% and {percents(o['main']['main'])[0]:.0f}% failed, the other versions none",
    'REP-2': lambda o: f"all commands of REPRODUCE.md from new sources, same machine: main {min(percents(o['libpq']['main'])):.0f} to {max(percents(o['libpq']['main'])):.0f}% failed, the other versions none",
    'LOG-2': lambda o: f"the same the next day: {o['pr13763']['after_context_ended']} of {o['pr13763']['connection_errors']}",
    'PGX-2': lambda o: f"pgx: no failed call in {o['runs']} runs; one new pool in {len(o['replaced'])} of them, cause not logged; no connection error in the {o['logged_runs']} logged runs",
    'UNIT-1': lambda o: 'the unit tests of both pull requests fail on main and pass with the change',
    'DB-1': lambda o: f"PostgreSQL {o['postgres-runs']['version']}: one start, no FATAL, PANIC or restart; only statements cancelled at the client's request. The log has no entry from the last {o['postgres-runs']['runs_started_after_last_entry']} runs (pgx)",
    'PROBE-1': lambda o: 'all counts are within what the pauses in the probe and the one-second limit allow',
    'BUILD-1': lambda o: 'four different binaries with the same drivers, built from the listed sources',
}


def span(values, form='{}', to='–'):
    a, b = form.format(min(values)), form.format(max(values))
    return a if a == b else f'{a}{to}{b}'


def table(x):
    rows = []
    for v in VERSIONS:
        r = x[v]
        bad = span(percents(r), '{:.0f}') + '%' if sum(r['failed']) else '0'
        rows.append(f"| {NAMES[v]} | {r['runs']} | {sum(r['failed']):,} of {sum(r['calls']):,} | {bad} | {span(r['new_pools'])} |")
    return rows


def phrases():
    """the sentences with measured numbers, built from the logs"""
    c, e, b, db, all_pgx = probe(), errors(), builds(), database()['postgres-runs'], every_pgx()
    logs = inventory()['by_log']
    first, again, days, new = logged(), logged_again(), repeats(), rerun()
    day, next_day = percents(days['main']['main']) + percents(days['all_versions']['main']), percents(new['libpq']['main'])
    others = sum(x['runs'] for v, x in new['libpq'].items() if v != 'main')
    pools = span(libpq()['11730']['new_pools'], to=' to ')
    deadline = f"{c['deadline_us'][0] / 1000:g} to {c['deadline_us'][1] / 1000:g} ms"
    main_runs = [f"{r['failed']:,} of {r['calls']:,}" for r in of('postgres12', archive('runs')) if r['version'] == 'main']
    last = when(db['last_entry']).strftime('%H:%M:%S')
    return {
        'README.md': [f"PostgreSQL {db['version']}", f"(`lib/pq` {b['lib_pq']}), pool of {c['pool']}, {c['seconds']} s per run", f"{span(day + next_day, '{:.0f}', ' to ')}% on main, none in the other versions",
                      f"(`pgx` {b['pgx']}), no call failed in {all_pgx['runs']} runs. The pool was replaced once in {word(len(all_pgx['replaced']))} of them", f"({deadline})",
                      f"Expected: {len(COMPUTE) + 2} `PASS`"],
        'FINDINGS.md': [f"{e['runs']} probe runs: {logs['runs']} of the study, {logs['repeat-all'] + logs['repeat-main']} repeats of the same day, {logs['reproduce-quick'] + logs['reproduce-rerun']} of the next day and "
                        f"{logs['logged-errors'] + logs['logged-errors-rerun'] + logs['pgx-logged']} with logging", f"a pool of {c['pool']} connections", f"deadline of {deadline} and pause {c['short_pause_ms']} ms", f"**no deadline** and pause {c['pause_ms']} ms", f"After {c['seconds']} s the probe",
                        f"`lib/pq` {b['lib_pq']} (`postgres12`), `pgx` {b['pgx']} (`postgres12_pgx`), `sqlx` {b['sqlx']}, Go {b['go']}", f"{order()['runs']} runs, one at a time",
                        ' and '.join(', '.join(main_runs).rsplit(', ', 1)) + ' calls failed',
                        f"In all {all_pgx['runs']} `pgx` runs of this package, no call failed", f"In {word(len(all_pgx['replaced']))} of them, one of main and one of main + #11730, the pool was replaced once",
                        f"{word(len(day))} more runs of main ({min(day):.0f}% and {max(day):.0f}% failed)", f"{min(next_day):.0f}% to {max(next_day):.0f}% failed in {word(len(next_day))} runs of main, and none in {word(others)} runs",
                        f"{db['cancelled_statements']} statements that were cancelled", f"last entry is from {last} UTC, during run {order()['runs'] - db['runs_started_after_last_entry']}.", f"the last {word(db['runs_started_after_last_entry'])} runs, all with `pgx`",
                        f"All {e['failed']:,} failed calls of the {e['runs']} runs in this package",
                        f"{first['pr13763']['connection_errors']} connection errors. All {first['pr13763']['after_context_ended']} were `{BAD}`, and all {first['pr13763']['after_context_ended']} came after",
                        f"{first['main']['connection_errors']} connection errors, all `{BAD}`, were enough for {first['main']['new_pools']} new pools and {first['main']['failed']:,} failed calls",
                        f"{again['pr13763']['after_context_ended']} of {again['pr13763']['connection_errors']} with #13763, and {again['main']['connection_errors']} connection errors on main",
                        f"{word(all_pgx['logged_runs']).capitalize()} more runs with logging had no connection error", f"replaced {pools} times in {c['seconds']} s"]}


def documents():
    docs = {name: text(name) for name in ('README.md', 'FINDINGS.md', 'REPRODUCE.md')}
    for row in table(libpq()):
        need(row in docs['README.md'] and row in docs['FINDINGS.md'], f'not in both documents: {row}')
    for row in table(pgx()):
        need(row in docs['FINDINGS.md'], f'not in FINDINGS.md: {row}')
    wanted = phrases()
    for name, parts in wanted.items():
        flat = ' '.join(docs[name].split())
        for part in parts:
            need(part in flat, f'not in {name}: {part}')
    for name, t in docs.items():
        for link in re.findall(r'\]\((?!https?://|#)([^)#]+)', t):
            need(os.path.exists(os.path.join(HERE, link)), f'{name}: broken link {link}')
    return f'the tables and {sum(map(len, wanted.values()))} sentences with numbers in README.md and FINDINGS.md follow from the logs, and every relative link works'


def files():
    listed = {}
    for line in text('SHA256SUMS').splitlines():
        m = re.fullmatch(r'([0-9a-f]{64})  (\S+)', line)
        need(m and m[2] not in listed, f'SHA256SUMS: a damaged or repeated line: {line}')
        listed[m[2]] = m[1]
    present = {os.path.relpath(os.path.join(d, f), HERE).replace(os.sep, '/') for d, _, fs in os.walk(HERE) for f in fs} - {'SHA256SUMS'}
    need(present == set(listed), f'files and SHA256SUMS differ: {sorted(present ^ set(listed))}')
    for name, digest in listed.items():
        need(hashlib.sha256(read(name)).hexdigest() == digest, f'{name} was changed')
    record = load('results.json')
    sources = [s['file'] for s in record['sources']]
    for s in record['sources']:
        need(listed[s['file']] == s['sha256'], f"{s['file']} is not the recorded original")
    need(len(set(sources)) == len(sources) and {f for f in listed if f.startswith('results/')} <= set(sources), 'results.json does not describe every log once')
    need(set(record['environment']['max_connections']) == {f'{n}.log' for n in COMPLETE + COUNTED}, 'results.json does not give max_connections for every log with probe runs')
    return f'{len(listed)} files match SHA256SUMS, and no other file is present'


# ---- the two checks

def compare(name):
    try:
        with open(name, encoding='utf-8', errors='replace') as f:
            log = f.read()
    except OSError as x:
        print(f'no such file, or not readable: {x.filename}', file=sys.stderr)
        return 2
    print('Your runs. Their BEHAVIOR is compared with this study. The numbers depend on the machine and are only shown.\n')
    try:
        runs, unknown = parse(log)
        possible(runs)
    except AssertionError as x:
        print(f'INVALID     {x}\n\nThis log cannot be compared.')
        return 1
    study = {p: group(of(p, archive('runs'))) for p in PLUGINS}
    count = collections.Counter()
    for r in runs:
        fails, pools = expected(r)
        rare = r['plugin'] == 'postgres12_pgx' and r['version'] in ('main', '11730') and 0 < r['new_pools'] <= PGX_SEEN
        ok = (r['failed'] > 0) == fails and set(r['kinds']) <= {NO_POOL} and (rare or (r['new_pools'] > 0) == pools)
        status = 'DIFFERENT' if not ok else 'RARE' if rare else 'AS EXPECTED'
        count[status] += 1
        s = study[r['plugin']][r['version']]
        print(f"{status:<12}{NAMES[r['version']]:<15}{r['plugin']:<15} failed {r['failed']:>6,} of {r['calls']:>6,} ({100 * r['failed'] / r['calls']:.0f}%), new pools {r['new_pools']:>2}"
              f"   | study: {100 * sum(s['failed']) / sum(s['calls']):.0f}%, {span(s['new_pools'])}")
        if status == 'RARE':
            print(f"{'':<12}one new pool with pgx: this study saw it in few runs (PGX-2) and does not know the cause")
        if status == 'DIFFERENT':
            print(f"{'':<12}seen in this study: {'some' if fails else 'no'} failed calls, {'some' if pools else 'no'} new pools" + (f"; other errors: {sorted(set(r['kinds']) - {NO_POOL})}" if set(r['kinds']) - {NO_POOL} else ''))
    print(f"\n{len(runs)} runs: {count['AS EXPECTED']} as expected, {count['RARE']} rare, {count['DIFFERENT']} different.")
    if count['DIFFERENT']:
        print('Different means: not seen in this study. It may be a limit of this study, and is worth reporting.')
    if unknown:
        print(f'Note: {len(unknown)} lines were not recognized and were ignored. The first: {unknown[0]}')
    return 1 if count['DIFFERENT'] else 0


def main(args):
    if len(args) == 2 and args[0] == '--compare':
        return compare(args[1])
    if args not in ([], ['-v']):
        print('usage: verify.py [-v]   or   verify.py --compare LOG', file=sys.stderr)
        return 2
    count = collections.Counter()

    def report(status, name, message):
        count[status] += 1
        print(f'{status:<8}{name:<9}{message}')

    def check(name, call):
        try:
            report('PASS', name, call())
        except FileNotFoundError as x:
            report('MISSING', name, str(x.filename))
        except Exception as x:  # a damaged file must be a failed check, not a crash
            report('FAIL', name, f'{type(x).__name__}: {x}')

    def result(r):
        got = json.loads(json.dumps(COMPUTE[r['id']]()))
        need(got == r['observed'], f"recomputed {json.dumps(got)}, results.json has {json.dumps(r['observed'])}")
        need(SAY[r['id']](got) == r['summary'], f"the summary in results.json must be: {SAY[r['id']](got)}")
        return f"[{r['kind']}] {r['summary']}"

    check('FILES', files)
    try:
        results = load('results.json')['results']
    except Exception as x:
        report('FAIL', 'results', f'{type(x).__name__}: {x}')
        results = []
    if [r['id'] for r in results] != list(COMPUTE):
        report('FAIL', 'results', 'results.json does not list the expected results')
    for r in results:
        if r['id'] in COMPUTE:
            check(r['id'], lambda: result(r))
            if '-v' in args:
                print(json.dumps(r['observed'], indent=1))
    check('DOCS', documents)
    print(f"\n{count['PASS']} PASS, {count['FAIL']} FAIL, {count['MISSING']} MISSING")
    print('A PASS means that the number follows from the published logs. It is not a proof that either pull request is correct.')
    return 1 if count['FAIL'] else 2 if count['MISSING'] else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

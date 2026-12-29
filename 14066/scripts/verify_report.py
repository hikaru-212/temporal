#!/usr/bin/env python3
"""Check the report package. Offline and read-only.

usage: python3 -I scripts/verify_report.py [EVIDENCE_ROOT]

Without EVIDENCE_ROOT: claims, links, headline numbers against data/*.csv, agreement of the two languages, private
paths. With EVIDENCE_ROOT: also that every cited evidence file exists and that the source checksums still match.
"""
import collections, csv, glob, hashlib, math, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EN, ZH = 'REPORT.md', 'REPORT.zh-TW.md'
DOCS = ['README.md', EN, ZH, 'EVIDENCE.md', 'ERRATA.md', 'REPRODUCIBILITY.md', 'REVISIONS.md', 'ADJUDICATION.md']
failed = checks = 0


def check(ok, what):
    global failed, checks
    checks += 1
    if not ok:
        failed += 1
        print('FAIL', what)


def read(rel):
    with open(os.path.join(HERE, rel), encoding='utf-8') as f:
        return f.read()


def data(name):
    with open(os.path.join(HERE, 'data', name + '.csv'), newline='') as f:
        return list(csv.DictReader(f))


def norm(s):
    """one spelling for numbers in both languages"""
    s = s.replace('**', '').replace(',', '').replace('−', '-').replace('／', '/')
    return re.sub(r'(\d+) of (\d+)', r'\1/\2', s)


text = {d: read(d) for d in DOCS}

# 1. claims
ledger = re.findall(r'^\| <a id="c(\d+)"></a>C(\d+) \| (.+)$', text['EVIDENCE.md'], re.M)
ids = [b for _, b, _ in ledger]
check(len(ids) == len(set(ids)), 'duplicate claim ids')
check(all(a == b for a, b, _ in ledger), 'claim anchors differ from their ids')
check(sorted(map(int, ids)) == list(range(1, len(ids) + 1)), 'claim ids have gaps')
CLASSES = ('MEASURED', 'SOURCE-CONFIRMED', 'INFERRED', 'ANALYTICAL', 'UNVERIFIED', 'Record')
for _, c, rest in ledger:
    cells = [x.strip() for x in rest.strip('| ').split(' | ')]
    check(cells[1].startswith(CLASSES), f'C{c}: no evidence class in {cells[1]!r}')
    check(re.search(r'\bE\d\d\b|`', cells[2]), f'C{c}: no evidence')
used = {d: set(re.findall(r'\[C(\d+)\]\(EVIDENCE\.md#c\1\)', text[d])) for d in DOCS}
for d in DOCS:
    check(not used[d] - set(ids), f'{d}: unknown claims {used[d] - set(ids)}')
    check(len(re.findall(r'\[C\d+\]\(', text[d])) == len(re.findall(r'\[C(\d+)\]\(EVIDENCE\.md#c\1\)', text[d])), f'{d}: a claim link points to another claim')
check(used[EN] == used[ZH], f'claims cited in one language only: {used[EN] ^ used[ZH]}')
check(set(ids) <= used[EN], f'claims never cited in the report: {sorted(set(ids) - used[EN], key=int)}')
for d in (EN, ZH, 'README.md'):
    m = re.search(r'(\d+) (?:claims|項主張)', text[d])
    check(m and int(m.group(1)) == len(ids), f'{d}: number of claims is not {len(ids)}')

# 2. links
for d in DOCS:
    for target in re.findall(r'\]\(([^)\s]+)\)', text[d]):
        if target.startswith('https://'):
            continue
        name, _, anchor = target.partition('#')
        check(os.path.exists(os.path.join(HERE, name)), f'{d}: missing {name}')
        if anchor:
            check(f'<a id="{anchor}"></a>' in text[name], f'{d}: missing anchor {target}')
for d in (EN, ZH):
    check(sorted(re.findall(r'\]\((figures/[^)]+)\)', text[d])) == sorted('figures/' + os.path.basename(f) for f in glob.glob(os.path.join(HERE, 'figures', '*.svg'))), f'{d}: not every figure is shown exactly once')
for f in glob.glob(os.path.join(HERE, 'figures', '*.svg')):
    s = read(os.path.relpath(f, HERE))
    check(re.search(r'>(MEASURED|ANALYTICAL|SCHEMATIC)', s) and ('Data: data/' in s or 'SCHEMATIC' in s or 'data/' in s), f'{f}: no evidence class or data source')

# 3. headline numbers, computed from the datasets and expected in both reports
want = {}
rows = {r['version'].split()[0]: r for r in data('correctness_matrix')}
want['correctness matrix'] = [rows['baseline']['failed'], rows['candidate']['failed'], rows['baseline']['scenarios']]
d = [r for r in data('dispatch_outcomes') if r['valid'] == 'yes']
total = {v: (sum(int(r['not_dispatched']) for r in d if r['version'] == v), sum(int(r['faulted_committed']) for r in d if r['version'] == v)) for v in ('baseline', 'fix')}
want['dispatch'] = ['%d/%d' % total['baseline'], '%d/%d' % total['fix']]
for r in d:
    want[f"dispatch {r['campaign']} io{r['io_concurrency']} {r['version']}"] = [f"{r['not_dispatched']}/{r['faulted_committed']}"]
for r in data('healthy_path'):
    if 'A/A' in r['metric']:
        continue
    want['healthy ' + r['metric']] = [r['paired_difference'].rstrip('0').rstrip('.') if r['paired_difference'] != '1.9' else '1.90']
ev = data('fault_events')
valid = [r for r in ev if r['valid_for_verdict'] == 'yes']
med = collections.defaultdict(list)
for r in valid:
    med[r['campaign'], r['io_concurrency'], r['hold_s'], r['version']].append(r)
for (c, io, hold, v), rs in med.items():
    raw = st.median(float(r['raw_equivalent_s']) for r in rs)
    if v == 'baseline' or hold == '3.0':
        check(raw == 0, f'{c} {hold} {v}: failed traffic {raw}')
    else:
        check(5.349 <= raw <= 5.5 + 1e-9, f'{c} {hold} {v}: failed traffic {raw} outside 5.35 to 5.5')
        if hold == '5.4':
            check(raw == 5.5, f'{c}: 5.4 s median is {raw}')
for io in '1', '8':
    for hold in '3.0', '5.4', '8.0':
        for v in 'baseline', 'fix':
            rs = med['Phase 1', io, hold, v]
            pct = st.median(float(r['done_within_500ms_pct']) for r in rs)
            want[f'blocking io{io} {hold} {v}'] = [f'{pct:.1f}'.rstrip('0').rstrip('.') + '%']
            com = st.median(float(r['other_commits_during_hold']) for r in rs)
            want[f'commits io{io} {hold} {v}'] = [f'{com:g}']
fin = [r for r in valid if r['campaign'] == 'Final validation' and r['hold_s'] == '8.0' and r['version'] == 'fix']
want['final 50/s'] = [str(sum(int(r[c + '_final_failures']) for r in fin)) for c in ('raw', 'sdk')]
inside = [float(r['release_to_acquired_ms']) for r in valid if r['hold_s'] == '5.4' and r['version'] == 'fix']
check((len(inside), round(min(inside)), round(max(inside))) == (20, 456, 650), f'release in backoff: {len(inside)} {min(inside)} {max(inside)}')
want['backoff events'] = ['456', '650', '20 ']
for r in data('predictions'):
    check(r['verdict'] == 'INCONCLUSIVE', f"prediction {r['quantity']} {r['hold_s']} {r['version']}: {r['verdict']}")
    check(int(r['valid_processes']) < int(r['valid_processes_required']), 'enough valid processes')
    if r['quantity'] == 'clearance':
        want[f"prediction {r['hold_s']} {r['version']}"] = [f"{float(r[k]):.3f}" for k in ('predicted', 'accept_low', 'accept_high', 'observed_median')]
for r in data('calibration'):
    want['calibration ' + r['process']] = [f"{float(r['service_rate_median_per_s']):.1f}/", f"{float(r['clearance_median_s']):.2f} "]
p50 = next(r for r in data('instrumentation_io8') if r['metric'] == 'healthy p50' and r['part'] == 'baseline')
check(p50['verdict'] == 'FAIL', 'the P/I verdict is not FAIL')
want['P/I'] = [f"{float(p50['estimate_pct']):.1f}%"]
lv = {(r['configuration'], r['version']): r for r in data('level2_simulated_faults')}
want['simulated'] = [lv['sustained+recoveryFail', 'fix']['completed_in_window_pct'] + '%', lv['sustained+recoveryFail', 'baseline']['completed_in_window_pct'] + '%', lv['sustained+recoveryFail', 'fix']['time_acquiring_pct'] + '%']
sens = {(r['hold_s'], r['version'], r['arrivals_per_s'], r['service_rate_per_s']): r['clearance_s'] for r in data('sensitivity_model')}
want['sensitivity'] = [sens['8', 'fix', '50', m] + ' ' for m in ('75.5', '68.0', '64.9')]
clear = collections.defaultdict(list)
for r in data('clearance_events'):
    if r['campaign'] == 'Final validation' and r['valid_for_verdict'] == 'yes':
        clear[r['hold_s'], r['version']].append((float(r['clearance_s']), int(r['backlog_at_recovery'])))
for k, v in clear.items():
    want[f'clearance {k}'] = [f'{min(x for x, _ in v):.1f}', f'{max(x for x, _ in v):.1f}'] + [str(b) for b in {min(b for _, b in v), max(b for _, b in v)}]
rpc = next(r for r in data('attempts') if r['case'] == 'F2_release_in_backoff' and r['client'] == 'sdk' and r['version'] == 'fix')
want['rpc'] = [f"{float(rpc['rpcs_per_logical']):.2f}", f"{float(rpc['store_attempts_per_logical']):.2f}"]
for d_ in (EN, ZH):
    body = norm(text[d_])
    for name, values in want.items():
        for v in values:
            check(re.search(r'(?<![\d.])' + re.escape(v), body), f'{d_}: {name}: {v} not found')
    check(body.count('INCONCLUSIVE') >= 8, f'{d_}: verdicts missing')

# 3b. corrections of edition 2: rates with their denominators, medians and maxima, the other shard. Whole table rows
def cells(*values):
    return r'[^|\n]*\|[^|\n]*'.join(r'(?<![\d.,])' + re.escape(str(v)) + r'(?![\d.]*\d)' for v in values)


def row_in(d_, name, *values):
    check(re.search(r'^\|.*' + cells(*values), norm(text[d_]).replace(' ms', '').replace('（', ' (').replace('）', ')').replace('–', ' to '), re.M), f'{d_}: {name}: no table row with {values}')


half_up = lambda x: math.floor(x + .5)
num = lambda r, k: int(r[k] or 0)
req = data('request_outcomes')
for r in req:
    a = sum(num(r, k) for k in ('succeeded_before_release', 'failed_before_release', 'unfinished_at_release'))
    check(a == num(r, 'hold_arrivals'), f"request outcomes do not add up: {r['campaign']} {r['hold_s']} {r['version']} {r['client']}")
    check(num(r, 'unfinished_then_succeeded') + num(r, 'unfinished_then_failed') == num(r, 'unfinished_at_release'), 'unfinished requests do not add up')
    check(num(r, 'failed_requests_with_store_attempt') == 0, 'a finally failed request had a store attempt')
eight = {(r['campaign'], r['io_concurrency'], r['version'], r['client']): r for r in req if r['valid_for_verdict'] == 'yes' and r['hold_s'] == '8.0'}
four = [eight['Final validation', '1', v, c] for v in ('fix', 'baseline') for c in ('raw', 'sdk')]
pct = lambda a, b, n: f'{100 * a / b:.{n}f}'
long_fix = [r for r in req if r['version'] == 'fix' and float(r['hold_s']) > 5]
faulted, refused, lost = (sum(num(r, k) for r in long_fix) for k in ('faulted_requests', 'faulted_first_rpc_refused', 'faulted_finally_failed'))
check((faulted, refused, lost) == (51, 51, 1), f'faulted requests: {faulted} {refused} {lost}')
raw_failed = sum(num(r, 'full_window_failures') for r in req if r['client'] == 'raw')
other = collections.defaultdict(list)
for r in data('other_shard_latency'):
    check(num(r, 'other_shard_failures') == 0, 'a request of the other shard failed')
    if r['valid_for_verdict'] == 'yes' and r['slowest_5_0_to_6_6_s_ms']:
        other[r['campaign'], r['io_concurrency'], r['version']].append(r)
late = [float(r['slowest_arrived_after_updateshard_timeout_ms']) for (c, io, v), rs in other.items() if v == 'fix' for r in rs]
check((len(late), sum(338 <= x <= 398 for x in late)) == (51, 50), 'time of the slowest request on the other shard')
rel = sorted(float(r['release_to_acquired_ms']) for r in valid if r['version'] == 'fix' and r['hold_s'] != '5.4' and r['release_to_acquired_ms'])
check((len(rel), *(round(x, 1) for x in (rel[0], rel[-2], rel[-1])), sum(x < 3 for x in rel)) == (70, 2.5, 6.0, 22.6, 8), f'release to Acquired: {len(rel)} {rel[:2]} {rel[-2:]}')
for d_ in (EN, ZH):
    for k in ('hold_arrivals', 'succeeded_before_release', 'failed_before_release', 'unfinished_at_release', 'unfinished_then_succeeded', 'unfinished_then_failed', 'full_window_arrivals'):
        row_in(d_, k, *(num(r, k) for r in four))
    row_in(d_, 'rate of hold arrivals', *(pct(num(r, 'full_window_failures'), num(r, 'hold_arrivals'), 1) + '%' for r in four[:2]))
    row_in(d_, 'rate of the full window', '13.1%', pct(num(four[1], 'full_window_failures'), num(four[1], 'full_window_arrivals'), 2) + '%')
    for (c, io, v, client), r in eight.items():
        if v == 'fix' and client == 'raw':
            h, w = num(r, 'hold_arrivals'), num(r, 'full_window_arrivals')
            in_hold = num(r, 'failed_before_release') + num(r, 'unfinished_then_failed')
            row_in(d_, f'failures {c} io{io}', f'{in_hold}/{h} ({pct(in_hold, h, 1)}%)', f"{num(r, 'full_window_failures')}/{w} ({pct(num(r, 'full_window_failures'), w, 1)}%)")
    for c, io in {(r['campaign'], r['io_concurrency']) for r in valid if r['hold_s'] == '8.0'}:
        x = [[float(r['slowest_sdk_success_ms']) / 1000 for r in valid if (r['campaign'], r['io_concurrency'], r['hold_s'], r['version']) == (c, io, '8.0', v)] for v in ('fix', 'baseline')]
        unit = ' s' if d_ == EN else ' 秒'
        row_in(d_, f'slowest SDK success {c} io{io}', len(x[0]), *(f'{f(y):.2f}{unit}' for y in x for f in (st.median, max)))
    for c, io in {k[:2] for k in other}:
        x = [[float(r['slowest_5_0_to_6_6_s_ms']) for r in other[c, io, v]] for v in ('fix', 'baseline')]
        row_in(d_, f'other shard {c} io{io}', len(x[0]), *(f'{half_up(st.median(y))} ({half_up(min(y))} to {half_up(max(y))})' for y in x))
    body = norm(text[d_])
    for v in (str(raw_failed), '10.9', '5.48', '11.349', '22.6', '338', '398'):
        check(v in body, f'{d_}: {v} not found')
since = {c: sum(int(r[c + '_requests']) for r in fin) for c in ('raw', 'sdk')}
for d_ in ('EVIDENCE.md', 'ERRATA.md'):
    check(f"{since['raw']:,} raw" in re.sub(r'\s+', ' ', text[d_]) and f"{since['sdk']:,} SDK" in re.sub(r'\s+', ' ', text[d_]), f'{d_}: denominators since the faulted request: {since}')
for v in ('404 of the 600', '67.3%', '13.1%', '14 of 603', '9.56'):
    check(v in re.sub(r'\s+', ' ', text['README.md']), f'README.md: {v} not found')

# 4. both languages: same sections, tables and numbers in the tables
def sections(t):
    return re.findall(r'^#{2,3} (\d+(?:\.\d+)?)', t, re.M)


def tables(t):
    out, cur = [], []
    for line in t.splitlines() + ['']:
        if line.startswith('|'):
            cur.append(line)
        elif cur:
            out.append(cur)
            cur = []
    return out


check(sections(text[EN]) == sections(text[ZH]), 'sections differ between the languages')
# the Chinese report explains the classes in a table; the English one does so in a sentence
en, zh = tables(text[EN]), [t for t in tables(text[ZH]) if '| MEASURED | 測試' not in '\n'.join(t)]
check(len(en) == len(zh), f'number of tables: {len(en)} and {len(zh)}')
for i, (a, b) in enumerate(zip(en, zh)):
    check(len(a) == len(b), f'table {i} ({a[0]}): {len(a)} and {len(b)} rows')
    for x, y in zip(a, b):
        nx, ny = (sorted(re.findall(r'\d+(?:\.\d+)?', re.sub(r'\]\([^)]*\)', ']', norm(z)))) for z in (x, y))
        check(nx == ny, f'numbers differ in table {i}:\n   {x}\n   {y}')

# 5. nothing private, nothing overstated
for f in DOCS + ['scripts/' + os.path.basename(x) for x in glob.glob(os.path.join(HERE, 'scripts', '*'))] + ['data/' + x for x in os.listdir(os.path.join(HERE, 'data'))] + ['figures/' + x for x in os.listdir(os.path.join(HERE, 'figures'))]:
    if f.startswith('scripts/verify'):
        continue
    s = read(f)
    check(not re.search(r'/(home|Users|tmp|root)/|[\w.+-]+@[\w-]+\.\w+', s), f'{f}: private path or address')
for d_ in (EN, ZH, 'README.md'):
    for phrase in ('never dispatched', 'proven correct', 'proves that the fix', '永遠不會派送', '證明完全正確'):
        check(phrase not in text[d_], f'{d_}: overstated: {phrase}')

flat = {d_: re.sub(r'\s+', ' ', text[d_]) for d_ in DOCS}
for d_ in (EN, ZH, 'README.md', 'EVIDENCE.md'):  # statements withdrawn in edition 2
    for phrase in ('No spread observed', '沒有觀察到擴散', '左欄是基準版', '3 to 6 ms', '通常 3–6 ms', '2,925 raw', 'so it is rare', '所以很少見', 'was stopped because', 'refusals were accurate', '5-second boundary', '5 秒的界線'):
        check(phrase not in flat[d_], f'{d_}: withdrawn statement: {phrase}')

# 6. the original evidence
if len(sys.argv) > 1:
    root = os.path.abspath(sys.argv[1])
    paths = set()
    for p in re.findall(r'`([^`\s]+)`', text['EVIDENCE.md'] + text['REPRODUCIBILITY.md']):
        if re.match(r'(scratchpad|stage11c|performance-review|decision-framework|closure)/', p):
            paths.add(p)
    for p in sorted(paths):
        check(os.path.exists(os.path.join(root, p)), f'evidence not found: {p}')
    lines = read('data/SOURCES.sha256').splitlines() + [f'{h}  {p}' for p, h in re.findall(r'^\| `([^`]+)` \| `([0-9a-f]{64})` \|$', text['REPRODUCIBILITY.md'], re.M)]
    for line in lines:
        h, p = line.split('  ', 1)
        with open(os.path.join(root, p), 'rb') as f:
            check(hashlib.sha256(f.read()).hexdigest() == h, f'evidence changed: {p}')
    print(f'evidence: {len(paths)} cited paths, {len(lines)} checksums')

print(f'{checks} checks, {failed} failed; {len(ids)} claims')
sys.exit(1 if failed else 0)

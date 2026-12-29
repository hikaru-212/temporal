#!/usr/bin/env python3
"""Draw figures/*.svg from data/*.csv. Standard library only.

usage: python3 -I scripts/figures.py

Measured and analytical figures plot the CSV rows as they are. The two schematic figures (01, 10) hold no data.
"""
import csv, os, statistics as st
from html import escape

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INK, INK2, GRID, AXIS, WASH = '#191919', '#5c5c5c', '#e6e6e6', '#9a9a9a', '#f4f4f4'
COLOR = {'baseline': '#f47230', 'fix': '#257de0'}
RAMP = {40: '#84b9f3', 45: '#338ced', 50: '#1b64be', 55: '#0e3d7e'}
CRIT = '#dc3c3d'
W = 960


def data(name):
    with open(os.path.join(BASE, 'data', name)) as f:
        return list(csv.DictReader(f))


class Fig:
    def __init__(self, name, height, title, subtitle, kind, foot):
        self.name, self.h, self.o = name, height, []
        self.alt = f'{title}. {subtitle}'
        self.rect(0, 0, W, height, '#ffffff')
        self.text(28, 32, title, 18, bold=True)
        self.text(28, 53, subtitle, 13, INK2)
        self.line(28, height - 18 - 16 * len(foot), W - 28, height - 18 - 16 * len(foot), GRID)
        for i, l in enumerate(foot):
            self.text(28, height - 16 * (len(foot) - i) + 4, (kind + '.  ' if i == 0 else '') + l, 11.5, INK2)

    def rect(self, x, y, w, h, fill, rx=0, stroke=None, op=1):
        self.o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}"' + (f' rx="{rx}"' if rx else '') + (f' stroke="{stroke}"' if stroke else '') + (f' fill-opacity="{op}"' if op < 1 else '') + '/>')

    def line(self, x1, y1, x2, y2, color=AXIS, w=1, dash=None):
        self.o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{w}"' + (f' stroke-dasharray="{dash}"' if dash else '') + '/>')

    def poly(self, pts, color, w=2):
        self.o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"/>')

    def dot(self, x, y, color, r=4.5, hollow=False):
        self.o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{"#ffffff" if hollow else color}" stroke="{color if hollow else "#ffffff"}" stroke-width="{2 if hollow else 1.2}"/>')

    def text(self, x, y, s, size=12, color=INK, anchor='start', bold=False):
        if not s and s != 0: return
        self.o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}"' + (f' text-anchor="{anchor}"' if anchor != 'start' else '') + (' font-weight="600"' if bold else '') + f'>{escape(str(s), quote=False)}</text>')

    def arrow(self, x1, y1, x2, y2, color=INK2):
        self.line(x1, y1, x2, y2, color, 1.5)
        d = 5
        if x1 == x2: p = [(x2 - d, y2 - d * (1 if y2 > y1 else -1)), (x2, y2), (x2 + d, y2 - d * (1 if y2 > y1 else -1))]
        else: p = [(x2 - d, y2 - d), (x2, y2), (x2 - d, y2 + d)]
        self.poly(p, color, 1.5)

    def box(self, x, y, w, h, lines, fill=WASH, stroke=None, head=True):
        self.rect(x, y, w, h, fill, 6, stroke)
        y0 = y + h / 2 - 8 * (len(lines) - 1) + 4
        for i, l in enumerate(lines): self.text(x + 12, y0 + 16 * i, l, 12, INK if i == 0 or not head else INK2, bold=head and i == 0)

    def legend(self, x, y, items):
        for name, color, shape in items:
            if shape == 'line': self.line(x, y - 4, x + 18, y - 4, color, 3)
            elif shape == 'ring': self.dot(x + 9, y - 4, color, hollow=True)
            elif shape == 'band': self.rect(x, y - 10, 18, 12, color, 2)
            elif shape == 'tick': self.line(x + 9, y - 11, x + 9, y + 3, color, 3)
            else: self.dot(x + 9, y - 4, color)
            self.text(x + 24, y, name, 12)
            x += 24 + 7.2 * len(name) + 22

    def save(self):
        with open(os.path.join(BASE, 'figures', self.name + '.svg'), 'w') as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {self.h}" width="{W}" height="{self.h}" font-family="Helvetica, Arial, \'DejaVu Sans\', sans-serif" role="img" aria-label="{escape(self.alt)}">\n' + '\n'.join(self.o) + '\n</svg>\n')


class Plot:
    """one x axis and one y axis"""
    def __init__(self, f, x, y, w, h, xr, yr, xt, yt, xl='', yl='', title='', fmt=str):
        self.f, self.b = f, (x, y, w, h)
        self.X = lambda v: x + (v - xr[0]) / (xr[1] - xr[0]) * w
        self.Y = lambda v: y + h - (v - yr[0]) / (yr[1] - yr[0]) * h
        for t in yt:
            f.line(x, self.Y(t), x + w, self.Y(t), GRID)
            f.text(x - 8, self.Y(t) + 4, fmt(t), 11.5, INK2, 'end')
        f.line(x, y + h, x + w, y + h, AXIS)
        for t in xt:
            f.line(self.X(t), y + h, self.X(t), y + h + 4, AXIS)
            f.text(self.X(t), y + h + 18, fmt(t), 11.5, INK2, 'middle')
        if xl: f.text(x + w / 2, y + h + 36, xl, 12, INK2, 'middle')
        if title: f.text(x, y - (29 if yl else 10), title, 13, bold=True)
        if yl: f.text(x, y - 12, yl, 11.5, INK2)

    def vref(self, v, label, dy=0, anchor='start'):
        x, y, w, h = self.b
        self.f.line(self.X(v), y, self.X(v), y + h, INK2, 1.5, '6 4')
        self.f.text(self.X(v) + (6 if anchor == 'start' else -6), y + 12 + dy, label, 11.5, INK2, anchor)


num = lambda x: float(x) if x not in ('', None) else None

# 01 ---------------------------------------------------------------------------------------------------------------
f = Fig('01-correctness-failure-and-invariant', 566, 'Correctness failure and repaired invariant', 'One task-carrying write: attempt 1 may have committed, attempt 2 definitely did not',
        'SCHEMATIC (no data)', ['Mechanism SOURCE-CONFIRMED at the two studied commits; "the reader never reads the range again" is INFERRED.',
                               '"Not dispatched" always means: not dispatched within the observation window. Permanent loss is UNVERIFIED.  Claims: C01-C06 in EVIDENCE.md.'])
f.box(28, 80, 280, 62, ['Attempt 1: result unknown', 'connection lost during COMMIT;', 'the write may still commit'])
f.box(340, 80, 280, 62, ['Attempt 2: definite failure', 'for example rate limited, or a', 'condition failure'])
f.box(652, 80, 280, 62, ['Truth after both attempts', 'the write of attempt 1 is still', 'possible, so its task may exist'])
f.arrow(308, 111, 338, 111); f.arrow(620, 111, 650, 111)
for y, v, name, B in ((184, 'baseline', 'Baseline', [('Shard is told', 'only the last error:', '"did not commit"'), ('Pending task key', 'deleted; the shard keeps', 'its RangeID'), ('Queue reader', 'may move past the key', 'while the task is unknown'), ('If attempt 1 commits', 'workflow exists, first task', 'is not dispatched')]),
                      (322, 'fix', 'Fix', [('Shard is told', '"possibly committed", and', 'the last error for the caller'), ('Pending task key', 'kept until the shard holds', 'a new RangeID'), ('Queue reader', 'cannot pass the', 'unresolved key'), ('If attempt 1 commits', 'the reader finds the task', 'and dispatches it')])):
    f.rect(28, y + 24, 4, 76, COLOR[v])
    f.text(28, y + 12, name, 14, bold=True)
    for i, b in enumerate(B):
        f.box(44 + 224 * i, y + 24, 204, 76, list(b))
        if i: f.arrow(44 + 224 * i - 20, y + 62, 44 + 224 * i - 2, y + 62)
f.rect(28, 446, 904, 52, '#ffffff', 6, AXIS)
f.text(44, 468, 'Invariant', 13, bold=True)
f.text(124, 468, 'The task key of a possibly committed write stays pending until the shard has obtained a new RangeID.', 12.5)
f.text(124, 487, 'The queue reader must not pass an unresolved key. Price: the shard stops serving while it reacquires.', 12.5)
f.save()

# 02 ---------------------------------------------------------------------------------------------------------------
T = {r['event']: num(r['ms_after_request']) / 1000 for r in data('recovery_timeline.csv')}
S = data('backlog_series.csv')
f = Fig('02-shard-recovery-timeline', 620, 'Shard recovery timeline: lock held for 8 s, fix', 'The first UpdateShard hits the 5 s timeout; the second waits until the old transaction ends',
        'MEASURED', ['One event: process V1-fix, event 1 of the final validation (a valid process; 50 requests/s on shard 1, shardIOConcurrency 1, PostgreSQL 13.5).',
                     'Units: seconds after the affected request was sent; number of unfinished shard-1 requests, sampled every 0.2 s. The lock hold is an input, not a finding.',
                     'Data: data/recovery_timeline.csv, data/backlog_series.csv.'])
x0, w = 190, 730
p = Plot(f, x0, 336, w, 160, (0, 10), (0, 300), range(0, 11), (0, 100, 200, 300), 'Seconds after the affected request', '', '')
f.text(28, 412, 'Unfinished', 12.5, bold=True); f.text(28, 428, 'requests, shard 1', 11.5, INK2)
lanes = [('Old transaction', 'holds the shard row lock'), ('Shard state', 'one shard, all requests'), ('UpdateShard', 'needs the same row lock'), ('Refusals', 'requests without retry')]
for i, (a, b) in enumerate(lanes):
    y = 84 + 58 * i
    f.text(28, y + 13, a, 12.5, bold=True); f.text(28, y + 29, b, 11.5, INK2); f.line(x0, y + 42, x0 + w, y + 42, GRID)
bar = lambda y, a, b, c: f.rect(p.X(a), y, max(p.X(b) - p.X(a), 2), 24, c, 3)
bar(86, T['COMMIT held by the proxy'], T['lock released'], '#8d8d8d'); f.text(p.X(.12), 103, 'COMMIT held open', 12, '#ffffff')
bar(144, 0, T['shard enters Acquiring'], COLOR['fix']); bar(144, T['shard enters Acquiring'], T['shard Acquired'], '#cce3fd'); bar(144, T['shard Acquired'], 10, COLOR['fix'])
f.text(p.X(.2), 161, f"Acquiring for {T['shard Acquired'] - T['shard enters Acquiring']:.2f} s: every request waits or is refused", 12); f.text(p.X(8.15), 161, 'Acquired', 12, '#ffffff')
bar(202, T['UpdateShard 1 starts'], T['UpdateShard 1 ends'], '#84b9f3'); f.text(p.X(.2), 219, 'call 1: waits, canceled after 5 s', 12)
bar(202, T['UpdateShard 2 starts'], T['UpdateShard 2 ends'], '#84b9f3'); f.text(p.X(6.1), 219, 'call 2: waits', 12)
f.text(p.X(5.54), 219, 'backoff', 11.5, INK2, 'middle')
bar(260, T['first raw refusal'], T['last raw refusal'], CRIT); f.text(p.X(5.38), 277, '135 requests refused in 0.45 s', 12, INK, 'end')
key = 'V1-fix_event1_hold8s'
f.line(p.X(T['lock released']), 78, p.X(T['lock released']), 336, INK2, 1.5, '6 4')
f.poly([(p.X(num(r['s_after_request'])), p.Y(num(r[key]))) for r in S if 0 <= num(r['s_after_request']) <= 10], COLOR['fix'])
f.text(p.X(8.1), 310, 'lock released,', 11.5, INK2); f.text(p.X(8.1), 325, 'Acquired 2.9 ms later', 11.5, INK2)
f.save()

# 03 ---------------------------------------------------------------------------------------------------------------
E = data('fault_events.csv')
P1 = [r for r in E if r['campaign'] == 'Phase 1']
f = Fig('03-blocking-scope', 640, 'Blocking scope with shardIOConcurrency 1 and 8', 'With 8, the baseline blocks one write; the fix stops the whole shard while it recovers',
        'MEASURED', ['Phase 1, 72 events (4 per bar with concurrency 1, 8 with concurrency 8), 20 requests/s per shard. Bar: median; line: lowest to highest event.',
                     'Denominator of the upper row: shard-1 requests that arrived while the lock was held (60, 108 or 160 per event). Lower row: a count per event.',
                     'The baseline did not dispatch the affected workflow in any of its 36 events. Data: data/fault_events.csv (campaign = Phase 1).'])
f.legend(28, 82, [('Baseline (known correctness defect)', COLOR['baseline'], 'dot'), ('Fix', COLOR['fix'], 'dot')])
for col, io in enumerate(('1', '8')):
    for row, (k, yr, yt, yl) in enumerate((('done_within_500ms_pct', (0, 118), (0, 25, 50, 75, 100), 'Requests finished within 500 ms, % of arrivals'), ('other_commits_during_hold', (0, 180), (0, 40, 80, 120, 160), 'Writes of other workflows committed during the hold'))):
        p = Plot(f, 70 + 460 * col, 138 + 226 * row, 400, 150, (0, 3), yr, [], yt, '', yl, f'shardIOConcurrency {io}' + (' (default)' if io == '1' else ''))
        for i, h in enumerate(('3.0', '5.4', '8.0')):
            f.text(p.X(i + .5), 138 + 226 * row + 168, f'{float(h):g} s hold', 12, INK2, 'middle')
            for j, v in enumerate(('baseline', 'fix')):
                X = [num(r[k]) for r in P1 if r['io_concurrency'] == io and r['hold_s'] == h and r['version'] == v]
                m, x = st.median(X), p.X(i + .5) + (-26 if j == 0 else 4)
                f.rect(x, p.Y(m) if m else p.Y(0) - 1.5, 22, max(p.Y(0) - p.Y(m), 1.5), COLOR[v], 3 if m > 3 else 0)
                if max(X) > min(X): f.line(x + 11, p.Y(max(X)), x + 11, p.Y(min(X)), INK, 1.5)
                f.text(x + 11, p.Y(max(X)) - 5, f'{m:.3g}', 11.5, INK, 'middle')
f.save()

# 04 ---------------------------------------------------------------------------------------------------------------
H = data('healthy_path.csv')
f = Fig('04-healthy-path', 540, 'Healthy path: difference between fix and baseline', 'About 2 ns per write is measurable; no difference was detected at request level',
        'MEASURED', ['Paired difference (fix minus baseline) with its 95% CI, both divided by the baseline median. Pairs: 20 (Level 1), 10 (Level 2 and 3).',
                     'Grey rows: A/A control, the same fix binary run as two variants, divided by the median of the first. Level 2 uses a simulated store.',
                     'Level 3: single host, PostgreSQL 13.5, 20 requests/s for latency, closed loop for throughput. Data: data/healthy_path.csv.'])
p = Plot(f, 360, 100, 330, 320, (-10, 5), (0, 10), (-10, -5, 0, 5), [], 'Difference, % of the baseline median', '', '')
f.line(p.X(0), 100, p.X(0), 420, AXIS, 1.5)
f.text(28, 90, 'Measurement', 12, INK2); f.text(712, 90, 'Medians', 12, INK2); f.text(826, 90, 'Difference', 12, INK2)
for i, r in enumerate(H):
    y, aa, b = 116 + 31.5 * i, 'A/A' in r['metric'], num(r['baseline'])
    d, lo, hi = (100 * num(r[k]) / b for k in ('paired_difference', 'ci95_low', 'ci95_high'))
    c = '#9a9a9a' if aa else COLOR['fix']
    name = {'closed-loop throughput of one shard': 'one-shard closed-loop throughput'}.get(r['metric'], r['metric'].replace('StartWorkflowExecution', 'StartWorkflow')).replace(', A/A control (fix twice)', '').replace('closed-loop throughput of one shard', 'one-shard closed-loop throughput').replace('UpdateWorkflowExecution succeeds', 'UpdateWorkflow').replace('AddHistoryTasks succeeds', 'AddHistoryTasks').replace(' succeeds', '')
    f.text(28, y + 4, ('A/A: ' if aa else r['layer'][:7] + ': ') + name, 12, INK2 if aa else INK)
    f.line(p.X(lo), y, p.X(hi), y, c, 2.5); f.dot(p.X(d), y, c)
    u = r['unit']
    f.text(712, y + 4, f"{num(r['baseline']):g} / {num(r['fix']):g}", 12, INK2 if aa else INK)
    f.text(826, y + 4, f"{num(r['paired_difference']):+g} " + ('/s' if u == '1/s' else u), 12, INK2 if aa else INK)
f.save()

# 05 ---------------------------------------------------------------------------------------------------------------
V = [r for r in E if r['valid_for_verdict'] == 'yes']
f = Fig('05-fault-duration-and-availability', 560, 'Fault duration and availability cost', 'Tested holds only: at 3 s requests waited; at 5.4 and 8 s the fix refused about 5.4 s worth of traffic',
        'MEASURED', ['Left: 180 valid events of five campaigns (20, 40 or 50 requests/s; concurrency 1 and 8). Only 3, 5.4 and 8 s holds were run.',
                     'Unit left: final failures of clients without retry / their arrival rate = seconds of failed traffic. This is not an outage duration.',
                     'Right: 72 events at 20/s, concurrency 1 (Step B, Phase 1). Dot and first number: median event; line: range; "max": slowest event. Data: data/fault_events.csv.'])
f.legend(28, 82, [('Baseline (known correctness defect)', COLOR['baseline'], 'dot'), ('Fix', COLOR['fix'], 'dot')])
for x, k, yr, yt, yl, title, sel in ((70, 'raw_equivalent_s', (0, 8), (0, 2, 4, 6, 8), 'Seconds of failed traffic per event', 'Clients that do not retry', V),
                                     (530, 'slowest_sdk_success_ms', (0, 12), (0, 2, 4, 6, 8, 10, 12), 'Slowest successful SDK request per event, s', 'Go SDK clients (10 s budget per call)', [r for r in V if r['io_concurrency'] == '1' and r['shard1_rate_per_s'] == '20'])):
    p = Plot(f, x, 144, 400, 280, (0, 9), yr, (0, 3, 5.4, 8), yt, 'Seconds the database lock was held', yl, title)
    p.vref(5, 'UpdateShard', anchor='end'); f.text(p.X(5) - 6, 171, 'timeout, 5 s', 11.5, INK2, 'end')
    for v, dx in (('baseline', -7), ('fix', 7)):
        for h in ('3.0', '5.4', '8.0'):
            X = [num(r[k]) / (1000 if k.endswith('ms') else 1) for r in sel if r['version'] == v and r['hold_s'] == h]
            m = st.median(X)
            c = p.X(num(h)) + dx
            if max(X) > min(X): f.line(c, p.Y(max(X)), c, p.Y(min(X)), COLOR[v], 3)
            f.dot(c, p.Y(m), COLOR[v], 5.5)
            lab = f'{m:.1f}' if m else '0'
            if m: f.text(c + 12, p.Y(m) + 4, lab, 12)
            else: f.text(c, p.Y(m) - 10, lab, 12, INK, 'middle')
            if k.endswith('ms') and h == '8.0': f.text(c, p.Y(max(X)) - 9 if v == 'fix' else p.Y(min(X)) + 17, f'max {max(X):.1f}', 12, INK, 'middle')
f.save()

# 06 ---------------------------------------------------------------------------------------------------------------
C = data('clearance_events.csv')
f = Fig('06-backlog-and-recovery', 590, 'Backlog and recovery at 50 requests/s', 'After an 8 s hold the fix clears sooner partly because it had already refused about 135 requests per event',
        'MEASURED', ['All 12 events of the two valid final-validation processes (V1-fix, V2-base). Descriptive: the locked verdicts are INCONCLUSIVE.',
                     'Unit: unfinished shard-1 requests, sampled every 0.2 s. A falling line includes refused and expired requests; it is not a count of useful completions.',
                     'Concurrency 1, instrumented binaries. V3-base (invalid process) is not drawn. Data: data/backlog_series.csv, data/clearance_events.csv.'])
f.legend(28, 82, [('Baseline (known correctness defect)', COLOR['baseline'], 'line'), ('Fix', COLOR['fix'], 'line')])
for x, h, note in ((70, 3, 'Lock held for 3 s'), (530, 8, 'Lock held for 8 s')):
    p = Plot(f, x, 134, 400, 330, (0, 26), (0, 400), (0, 5, 10, 15, 20, 25), (0, 100, 200, 300, 400), 'Seconds after the affected request', 'Unfinished requests', note)
    p.vref(h + .02, 'lock released')
    for v in ('baseline', 'fix'):
        for c in [c for c in S[0] if c.endswith(f'hold{h}s') and ('base' in c) == (v == 'baseline')]:
            f.poly([(p.X(num(r['s_after_request'])), p.Y(num(r[c]))) for r in S if num(r['s_after_request']) >= 0], COLOR[v])
    if h == 8:
        f.text(p.X(9.6), p.Y(352), 'Baseline: 349 to 357', 12); f.text(p.X(1.1), p.Y(296), 'Fix: refusals', 12); f.line(p.X(4.1), p.Y(290), p.X(5.35), p.Y(268), INK2)
    else:
        f.text(p.X(9.5), p.Y(150), 'Fix: 151 in each event', 12); f.text(p.X(9.5), p.Y(128), 'Baseline: 106, 129, 149', 12)
f.save()

# 07 ---------------------------------------------------------------------------------------------------------------
M = data('sensitivity_model.csv')
f = Fig('07-rate-sensitivity', 710, 'Sensitivity of the clearance time to arrival rate and service rate', 'Near the service rate, small changes of either rate move the clearance time a lot',
        'ANALYTICAL (lines) and MEASURED (rings)', ['Lines: the unchanged single-writer model, median of 8 seeds. Scenarios, not confidence intervals.',
        'Rings: the 12 valid events of the final validation at 50/s. Clearance: from recovery until at most 4 unfinished requests for 1 s. Rates are per shard, per second.',
        'The model has not passed independent validation (six INCONCLUSIVE results). Data: data/sensitivity_model.csv, data/clearance_events.csv.'])
f.text(28, 82, 'Arrivals per second:', 12, INK2)
f.legend(160, 82, [(f'{l}/s', RAMP[l], 'line') for l in RAMP] + [('Measured event at 50/s', INK, 'ring')])
for i, (h, v, ym, yt) in enumerate(((3, 'baseline', 16, (0, 4, 8, 12, 16)), (3, 'fix', 16, (0, 4, 8, 12, 16)), (8, 'baseline', 40, (0, 10, 20, 30, 40)), (8, 'fix', 40, (0, 10, 20, 30, 40)))):
    p = Plot(f, 70 + 460 * (i % 2), 142 + 260 * (i // 2), 370, 170, (64, 82), (0, ym), (65, 70, 75, 80), yt, 'Service rate after recovery, requests/s', 'Clearance time, s', f'{h} s hold, {v}')
    for l in RAMP:
        L = sorted((num(r['service_rate_per_s']), num(r['clearance_s'])) for r in M if r['hold_s'] == str(h) and r['version'] == v and r['arrivals_per_s'] == str(l))
        f.poly([(p.X(a), p.Y(b)) for a, b in L], RAMP[l]); f.text(p.X(L[-1][0]) + 6, p.Y(L[-1][1]) + {40: 7, 45: 5, 50: 3, 55: 0}[l], f'{l}/s', 11, INK2) if l in (40, 55) else None
    for r in C:
        if r['campaign'] == 'Final validation' and r['valid_for_verdict'] == 'yes' and r['hold_s'] == str(h) and r['version'] == v: f.dot(p.X(num(r['service_rate_per_s'])), p.Y(num(r['clearance_s'])), INK, 4, True)
f.save()

# 08 ---------------------------------------------------------------------------------------------------------------
I = [r for r in data('instrumentation_io8.csv') if r['kind'] == 'paired']
f = Fig('08-instrumentation-overhead', 540, 'Instrumentation overhead check: with minus without instrumentation', 'Overall verdict FAIL: healthy p50 of the baseline exceeded its locked 5% limit',
        'MEASURED', ['P/I comparison, shardIOConcurrency 8, 40 requests/s, 2 process pairs per version (8 processes). Unit: % of the value without instrumentation.',
                     'Rings: single pairs. Dots: mean estimate. Line: 95% CI of the pooled estimate only; with 2 pairs the per-version CIs exceed the plotted range (see the CSV).',
                     'The FAIL is kept. For concurrency 1 only a sensitivity screening exists, not an equivalence test. The cause is UNVERIFIED. Data: data/instrumentation_io8.csv.'])
p = Plot(f, 250, 100, 480, 330, (-16, 16), (0, 1), (-15, -10, -5, 0, 5, 10, 15), [], 'Difference, with minus without instrumentation, %', '', '')
f.text(28, 90, 'Healthy-period metric', 12, INK2); f.text(752, 90, 'Estimate', 12, INK2); f.text(836, 90, 'Verdict', 12, INK2)
y = 118
for m in ('healthy p50', 'healthy p95', 'CPU per request'):
    R = [r for r in I if r['metric'] == m and r['part'] != 'differential']
    L = num(R[0]['limit_pct'])
    f.rect(p.X(-L), y - 14, p.X(L) - p.X(-L), 88, WASH)
    for r in sorted(R, key=lambda r: ('baseline', 'fix', 'pooled').index(r['part'])):
        c = COLOR.get(r['part'], INK)
        f.text(28, y + 4, f"{m}, {r['part']}", 12)
        if r['part'] == 'pooled': f.line(p.X(num(r['ci95_low_pct'])), y, p.X(num(r['ci95_high_pct'])), y, c, 2.5)
        for q in r['pairs'].split(): f.dot(p.X(float(q)), y, c, 4, True)
        f.dot(p.X(num(r['estimate_pct'])), y, c, 5)
        f.text(752, y + 4, f"{num(r['estimate_pct']):+.1f}%", 12); f.text(836, y + 4, r['verdict'], 12, bold=r['verdict'] == 'FAIL')
        y += 30
    f.text(p.X(-L) + 5, y - 18, f'±{L:g}% limit', 11, INK2)
    y += 20
f.line(p.X(0), 100, p.X(0), 430, AXIS, 1.5)
f.save()

# 09 ---------------------------------------------------------------------------------------------------------------
R = data('predictions.csv')
f = Fig('09-predictions-and-observations', 520, 'Locked predictions and observations', 'All six results are INCONCLUSIVE: one valid process per version, two were required',
        'ANALYTICAL (prediction, range) and MEASURED (rings)', ['50 requests/s on shard 1, concurrency 1, instrumented binaries, single 3 s or 8 s holds. Unit: seconds.',
        'Each row: 3 of the 6 required events, all from one process (V1-fix or V2-base). "Inside" is descriptive and must not be read as a passed prediction.',
        'V3-base completed its six events but broke the healthy-period limit, so it is invalid and not used; V4-fix was not run. Data: data/predictions.csv.'])
f.legend(28, 82, [('Accepted range, locked before the run', '#dcdcdc', 'band'), ('Locked prediction', INK, 'tick'), ('Baseline event', COLOR['baseline'], 'ring'), ('Fix event', COLOR['fix'], 'ring')])
p = Plot(f, 270, 112, 420, 300, (0, 22), (0, 6), (0, 5, 10, 15, 20), [], 'Seconds', '', '')
f.text(712, 106, 'Inside', 12, INK2); f.text(790, 106, 'Locked verdict', 12, INK2)
for i, r in enumerate(sorted(R, key=lambda r: (r['quantity'], r['hold_s'], r['version'] == 'fix'))):
    y = 136 + 48 * i
    f.text(28, y - 2, ('Clearance time' if r['quantity'] == 'clearance' else 'Failed traffic, no retry'), 12, bold=True); f.text(28, y + 14, f"{r['hold_s']} s hold, {r['version']}", 12, INK2)
    a, b = num(r['accept_low']), num(r['accept_high'])
    f.rect(p.X(a), y - 9, max(p.X(b) - p.X(a), 3), 18, '#dcdcdc', 3); f.line(p.X(num(r['predicted'])), y - 13, p.X(num(r['predicted'])), y + 13, INK, 3)
    for o in r['observed_values'].split(): f.dot(p.X(float(o)), y, COLOR[r['version']], 4.5, True)
    f.text(712, y + 4, f"{r['events_inside']} of 3", 12); f.text(790, y + 4, r['verdict'], 12, bold=True)
f.save()

# 10 ---------------------------------------------------------------------------------------------------------------
f = Fig('10-decision-and-reentry', 684, 'Engineering decision and re-entry framework', 'Keep the correctness fix; reopen the optimization question only on new evidence',
        'SCHEMATIC (no data)', ['Five criteria of the closed study, unchanged. The backoff wait and the concurrency-8 blocking are known results.',
                               'Sources: final validation report section 8, closure index section 5, decision framework section 11.2 (E12, E17, E13 in EVIDENCE.md).'])
f.box(28, 78, 440, 92, ['Decision 1: keep the fix', 'Without it a workflow can exist, and be reported as', 'started, while its first task is not dispatched.', 'Fewer request errors do not offset that.'], '#e9f2fd')
f.box(492, 78, 440, 92, ['Decision 2: no optimization now', 'No production evidence of need. No option was tested. Most', 'would turn refusals into waiting; a smaller blocking scope', 'adds proof obligations (not shown to be impossible).'], '#e9f2fd')
f.arrow(480, 172, 480, 200)
f.text(28, 194, 'Reopen on new evidence of any of these', 13, bold=True)
Q = [('1. Repeated timeouts', 'production: frequent', 'UpdateShard timeouts,', 'same shard, close', 'together'), ('2. Objective missed', 'refusals or SDK', 'timeouts break a real', 'service objective', ''), ('3. Little headroom', 'production service rate', 'after recovery near or', 'below arrivals', ''),
     ('4. Slow reacquire', 'lock is free, yet', 'hundreds of ms or more', 'pass (beyond the known', 'backoff wait)'), ('5. Other platforms', 'clearly different on', 'MySQL, Cassandra or', 'higher concurrency', '')]
for i, q in enumerate(Q): f.box(28 + 182.5 * i, 206, 174, 100, [x for x in q if x])
f.box(28, 322, 904, 56, ['Needed first: observability', 'Existing metrics cannot attribute these signals to this write sequence. Section 12.5 of the report lists what is visible and what is missing.'])
f.arrow(480, 380, 480, 406)
f.box(28, 410, 904, 74, ['Proof obligation before any optimization', 'Must not reintroduce "committed but not dispatched": uncertain writes stay uncertain, task keys stay tracked, RangeID fencing holds,', 'the reader does not pass unresolved tasks, queue notification and error classification are kept.'], '#ffffff', CRIT)
f.arrow(480, 486, 480, 510)
f.box(28, 514, 904, 106, ['Comparison contract', 'Main control is the current fix, not the baseline. Report errors avoided, and waiting, RPCs, UpdateShard calls and other-shard latency added.', 'Denominator: requests that arrive during the fault; full windows only in addition. Separate failed from unfinished requests.', 'A/A control, and an overhead check for instrumented binaries.', 'Write the target deployment, smallest useful improvement and abandon rule beforehand.'])
f.save()

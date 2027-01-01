#!/usr/bin/env python3
"""usage: trace.py EVIDENCE_DIR > EXECUTION_TRACE.md. Writes the traces from the raw events. Always repetition 1, not a chosen run."""
import gzip, json, sys
D = sys.argv[1] + '/raw/baseline/'
def load(n):
    ev = [json.loads(l) for l in gzip.open(D + n + '.jsonl.gz', 'rt')]
    for e in ev: e.setdefault('d', {}); e.setdefault('caller', '')
    return ev
def text(e, conn):
    k, d, c = e['kind'], e['d'], e['caller']
    who = f"`{c}`" if c else ''
    if k == 'call_start': return f"{who} starts `{d['op']}`" + (f", deadline in {d['timeout_s']:g} s" if 'timeout_s' in d else '')
    if k == 'manager_call': return f"{who}: the shard context calls `ShardManager.{d['op']}`" + (' to acquire the shard' if d['acquire'] else '') + f", deadline in {d['timeout_s']:.3f} s"
    if k == 'manager_return' : return f"{who}: " + ('acquisition' if d['acquire'] else '`UpdateShard`') + f" returns `{d['err']}` after {d['took_ms']:.0f} ms"
    if k == 'wire_request': return f"connection {d['conn']} (shard {d['shard'] or '?'}): sends **{d['stage']}**"
    if k == 'wire_reply': return f"connection {d['conn']} (shard {d['shard'] or '?'}): PostgreSQL answers {d['stage']} after {d['waited_ms']:.1f} ms, " + (f"error `{d['sqlstate']}`" if d['sqlstate'] else 'no error')
    if k == 'gate_hold': return f"proxy holds the PREPARE of connection {d['conn']}"
    if k == 'gate_forward': return f"proxy sends the PREPARE of connection {d['conn']} to the frozen server"
    if k == 'server_frozen': return '**Docker reports the container frozen**'
    if k == 'docker_state': return f"Docker state: paused = {d['paused']}"
    if k == 'deadline_expired': return f"**the deadline of {who} expires**"
    if k == 'cancel_request_sent': return f"`lib/pq` sends a cancel request for connection {d['conn']}"
    if k == 'cancel_request_done': return f"the cancel request for connection {d['conn']} is finished"
    if k == 'stages': return f"{d['at']}: waiting for an answer: " + ', '.join(f"{w['stage']} (shard {w.get('shard', '?')})" for w in d['waiting'] or [] if w['stage'] != 'PING')
    if k == 'stack': return f"{who}, {d['label']}: blocked in `{'` ← `'.join(f for f in d['frames'] if f.startswith(('pq.', 'sql.(*Tx)', 'postgresql.')))}`"
    if k == 'resume_requested': return '**unpause is requested**'
    if k == 'server_resumed': return '**Docker confirms the unpause request completed**'
    if k == 'database_healthy': return '**the independent check has an answer from PostgreSQL again**'
    if k == 'unrelated_start': return 'the unrelated callers start'
    if k in ('convert_in', 'convert_ctx_in'): return f"{who}: `ConvertError` receives `{d['err']}`, `errors.Is(err, driver.ErrBadConn)` = {str(d['is_bad_conn']).lower()}" + (f", SQLSTATE `{d['err_sqlstate']}`" if d.get('err_sqlstate') else '')
    if k == 'reconnect_enter': return f"{who}: `reconnect({str(d['force']).lower()})`, pool present = {str(d['had_pool']).lower()}, last refresh {d['since_last_refresh_ms']:.1f} ms ago"
    if k == 'pool_removed': return f"{who}: **pool {d['pool'][-5:]} is removed**"
    if k == 'pool_installed': return f"{who}: **new pool {d['pool'][-5:]} is installed**"
    if k == 'refresh_throttled': return f"{who}: **refresh throttled**, pool present afterwards = {str(d['had_pool_after']).lower()}"
    if k == 'call_end': return f"{who} returns " + ('without error' if d['ok'] else f"`{d['err']}`") + f" after {d['took_ms']:.0f} ms" + (f" ({d['after_deadline_ms']:+.0f} ms from its deadline)" if d.get('after_deadline_ms', -9e9) > -500 else '')
    if k in ('rows_locked', 'rows_released'): return f"another session {'locks' if k == 'rows_locked' else 'releases'} the shard rows"
    if k == 'pg_lock_wait': return f"`pg_stat_activity` at {d['at']}: backend {d['pid']} waits for {d['wait']}: `{' '.join(d['query'].split())[:70]}`"
def table(name, keep, limit=6):
    ev = load(name); z = next(e['t_ms'] for e in ev if e['kind'] in ('resume_requested', 'rows_released')); start = min(e['t_ms'] for e in ev if e['kind'] == 'call_start' and e['d']['phase'] == 'target')
    print(f"Source: `raw/baseline/{name}.jsonl.gz`. Zero is the unpause request (or the row-lock release), not confirmation of resumption.\n\n| ms | UTC | Event |\n|---:|---|---|")
    seen, hidden, last = {}, 0, None
    def flush():
        nonlocal hidden
        if hidden: print(f"| | | *{hidden} more events of unrelated callers of the same kind* |")
        hidden = 0
    for e in ev:
        if e['t_ms'] < start - .01 or not keep(e): continue
        s = text(e, None)
        if not s: continue
        if 'unrelated' in e['caller']:
            key = (e['kind'], e['d'].get('ok'), e['d'].get('force')); seen[key] = seen.get(key, 0) + 1
            if seen[key] > limit: hidden += 1; continue
        flush(); print(f"| {e['t_ms'] - z:.1f} | {e['wall']} | {s} |")
    flush(); print()
T = lambda e: not e['caller'].startswith('unrelated')
def main_trace(e):
    k, d = e['kind'], e['d']
    if k in ('wire_request', 'wire_reply'): return d['shard'].isdigit() and int(d['shard']) <= 4 or d['stage'] == 'BEGIN' and e['t_ms'] < z0
    if k == 'stack': return e['caller'] == 'target-1'
    if k in ('call_start', 'convert_in') and not T(e): return False
    if k == 'call_end' and not T(e): return not d['ok'] and d['phase'] == 'after'
    if k == 'reconnect_enter' and not T(e): return False
    return k not in ('log', 'metric', 'conn_open', 'conn_closed')
print('''# Execution traces

Written by `harness/trace.py` from the raw logs. Repetition 1 is always used. "Connection" is a connection from Temporal's
pool to PostgreSQL, as the proxy numbers them. Times of proxy events and of events in the Temporal process come from the same clock.
A line for a SELECT names its shard only from EXECUTE on, so its PREPARE is left out.
''')
n = 'r5s-main-E-k4-r1'; z0 = next(e['t_ms'] for e in load(n) if e['kind'] == 'resume_requested')
print('## 1. Four `UpdateShard` calls in PREPARE, deadline 5 s, freeze 6 s (scenario E, main)\n'); table(n, main_trace)
ev = load(n); u = next(e['t_ms'] for e in ev if e['kind'] == 'unrelated_start'); f = [e for e in ev if e['kind'] == 'call_end' and e['d']['phase'] == 'after' and not e['d']['ok']]
inst = [e for e in ev if e['kind'] == 'pool_installed' and e['t_ms'] > u]; ok = [e for e in ev if e['kind'] in ('health_connect',) and e['d'].get('ok') and f[0]['t_ms'] <= e['t_ms'] <= f[-1]['t_ms']]
print(f"Between the first and the last of these failures ({f[0]['t_ms'] - z0:.0f} to {f[-1]['t_ms'] - z0:.0f} ms after the unpause request), {len(f)} unrelated calls failed. In the same time, {len(ok)} new connections of the independent check to the same server and database succeeded. The next pool was installed at {inst[-1]['t_ms'] - z0:.0f} ms, by `{inst[-1]['caller']}`.\n")
print('## 2. One such call (scenario A, main)\n'); table('r5s-main-A-k1-r1', lambda e: T(e) and e['kind'] not in ('log', 'metric', 'conn_open', 'conn_closed', 'stack') and not (e['kind'].startswith('wire') and e['d']['shard'] != '1'))
print('## 3. Row lock, server healthy (scenario B, main)\n'); table('r5s-main-B-k4-r1', lambda e: (T(e) and e['kind'] not in ('log', 'metric', 'conn_open', 'conn_closed', 'stack', 'unrelated_start', 'stages') and not (e['kind'].startswith('wire') and e['d']['shard'] != '1') and not (e['caller'].startswith('target') and e['caller'] != 'target-1')))
print('## 4. Through the History shard context (scenario E, main)\n'); table('hist-main-E-k4-r1', lambda e: (e['kind'] in ('manager_call', 'manager_return') and (T(e)) and (e['d']['acquire'] or e['caller'] in ('shard-1', 'shard-2', 'shard-3', 'shard-4'))) or e['kind'] in ('server_frozen', 'resume_requested', 'server_resumed', 'unrelated_start', 'pool_removed', 'pool_installed') or (e['kind'] == 'deadline_expired') or (e['kind'] == 'refresh_throttled' and T(e)))

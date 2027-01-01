# Execution traces

Written by `harness/trace.py` from the raw logs. Repetition 1 is always used. "Connection" is a connection from Temporal's
pool to PostgreSQL, as the proxy numbers them. Times of proxy events and of events in the Temporal process come from the same clock.
A line for a SELECT names its shard only from EXECUTE on, so its PREPARE is left out.

## 1. Four `UpdateShard` calls in PREPARE, deadline 5 s, freeze 6 s (scenario E, main)

Source: `raw/baseline/r5s-main-E-k4-r1.jsonl.gz`. Zero is the unpause request (or the row-lock release), not confirmation of resumption.

| ms | UTC | Event |
|---:|---|---|
| -6025.2 | 10:25:28.279961 | `target-4` starts `UpdateShard`, deadline in 5 s |
| -6025.1 | 10:25:28.279992 | `target-2` starts `UpdateShard`, deadline in 5 s |
| -6025.1 | 10:25:28.279999 | `target-3` starts `UpdateShard`, deadline in 5 s |
| -6025.1 | 10:25:28.280016 | `target-1` starts `UpdateShard`, deadline in 5 s |
| -6025.0 | 10:25:28.280121 | connection 9 (shard ?): sends **BEGIN** |
| -6025.0 | 10:25:28.280131 | connection 2 (shard ?): sends **BEGIN** |
| -6025.0 | 10:25:28.280137 | connection 7 (shard ?): sends **BEGIN** |
| -6025.0 | 10:25:28.280142 | connection 10 (shard ?): sends **BEGIN** |
| -6024.7 | 10:25:28.280394 | connection 9 (shard ?): PostgreSQL answers BEGIN after 0.3 ms, no error |
| -6024.7 | 10:25:28.280401 | connection 10 (shard ?): PostgreSQL answers BEGIN after 0.3 ms, no error |
| -6024.7 | 10:25:28.280460 | connection 7 (shard ?): PostgreSQL answers BEGIN after 0.3 ms, no error |
| -6024.5 | 10:25:28.280589 | connection 10 (shard 4): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -6024.2 | 10:25:28.280925 | connection 2 (shard ?): PostgreSQL answers BEGIN after 0.8 ms, no error |
| -6024.2 | 10:25:28.280953 | connection 7 (shard 3): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -6024.2 | 10:25:28.280960 | connection 9 (shard 1): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -6024.0 | 10:25:28.281137 | connection 10 (shard 4): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 0.5 ms, no error |
| -6024.0 | 10:25:28.281157 | connection 10 (shard 4): sends **UPDATE_SHARD.PREPARE** |
| -6024.0 | 10:25:28.281157 | proxy holds the PREPARE of connection 10 |
| -6023.7 | 10:25:28.281435 | connection 7 (shard 3): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 0.5 ms, no error |
| -6023.7 | 10:25:28.281448 | connection 9 (shard 1): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 0.5 ms, no error |
| -6023.6 | 10:25:28.281525 | connection 2 (shard 2): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -6023.6 | 10:25:28.281531 | connection 9 (shard 1): sends **UPDATE_SHARD.PREPARE** |
| -6023.6 | 10:25:28.281531 | proxy holds the PREPARE of connection 9 |
| -6023.6 | 10:25:28.281534 | connection 7 (shard 3): sends **UPDATE_SHARD.PREPARE** |
| -6023.6 | 10:25:28.281534 | proxy holds the PREPARE of connection 7 |
| -6023.3 | 10:25:28.281794 | connection 2 (shard 2): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 0.3 ms, no error |
| -6023.3 | 10:25:28.281823 | connection 2 (shard 2): sends **UPDATE_SHARD.PREPARE** |
| -6023.3 | 10:25:28.281823 | proxy holds the PREPARE of connection 2 |
| -6003.3 | 10:25:28.301818 | **Docker reports the container frozen** |
| -6002.6 | 10:25:28.302487 | Docker state: paused = True |
| -6002.6 | 10:25:28.302497 | proxy sends the PREPARE of connection 10 to the frozen server |
| -6002.6 | 10:25:28.302517 | proxy sends the PREPARE of connection 2 to the frozen server |
| -6002.6 | 10:25:28.302523 | proxy sends the PREPARE of connection 7 to the frozen server |
| -6002.6 | 10:25:28.302527 | proxy sends the PREPARE of connection 9 to the frozen server |
| -5951.8 | 10:25:28.353335 | 50 ms after the freeze: waiting for an answer: UPDATE_SHARD.PREPARE (shard 2), UPDATE_SHARD.PREPARE (shard 3), UPDATE_SHARD.PREPARE (shard 1), UPDATE_SHARD.PREPARE (shard 4) |
| -4986.6 | 10:25:29.318571 | `target-1`, 1 s into the stall: blocked in `pq.(*conn).recvMessage` ← `pq.(*conn).recv1Buf` ← `pq.(*conn).recv1` ← `pq.(*conn).readParseResponse` ← `pq.(*conn).prepareTo` ← `pq.(*conn).Exec` ← `pq.(*conn).ExecContext` ← `sql.(*Tx).ExecContext` ← `postgresql.(*db).ExecContext` ← `postgresql.(*db).UpdateShards` |
| -1024.1 | 10:25:33.281073 | **the deadline of `target-2` expires** |
| -1024.0 | 10:25:33.281099 | **the deadline of `target-4` expires** |
| -1023.9 | 10:25:33.281246 | **the deadline of `target-3` expires** |
| -1023.8 | 10:25:33.281285 | **the deadline of `target-1` expires** |
| -1023.8 | 10:25:33.281363 | `lib/pq` sends a cancel request for connection 2 |
| -1023.7 | 10:25:33.281409 | `lib/pq` sends a cancel request for connection 10 |
| -1023.7 | 10:25:33.281429 | `lib/pq` sends a cancel request for connection 7 |
| -1023.7 | 10:25:33.281451 | `lib/pq` sends a cancel request for connection 7 |
| -1023.7 | 10:25:33.281464 | `lib/pq` sends a cancel request for connection 10 |
| -1023.4 | 10:25:33.281745 | `lib/pq` sends a cancel request for connection 9 |
| -1023.4 | 10:25:33.281769 | `lib/pq` sends a cancel request for connection 9 |
| -1023.3 | 10:25:33.281837 | `lib/pq` sends a cancel request for connection 2 |
| -497.5 | 10:25:33.807678 | `target-1`, 5.5 s into the stall: blocked in `pq.(*conn).recvMessage` ← `pq.(*conn).recv1Buf` ← `pq.(*conn).recv1` ← `pq.(*conn).readParseResponse` ← `pq.(*conn).prepareTo` ← `pq.(*conn).Exec` ← `pq.(*conn).ExecContext` ← `sql.(*Tx).ExecContext` ← `postgresql.(*db).ExecContext` ← `postgresql.(*db).UpdateShards` |
| -496.3 | 10:25:33.808849 | 5.5 s into the stall: waiting for an answer: UPDATE_SHARD.PREPARE (shard 2), UPDATE_SHARD.PREPARE (shard 3), UPDATE_SHARD.PREPARE (shard 1), UPDATE_SHARD.PREPARE (shard 4) |
| 0.0 | 10:25:34.305132 | **unpause is requested** |
| 19.0 | 10:25:34.324177 | connection 7 (shard 3): PostgreSQL answers UPDATE_SHARD.PREPARE after 6042.6 ms, no error |
| 19.1 | 10:25:34.324232 | connection 10 (shard 4): PostgreSQL answers UPDATE_SHARD.PREPARE after 6043.1 ms, no error |
| 19.1 | 10:25:34.324267 | connection 2 (shard 2): PostgreSQL answers UPDATE_SHARD.PREPARE after 6042.4 ms, no error |
| 19.6 | 10:25:34.324747 | `target-4`: `ConvertError` receives `driver: bad connection`, `errors.Is(err, driver.ErrBadConn)` = true |
| 19.7 | 10:25:34.324824 | `target-3`: `ConvertError` receives `driver: bad connection`, `errors.Is(err, driver.ErrBadConn)` = true |
| 20.3 | 10:25:34.325453 | `target-2`: `ConvertError` receives `driver: bad connection`, `errors.Is(err, driver.ErrBadConn)` = true |
| 20.4 | 10:25:34.325517 | `target-4`: `reconnect(true)`, pool present = true, last refresh 7680.2 ms ago |
| 20.4 | 10:25:34.325578 | `target-4`: **pool e7770 is removed** |
| 23.2 | 10:25:34.328351 | connection 9 (shard 1): PostgreSQL answers UPDATE_SHARD.PREPARE after 6046.8 ms, no error |
| 23.4 | 10:25:34.328506 | `target-1`: `ConvertError` receives `driver: bad connection`, `errors.Is(err, driver.ErrBadConn)` = true |
| 35.4 | 10:25:34.340531 | the cancel request for connection 10 is finished |
| 35.7 | 10:25:34.340798 | the cancel request for connection 2 is finished |
| 43.1 | 10:25:34.348204 | the cancel request for connection 9 is finished |
| 43.2 | 10:25:34.348353 | the cancel request for connection 9 is finished |
| 43.2 | 10:25:34.348380 | the cancel request for connection 10 is finished |
| 43.7 | 10:25:34.348792 | the cancel request for connection 2 is finished |
| 43.7 | 10:25:34.348836 | the cancel request for connection 7 is finished |
| 44.2 | 10:25:34.349366 | **Docker confirms the unpause request completed** |
| 44.2 | 10:25:34.349367 | **the independent check has an answer from PostgreSQL again** |
| 44.2 | 10:25:34.349367 | the unrelated callers start |
| 45.0 | 10:25:34.350161 | the cancel request for connection 7 is finished |
| 46.3 | 10:25:34.351440 | `target-4`: **new pool de4e0 is installed** |
| 46.5 | 10:25:34.351589 | `target-4` returns `database connection lost: driver: bad connection` after 6072 ms (+1072 ms from its deadline) |
| 46.5 | 10:25:34.351664 | `target-3`: `reconnect(true)`, pool present = true, last refresh 25.9 ms ago |
| 46.6 | 10:25:34.351688 | `target-3`: **pool de4e0 is removed** |
| 46.6 | 10:25:34.351744 | `target-3`: **refresh throttled**, pool present afterwards = false |
| 47.0 | 10:25:34.352120 | `target-3` returns `database connection lost: driver: bad connection` after 6072 ms (+1072 ms from its deadline) |
| 47.0 | 10:25:34.352155 | `target-2`: `reconnect(true)`, pool present = false, last refresh 26.5 ms ago |
| 47.1 | 10:25:34.352202 | `target-2`: **refresh throttled**, pool present afterwards = false |
| 47.2 | 10:25:34.352326 | `target-2` returns `database connection lost: driver: bad connection` after 6072 ms (+1072 ms from its deadline) |
| 47.2 | 10:25:34.352350 | `target-1`: `reconnect(true)`, pool present = false, last refresh 26.7 ms ago |
| 47.3 | 10:25:34.352391 | `target-1`: **refresh throttled**, pool present afterwards = false |
| 47.4 | 10:25:34.352493 | `target-1` returns `database connection lost: driver: bad connection` after 6072 ms (+1072 ms from its deadline) |
| 47.4 | 10:25:34.352557 | `unrelated-heartbeat-1`: **refresh throttled**, pool present afterwards = false |
| 47.6 | 10:25:34.352749 | `unrelated-update-1`: **refresh throttled**, pool present afterwards = false |
| 47.9 | 10:25:34.352996 | `unrelated-read-1`: **refresh throttled**, pool present afterwards = false |
| 48.2 | 10:25:34.353333 | `unrelated-update-3`: **refresh throttled**, pool present afterwards = false |
| 48.5 | 10:25:34.353616 | `unrelated-update-2`: **refresh throttled**, pool present afterwards = false |
| 95.5 | 10:25:34.400637 | `unrelated-update-1`: **refresh throttled**, pool present afterwards = false |
| 95.5 | 10:25:34.400680 | `unrelated-update-1` returns `UpdateShard: failed to start transaction: no usable database connection found` after 51 ms |
| | | *1 more events of unrelated callers of the same kind* |
| 96.6 | 10:25:34.401770 | `unrelated-read-1` returns `GetOrCreateShard: failed to get ShardID 54. Error: no usable database connection found` after 52 ms |
| | | *1 more events of unrelated callers of the same kind* |
| 97.8 | 10:25:34.402955 | `unrelated-update-3` returns `UpdateShard: failed to start transaction: no usable database connection found` after 53 ms |
| | | *1 more events of unrelated callers of the same kind* |
| 97.9 | 10:25:34.403074 | `unrelated-heartbeat-1` returns `UpsertClusterMembership operation failed. Error: no usable database connection found` after 54 ms |
| | | *1 more events of unrelated callers of the same kind* |
| 98.0 | 10:25:34.403150 | `unrelated-update-2` returns `UpdateShard: failed to start transaction: no usable database connection found` after 54 ms |
| | | *6 more events of unrelated callers of the same kind* |
| 150.3 | 10:25:34.455386 | `unrelated-read-1` returns `GetOrCreateShard: failed to get ShardID 54. Error: no usable database connection found` after 43 ms |
| | | *237 more events of unrelated callers of the same kind* |
| 1026.7 | 10:25:35.331872 | `unrelated-heartbeat-1`: **new pool f4d80 is installed** |

Between the first and the last of these failures (96 to 1011 ms after the unpause request), 85 unrelated calls failed. In the same time, 17 new connections of the independent check to the same server and database succeeded. The next pool was installed at 1027 ms, by `unrelated-heartbeat-1`.

## 2. One such call (scenario A, main)

Source: `raw/baseline/r5s-main-A-k1-r1.jsonl.gz`. Zero is the unpause request (or the row-lock release), not confirmation of resumption.

| ms | UTC | Event |
|---:|---|---|
| -6025.4 | 10:25:16.085010 | `target-1` starts `UpdateShard`, deadline in 5 s |
| -6024.2 | 10:25:16.086160 | connection 12 (shard 1): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -6023.9 | 10:25:16.086442 | connection 12 (shard 1): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 0.3 ms, no error |
| -6023.9 | 10:25:16.086491 | connection 12 (shard 1): sends **UPDATE_SHARD.PREPARE** |
| -6023.9 | 10:25:16.086491 | proxy holds the PREPARE of connection 12 |
| -6004.1 | 10:25:16.106298 | **Docker reports the container frozen** |
| -6003.6 | 10:25:16.106791 | Docker state: paused = True |
| -6003.6 | 10:25:16.106811 | proxy sends the PREPARE of connection 12 to the frozen server |
| -5949.7 | 10:25:16.160644 | 50 ms after the freeze: waiting for an answer: UPDATE_SHARD.PREPARE (shard 1) |
| -1021.0 | 10:25:21.089417 | **the deadline of `target-1` expires** |
| -1018.7 | 10:25:21.091686 | `lib/pq` sends a cancel request for connection 12 |
| -1018.6 | 10:25:21.091775 | `lib/pq` sends a cancel request for connection 12 |
| -499.6 | 10:25:21.610778 | 5.5 s into the stall: waiting for an answer: UPDATE_SHARD.PREPARE (shard 1) |
| 0.0 | 10:25:22.110379 | **unpause is requested** |
| 22.3 | 10:25:22.132645 | connection 12 (shard 1): PostgreSQL answers UPDATE_SHARD.PREPARE after 6046.2 ms, no error |
| 22.9 | 10:25:22.133283 | `target-1`: `ConvertError` receives `driver: bad connection`, `errors.Is(err, driver.ErrBadConn)` = true |
| 23.0 | 10:25:22.133333 | `target-1`: `reconnect(true)`, pool present = true, last refresh 7701.9 ms ago |
| 23.0 | 10:25:22.133370 | `target-1`: **pool 60930 is removed** |
| 26.0 | 10:25:22.136385 | the cancel request for connection 12 is finished |
| 30.4 | 10:25:22.140734 | **Docker confirms the unpause request completed** |
| 31.7 | 10:25:22.142055 | the cancel request for connection 12 is finished |
| 33.1 | 10:25:22.143441 | **the independent check has an answer from PostgreSQL again** |
| 33.1 | 10:25:22.143443 | the unrelated callers start |
| 37.8 | 10:25:22.148177 | `target-1`: **new pool 7e420 is installed** |
| 37.9 | 10:25:22.148307 | `target-1` returns `database connection lost: driver: bad connection` after 6063 ms (+1063 ms from its deadline) |

## 3. Row lock, server healthy (scenario B, main)

Source: `raw/baseline/r5s-main-B-k4-r1.jsonl.gz`. Zero is the unpause request (or the row-lock release), not confirmation of resumption.

| ms | UTC | Event |
|---:|---|---|
| -6000.5 | 10:26:33.246407 | `target-1` starts `UpdateShard`, deadline in 5 s |
| -5999.1 | 10:26:33.247838 | connection 4 (shard 1): sends **SELECT_SHARD_FOR_UPDATE.EXECUTE** |
| -4996.1 | 10:26:34.250847 | `pg_stat_activity` at 1 s: backend 96 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -4996.1 | 10:26:34.250849 | `pg_stat_activity` at 1 s: backend 99 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -4996.1 | 10:26:34.250850 | `pg_stat_activity` at 1 s: backend 92 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -4996.0 | 10:26:34.250850 | `pg_stat_activity` at 1 s: backend 106 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -1499.6 | 10:26:37.747347 | `pg_stat_activity` at 4.5 s: backend 96 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -1499.6 | 10:26:37.747349 | `pg_stat_activity` at 4.5 s: backend 99 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -1499.6 | 10:26:37.747350 | `pg_stat_activity` at 4.5 s: backend 92 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -1499.6 | 10:26:37.747351 | `pg_stat_activity` at 4.5 s: backend 106 waits for Lock/transactionid: `SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE` |
| -1000.1 | 10:26:38.246827 | **the deadline of `target-1` expires** |
| -1000.0 | 10:26:38.246962 | `lib/pq` sends a cancel request for connection 5 |
| -1000.0 | 10:26:38.246963 | `lib/pq` sends a cancel request for connection 15 |
| -1000.0 | 10:26:38.246973 | `lib/pq` sends a cancel request for connection 2 |
| -1000.0 | 10:26:38.246974 | `lib/pq` sends a cancel request for connection 4 |
| -1000.0 | 10:26:38.246991 | `lib/pq` sends a cancel request for connection 4 |
| -999.8 | 10:26:38.247152 | `lib/pq` sends a cancel request for connection 5 |
| -999.8 | 10:26:38.247155 | `lib/pq` sends a cancel request for connection 2 |
| -999.8 | 10:26:38.247156 | `lib/pq` sends a cancel request for connection 15 |
| -998.8 | 10:26:38.248117 | connection 4 (shard 1): PostgreSQL answers SELECT_SHARD_FOR_UPDATE.EXECUTE after 5000.3 ms, error `57014` |
| -998.8 | 10:26:38.248200 | `target-1`: `ConvertError` receives `pq: canceling statement due to user request (57014)`, `errors.Is(err, driver.ErrBadConn)` = false, SQLSTATE `57014` |
| -998.7 | 10:26:38.248263 | `target-1` returns `Failed to lock shard with ID: 1. Error: pq: canceling statement due to user request (57014)` after 5002 ms (+2 ms from its deadline) |
| -998.1 | 10:26:38.248808 | the cancel request for connection 4 is finished |
| -997.4 | 10:26:38.249529 | the cancel request for connection 15 is finished |
| -997.3 | 10:26:38.249603 | the cancel request for connection 15 is finished |
| -997.3 | 10:26:38.249674 | the cancel request for connection 5 is finished |
| -997.3 | 10:26:38.249682 | the cancel request for connection 4 is finished |
| -996.7 | 10:26:38.250223 | the cancel request for connection 2 is finished |
| -995.8 | 10:26:38.251140 | the cancel request for connection 2 is finished |
| -995.8 | 10:26:38.251164 | the cancel request for connection 5 is finished |
| 0.0 | 10:26:39.246951 | another session releases the shard rows |

## 4. Through the History shard context (scenario E, main)

Source: `raw/baseline/hist-main-E-k4-r1.jsonl.gz`. Zero is the unpause request (or the row-lock release), not confirmation of resumption.

| ms | UTC | Event |
|---:|---|---|
| -6023.5 | 10:25:40.565622 | `shard-4`: the shard context calls `ShardManager.UpdateShard`, deadline in 5.000 s |
| -6023.5 | 10:25:40.565626 | `shard-2`: the shard context calls `ShardManager.UpdateShard`, deadline in 5.000 s |
| -6023.5 | 10:25:40.565663 | `shard-1`: the shard context calls `ShardManager.UpdateShard`, deadline in 5.000 s |
| -6023.5 | 10:25:40.565674 | `shard-3`: the shard context calls `ShardManager.UpdateShard`, deadline in 5.000 s |
| -6001.3 | 10:25:40.587784 | **Docker reports the container frozen** |
| -1020.8 | 10:25:45.568325 | **the deadline of `shard-1` expires** |
| -1020.4 | 10:25:45.568708 | **the deadline of `shard-3` expires** |
| -1020.4 | 10:25:45.568762 | **the deadline of `shard-2` expires** |
| -1019.8 | 10:25:45.569318 | **the deadline of `shard-4` expires** |
| 0.0 | 10:25:46.589130 | **unpause is requested** |
| 5.3 | 10:25:46.594395 | `shard-1`: **pool 86990 is removed** |
| 13.1 | 10:25:46.602253 | **Docker confirms the unpause request completed** |
| 13.9 | 10:25:46.603017 | `shard-1`: **new pool 98cf0 is installed** |
| 14.0 | 10:25:46.603111 | `shard-1`: `UpdateShard` returns `database connection lost: driver: bad connection` after 6037 ms |
| 14.0 | 10:25:46.603166 | `shard-1`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 14.1 | 10:25:46.603228 | `shard-2`: **pool 98cf0 is removed** |
| 14.1 | 10:25:46.603262 | `shard-2`: **refresh throttled**, pool present afterwards = false |
| 14.2 | 10:25:46.603345 | `shard-2`: `UpdateShard` returns `database connection lost: driver: bad connection` after 6038 ms |
| 14.2 | 10:25:46.603360 | `shard-2`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 14.3 | 10:25:46.603407 | `shard-2`: **refresh throttled**, pool present afterwards = false |
| 14.4 | 10:25:46.603495 | `shard-4`: **refresh throttled**, pool present afterwards = false |
| 14.4 | 10:25:46.603567 | `shard-4`: `UpdateShard` returns `database connection lost: driver: bad connection` after 6038 ms |
| 14.4 | 10:25:46.603580 | `shard-4`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 14.5 | 10:25:46.603624 | `shard-4`: **refresh throttled**, pool present afterwards = false |
| 14.6 | 10:25:46.603708 | `shard-3`: **refresh throttled**, pool present afterwards = false |
| 14.7 | 10:25:46.603781 | `shard-3`: `UpdateShard` returns `database connection lost: driver: bad connection` after 6038 ms |
| 14.7 | 10:25:46.603792 | `shard-3`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 14.7 | 10:25:46.603833 | `shard-3`: **refresh throttled**, pool present afterwards = false |
| 15.6 | 10:25:46.604749 | the unrelated callers start |
| 16.1 | 10:25:46.605211 | `shard-43`: **refresh throttled**, pool present afterwards = false |
| 16.3 | 10:25:46.605432 | `shard-41`: **refresh throttled**, pool present afterwards = false |
| 16.7 | 10:25:46.605823 | `shard-42`: **refresh throttled**, pool present afterwards = false |
| 18.0 | 10:25:46.607138 | `shard-1`: acquisition returns `<nil>` after 4 ms |
| 54.8 | 10:25:46.643944 | `shard-4`: **refresh throttled**, pool present afterwards = false |
| 54.9 | 10:25:46.643991 | `shard-4`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 40 ms |
| 57.0 | 10:25:46.646108 | `shard-2`: **refresh throttled**, pool present afterwards = false |
| 57.0 | 10:25:46.646153 | `shard-2`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 43 ms |
| 60.4 | 10:25:46.649510 | `shard-41`: **refresh throttled**, pool present afterwards = false |
| 60.4 | 10:25:46.649578 | `shard-41`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 60.6 | 10:25:46.649728 | `shard-41`: **refresh throttled**, pool present afterwards = false |
| 61.9 | 10:25:46.651030 | `shard-3`: **refresh throttled**, pool present afterwards = false |
| 62.0 | 10:25:46.651144 | `shard-3`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 47 ms |
| 62.1 | 10:25:46.651224 | `shard-42`: **refresh throttled**, pool present afterwards = false |
| 62.2 | 10:25:46.651326 | `shard-42`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 62.2 | 10:25:46.651375 | `shard-42`: **refresh throttled**, pool present afterwards = false |
| 63.7 | 10:25:46.652789 | `shard-43`: **refresh throttled**, pool present afterwards = false |
| 63.8 | 10:25:46.652940 | `shard-43`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 63.9 | 10:25:46.652997 | `shard-43`: **refresh throttled**, pool present afterwards = false |
| 101.9 | 10:25:46.691071 | `shard-41`: **refresh throttled**, pool present afterwards = false |
| 102.0 | 10:25:46.691148 | `shard-41`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 42 ms |
| 108.5 | 10:25:46.697672 | `shard-43`: **refresh throttled**, pool present afterwards = false |
| 108.6 | 10:25:46.697708 | `shard-43`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 45 ms |
| 113.2 | 10:25:46.702317 | `shard-42`: **refresh throttled**, pool present afterwards = false |
| 113.2 | 10:25:46.702362 | `shard-42`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 51 ms |
| 873.4 | 10:25:47.462521 | `shard-2`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 873.5 | 10:25:47.462658 | `shard-2`: **refresh throttled**, pool present afterwards = false |
| 911.5 | 10:25:47.500668 | `shard-4`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 911.6 | 10:25:47.500729 | `shard-4`: **refresh throttled**, pool present afterwards = false |
| 913.9 | 10:25:47.502986 | `shard-2`: **refresh throttled**, pool present afterwards = false |
| 913.9 | 10:25:47.503036 | `shard-2`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 41 ms |
| 955.1 | 10:25:47.544208 | `shard-4`: **refresh throttled**, pool present afterwards = false |
| 955.1 | 10:25:47.544268 | `shard-4`: acquisition returns `UpdateShard: failed to start transaction: no usable database connection found` after 44 ms |
| 994.8 | 10:25:47.583972 | `shard-42`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 994.9 | 10:25:47.584019 | `shard-42`: **refresh throttled**, pool present afterwards = false |
| 998.3 | 10:25:47.587405 | `shard-3`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 998.3 | 10:25:47.587455 | `shard-3`: **refresh throttled**, pool present afterwards = false |
| 1017.6 | 10:25:47.606681 | `unrelated-update-3`: **new pool c8e10 is installed** |
| 1024.3 | 10:25:47.613397 | `shard-43`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 1026.6 | 10:25:47.615726 | `shard-43`: acquisition returns `<nil>` after 2 ms |
| 1032.5 | 10:25:47.621582 | `shard-41`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 1036.2 | 10:25:47.625356 | `shard-41`: acquisition returns `<nil>` after 4 ms |
| 1040.4 | 10:25:47.629520 | `shard-42`: acquisition returns `<nil>` after 46 ms |
| 1043.4 | 10:25:47.632507 | `shard-3`: acquisition returns `<nil>` after 45 ms |
| 2607.1 | 10:25:49.196250 | `shard-4`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 2609.8 | 10:25:49.198928 | `shard-4`: acquisition returns `<nil>` after 3 ms |
| 2859.0 | 10:25:49.448088 | `shard-2`: the shard context calls `ShardManager.UpdateShard` to acquire the shard, deadline in 5.000 s |
| 2862.0 | 10:25:49.451112 | `shard-2`: acquisition returns `<nil>` after 3 ms |


package r5s

import (
	"context"
	"fmt"
	"math/rand"
	"net"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	persistencespb "go.temporal.io/server/api/persistence/v1"
	"go.temporal.io/server/common/config"
	"go.temporal.io/server/common/dynamicconfig"
	"go.temporal.io/server/common/headers"
	"go.temporal.io/server/common/log"
	"go.temporal.io/server/common/metrics"
	p "go.temporal.io/server/common/persistence"
	"go.temporal.io/server/common/persistence/client"
	"go.temporal.io/server/common/persistence/serialization"
	psql "go.temporal.io/server/common/persistence/sql"
	"go.temporal.io/server/common/persistence/sql/sqlplugin"
	_ "go.temporal.io/server/common/persistence/sql/sqlplugin/postgresql" // the real postgres12 plugin
	"go.temporal.io/server/common/primitives"
	"go.temporal.io/server/common/resolver"
)

const Stall = 6 * time.Second

// Env is one run: a new database, a new pool, and Temporal's own persistence factory as FactoryProvider builds it for the
// History service (rate limits, metrics client and retry client included), with the default dynamic config.
type Env struct {
	R        *Rec
	Proxy    *Proxy
	C        *Container
	H        *Health
	SQL      *config.SQL
	Store    *psql.Factory
	Factory  client.Factory
	Shards   p.ShardManager
	Cluster  p.ClusterMetadataManager
	DC       *dynamicconfig.Collection
	Others   []func(phase string) // more unrelated callers, used by the History test
	IOTimeut time.Duration        // history.shardIOTimeout, read from the production default
}

func Setup(r *Rec) *Env {
	direct := Getenv("R5S_PG", "127.0.0.1:25470")
	e := &Env{R: r, C: NewContainer(Getenv("R5S_CONTAINER", "r5s-pg16"), r), DC: dynamicconfig.NewNoopCollection()}
	e.IOTimeut = dynamicconfig.ShardIOTimeout.Get(e.DC)()
	name := fmt.Sprintf("r5s_%d", time.Now().UnixNano())
	e.SQL = &config.SQL{User: "temporal", Password: "temporal", ConnectAddr: direct, ConnectProtocol: "tcp", PluginName: "postgres12",
		DatabaseName: name, MaxConns: GetInt("R5S_POOL", 20), MaxIdleConns: GetInt("R5S_POOL", 20), MaxConnLifetime: time.Hour}
	admin := *e.SQL
	admin.DatabaseName = ""
	a := must(psql.NewSQLAdminDB(sqlplugin.DbKindUnknown, &admin, resolver.NewNoopResolver(), log.NewNoopLogger(), metrics.NoopMetricsHandler))
	check(a.CreateDatabase(name))
	_ = a.Close()
	a = must(psql.NewSQLAdminDB(sqlplugin.DbKindUnknown, e.SQL, resolver.NewNoopResolver(), log.NewNoopLogger(), metrics.NoopMetricsHandler))
	for _, st := range must(p.LoadAndSplitQuery([]string{filepath.Join(os.Getenv("R5S_ROOT"), "schema/postgresql/v12/temporal/schema.sql")})) {
		check(a.Exec(st))
	}
	_ = a.Close()
	if Getenv("R5S_PROXY", "1") == "1" {
		e.Proxy = NewProxy(r, direct)
		e.SQL.ConnectAddr = e.Proxy.Addr
	}
	e.H = NewHealth(r, fmt.Sprintf("postgres://temporal:temporal@%s/%s?sslmode=disable", direct, name))
	m, l, ser := NewMetrics(r), Logger{r}, serialization.NewSerializer()
	e.Store = psql.NewFactory(*e.SQL, resolver.NewNoopResolver(), "active", l, m, ser)
	pc := &config.Persistence{DefaultStore: "default", NumHistoryShards: 64, DataStores: map[string]config.DataStore{"default": {SQL: e.SQL}}}
	e.Factory = client.FactoryProvider(client.NewFactoryParams{
		DataStoreFactory: e.Store, EventBlobCache: p.NewEventsBlobCache(1<<20, time.Minute, l), Cfg: pc,
		PersistenceMaxQPS:                  client.PersistenceMaxQps(dynamicconfig.HistoryPersistenceMaxQPS.Get(e.DC)),
		PersistenceNamespaceMaxQPS:         client.PersistenceNamespaceMaxQps(dynamicconfig.HistoryPersistenceNamespaceMaxQPS.Get(e.DC)),
		PersistencePerShardNamespaceMaxQPS: client.PersistencePerShardNamespaceMaxQPS(dynamicconfig.HistoryPersistencePerShardNamespaceMaxQPS.Get(e.DC)),
		OperatorRPSRatio:                   client.OperatorRPSRatio(dynamicconfig.OperatorRPSRatio.Get(e.DC)),
		PersistenceBurstRatio:              client.PersistenceBurstRatio(dynamicconfig.PersistenceQPSBurstRatio.Get(e.DC)),
		ClusterName:                        "active", ServiceName: primitives.HistoryService, MetricsHandler: m, Logger: l,
		HealthSignals:                               p.NoopHealthSignalAggregator,
		DynamicRateLimitingParams:                   client.DynamicRateLimitingParams(dynamicconfig.HistoryPersistenceDynamicRateLimitingParams.Get(e.DC)),
		EnableDataLossMetrics:                       client.EnableDataLossMetrics(dynamicconfig.EnableDataLossMetrics.Get(e.DC)),
		EnableBestEffortDeleteTasksOnWorkflowUpdate: client.EnableBestEffortDeleteTasksOnWorkflowUpdate(dynamicconfig.EnableBestEffortDeleteTasksOnWorkflowUpdate.Get(e.DC)),
		Serializer:                                  ser,
	})
	e.Shards = must(e.Factory.NewShardManager())
	e.Cluster = must(e.Factory.NewClusterMetadataManager())
	r.E("setup", "", "database", name, "pool", e.SQL.MaxConns, "shard_io_timeout_s", e.IOTimeut.Seconds(), "proxy", e.Proxy != nil)
	return e
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func Info(id int32) *persistencespb.ShardInfo {
	return &persistencespb.ShardInfo{ShardId: id, RangeId: 1}
}

// Warm creates the shard rows, opens the whole pool, and waits until the first connect is more than a second ago, as it
// would be on a running server.
func (e *Env) Warm() {
	ctx := headers.SetCallerInfo(context.Background(), headers.SystemBackgroundHighCallerInfo)
	for id := int32(1); id <= 60; id++ {
		must(e.Shards.GetOrCreateShard(ctx, &p.GetOrCreateShardRequest{ShardID: id, InitialShardInfo: Info(id)}))
	}
	var wg sync.WaitGroup
	for i := range e.SQL.MaxConns {
		wg.Go(func() {
			for range 10 {
				check(e.Shards.UpdateShard(ctx, &p.UpdateShardRequest{ShardInfo: Info(int32(i%40 + 1)), PreviousRangeID: 1}))
			}
		})
	}
	wg.Wait()
	time.Sleep(1200 * time.Millisecond)
	if e.Proxy != nil {
		_, n := e.Proxy.Open()
		e.R.E("warm", "", "connections", n)
	}
}

// Update is one UpdateShard with the context that the shard context builds: lifecycle context plus shardIOTimeout, high
// background caller info (service/history/shard/context_impl.go, newIOContext).
func (e *Env) Update(caller, phase string, shard int32, timeout time.Duration) error {
	return e.R.Call(caller, "UpdateShard", phase, timeout, headers.SetCallerInfo(context.Background(), headers.SystemBackgroundHighCallerInfo), func(ctx context.Context) error {
		return e.Shards.UpdateShard(ctx, &p.UpdateShardRequest{ShardInfo: Info(shard), PreviousRangeID: 1})
	})
}

// Unrelated runs callers that share only the pool with the target calls: other shards, a read, and the membership
// heartbeat. They call every 10 ms until the returned function is called.
func (e *Env) Unrelated(phase string) (stop func()) {
	var done atomic.Bool
	var wg sync.WaitGroup
	bg := headers.SetCallerInfo(context.Background(), headers.SystemBackgroundHighCallerInfo)
	loop := func(f func()) {
		wg.Go(func() {
			for !done.Load() {
				f()
				time.Sleep(10 * time.Millisecond)
			}
		})
	}
	for i := int32(1); i <= 3; i++ {
		loop(func() { _ = e.Update(fmt.Sprintf("unrelated-update-%d", i), phase, 50+i, e.IOTimeut) })
	}
	loop(func() {
		_ = e.R.Call("unrelated-read-1", "GetOrCreateShard", phase, e.IOTimeut, bg, func(ctx context.Context) error {
			_, err := e.Shards.GetOrCreateShard(ctx, &p.GetOrCreateShardRequest{ShardID: 54})
			return err
		})
	})
	loop(func() { // the production heartbeat has no deadline
		_ = e.R.Call("unrelated-heartbeat-1", "UpsertClusterMembership", phase, 0, bg, func(ctx context.Context) error {
			return e.Cluster.UpsertClusterMembership(ctx, &p.UpsertClusterMembershipRequest{Role: p.History, HostID: []byte("r5s-host-id-0001"), RPCAddress: net.ParseIP("127.0.0.1"), RPCPort: 7234, SessionStart: time.Now().UTC(), RecordExpiry: 48 * time.Hour})
		})
	})
	for _, f := range e.Others {
		loop(func() { f(phase) })
	}
	return func() { done.Store(true); wg.Wait() }
}

// Stages records what every connection is waiting for.
func (e *Env) Stages(at string) {
	if e.Proxy == nil {
		return
	}
	w, n := e.Proxy.Open()
	e.R.E("stages", "", "at", at, "connections", n, "waiting", w)
}

// Gate holds the n-th PREPARE of UPDATE shards in the proxy until Release. That decides only when the stall begins.
type Gate struct {
	arrived chan int
	release chan struct{}
}

func (e *Env) NewGate() *Gate {
	g := &Gate{arrived: make(chan int, 64), release: make(chan struct{})}
	f := func(s int, stage, shard string) {
		if stage != "UPDATE_SHARD.PREPARE" {
			return
		}
		select {
		case <-g.release:
			return
		default:
		}
		e.R.E("gate_hold", "", "conn", s, "stage", stage, "shard", shard)
		g.arrived <- s
		<-g.release
		e.R.E("gate_forward", "", "conn", s, "stage", stage, "shard", shard)
	}
	e.Proxy.Gate.Store(&f)
	return g
}

func (g *Gate) Wait(n int) bool {
	for range n {
		select {
		case <-g.arrived:
		case <-time.After(3 * time.Second):
			return false
		}
	}
	return true
}

func (e *Env) ReleaseGate(g *Gate) { e.Proxy.Gate.Store(nil); close(g.release) }

func (e *Env) After(t time.Time, what string) {
	// unrelated callers start only after PostgreSQL has answered the independent check again
	e.H.WaitHealthy(t)
	e.R.E("unrelated_start", "", "why", what)
	stop := e.Unrelated("after")
	time.Sleep(3 * time.Second)
	stop()
}

// ---------------------------------------------------------------- scenarios

// Aligned (A, D, E, N1): k UpdateShard calls wait for the answer to PREPARE of UPDATE shards when the server freezes.
func (e *Env) Aligned(k int, timeout time.Duration, stall bool, call func(caller string, i int)) {
	g := e.NewGate()
	e.R.WireOn.Store(true)
	var wg sync.WaitGroup
	for i := 1; i <= k; i++ {
		wg.Go(func() { call(fmt.Sprintf("target-%d", i), i) })
	}
	if !g.Wait(k) {
		e.R.E("invalid", "", "why", "not every target reached PREPARE")
		e.ReleaseGate(g)
		wg.Wait()
		return
	}
	begin := time.Now()
	if stall {
		begin = e.C.Pause()
	}
	e.ReleaseGate(g)
	time.Sleep(50 * time.Millisecond)
	e.Stages("50 ms after the freeze")
	if stall {
		e.during(begin)
		e.After(e.C.Unpause(), "server resumed")
	} else {
		e.After(begin, "no stall")
	}
	wg.Wait()
}

func (e *Env) during(begin time.Time) {
	time.Sleep(time.Until(begin.Add(1 * time.Second)))
	e.R.Stacks("1 s into the stall")
	time.Sleep(time.Until(begin.Add(5500 * time.Millisecond)))
	e.R.Stacks("5.5 s into the stall")
	e.Stages("5.5 s into the stall")
	time.Sleep(time.Until(begin.Add(Stall)))
}

// Natural (E2, N2): w callers update their own shards without a pause in between, and the server freezes at a random
// moment. Nothing is held. The proxy, if there is one, only reports the stages that happen to be open.
func (e *Env) Natural(w int, timeout time.Duration, stall bool, call func(caller string, i int)) {
	var halt atomic.Bool
	var wg sync.WaitGroup
	for i := 1; i <= w; i++ {
		wg.Go(func() {
			for !halt.Load() {
				call(fmt.Sprintf("target-%d", i), i)
			}
		})
	}
	time.Sleep(1500*time.Millisecond + time.Duration(rand.Intn(500_000))*time.Microsecond)
	e.R.WireOn.Store(true)
	begin := time.Now()
	if stall {
		begin = e.C.Pause()
	}
	halt.Store(true) // no new target calls: later errors can only come from calls that were open at the freeze
	e.Stages("freeze")
	if stall {
		e.during(begin)
		e.After(e.C.Unpause(), "server resumed")
	} else {
		e.After(begin, "no stall")
	}
	wg.Wait()
}

// RowLock (B): another session holds the k shard rows for 6 s. The server stays healthy.
func (e *Env) RowLock(k int, call func(caller string, i int)) {
	bg := context.Background()
	blocker := must(e.H.DB.Conn(bg))
	must(blocker.ExecContext(bg, "BEGIN"))
	for i := 1; i <= k; i++ {
		must(blocker.ExecContext(bg, "SELECT range_id FROM shards WHERE shard_id = $1 FOR UPDATE", i))
	}
	e.R.WireOn.Store(true)
	begin := e.R.E("rows_locked", "", "rows", k)
	var wg sync.WaitGroup
	for i := 1; i <= k; i++ {
		wg.Go(func() { call(fmt.Sprintf("target-%d", i), i) })
	}
	waiting := func(at string) {
		rows := must(e.H.DB.Query("SELECT pid, wait_event_type, wait_event, state, query FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"))
		defer func() { _ = rows.Close() }()
		for rows.Next() {
			var pid int
			var a, b, c, q string
			check(rows.Scan(&pid, &a, &b, &c, &q))
			e.R.E("pg_lock_wait", "", "at", at, "pid", pid, "wait", a+"/"+b, "state", c, "query", q)
		}
	}
	time.Sleep(time.Until(begin.Add(1 * time.Second)))
	waiting("1 s")
	e.Stages("1 s into the wait")
	e.R.Stacks("1 s into the wait")
	time.Sleep(time.Until(begin.Add(4500 * time.Millisecond)))
	waiting("4.5 s")
	stop := e.Unrelated("after") // the server is healthy all the time
	e.R.E("unrelated_start", "", "why", "server is healthy during a row lock")
	time.Sleep(time.Until(begin.Add(5500 * time.Millisecond)))
	e.R.Stacks("5.5 s into the wait")
	time.Sleep(time.Until(begin.Add(Stall)))
	must(blocker.ExecContext(bg, "ROLLBACK"))
	e.R.E("rows_released", "")
	_ = blocker.Close()
	wg.Wait()
	time.Sleep(time.Until(begin.Add(8 * time.Second)))
	stop()
}

// PoolWait (C): open transactions hold every connection of the pool for 6 s. The server stays healthy.
func (e *Env) PoolWait(k int, call func(caller string, i int)) {
	db := must(e.Store.GetDB())
	var held []sqlplugin.Tx
	for range e.SQL.MaxConns {
		held = append(held, must(db.BeginTx(context.Background())))
	}
	e.R.WireOn.Store(true)
	begin := e.R.E("pool_exhausted", "", "held", len(held))
	var wg sync.WaitGroup
	for i := 1; i <= k; i++ {
		wg.Go(func() { call(fmt.Sprintf("target-%d", i), i) })
	}
	time.Sleep(time.Until(begin.Add(1 * time.Second)))
	e.Stages("1 s into the wait")
	e.R.Stacks("1 s into the wait")
	time.Sleep(time.Until(begin.Add(5500 * time.Millisecond)))
	e.R.Stacks("5.5 s into the wait")
	time.Sleep(time.Until(begin.Add(Stall)))
	t := time.Now()
	for _, tx := range held {
		check(tx.Rollback())
	}
	e.R.E("pool_released", "")
	wg.Wait()
	e.After(t, "connections released")
}

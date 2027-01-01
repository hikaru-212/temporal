package tests

import (
	"context"
	"math/rand"
	"os"
	"sync"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
	persistencespb "go.temporal.io/server/api/persistence/v1"
	"go.temporal.io/server/common/log"
	"go.temporal.io/server/common/metrics"
	"go.temporal.io/server/common/metrics/metricstest"
	p "go.temporal.io/server/common/persistence"
	"go.temporal.io/server/common/persistence/serialization"
	"go.temporal.io/server/common/persistence/sql"
	"go.temporal.io/server/common/resolver"
)

// Eight callers update their own shard row through one SQL store. The database is healthy. Two callers
// use deadlines of 0.3 to 3 ms, the other six have none. How many calls of the other six fail?
func TestProbeExpiredDeadlines(t *testing.T) {
	plugin := os.Getenv("PROBE_PLUGIN") // postgres12 or postgres12_pgx
	cfg := NewPostgreSQLConfig(plugin, nil)
	SetupPostgreSQLDatabase(t, cfg)
	SetupPostgreSQLSchema(t, cfg)
	cfg.MaxConns, cfg.MaxIdleConns = 10, 10
	capture := metricstest.NewCaptureHandler()
	recording := capture.StartCapture()
	f := sql.NewFactory(*cfg, resolver.NewNoopResolver(), "probe", log.NewNoopLogger(), capture, serialization.NewSerializer())
	defer f.Close()
	store, err := f.NewShardStore()
	require.NoError(t, err)
	shards := p.NewShardManager(store, serialization.NewSerializer())
	info := func(id int32) *persistencespb.ShardInfo { return &persistencespb.ShardInfo{ShardId: id, RangeId: 1} }
	for id := int32(1); id <= 8; id++ {
		_, err := shards.GetOrCreateShard(t.Context(), &p.GetOrCreateShardRequest{ShardID: id, InitialShardInfo: info(id)})
		require.NoError(t, err)
	}
	time.Sleep(1100 * time.Millisecond) // the initial connect counts as a refresh

	var mu sync.Mutex
	var wg sync.WaitGroup
	var short, others, othersFailed int
	kinds := map[string]int{}
	end := time.Now().Add(15 * time.Second)
	for id := int32(1); id <= 8; id++ {
		wg.Go(func() {
			r := rand.New(rand.NewSource(int64(id)))
			for time.Now().Before(end) {
				ctx, cancel, pause := t.Context(), context.CancelFunc(func() {}), 10*time.Millisecond
				if id <= 2 {
					ctx, cancel = context.WithTimeout(ctx, time.Duration(300+r.Intn(2700))*time.Microsecond)
					pause = 50 * time.Millisecond
				}
				err := shards.UpdateShard(ctx, &p.UpdateShardRequest{ShardInfo: info(id), PreviousRangeID: 1})
				cancel()
				mu.Lock()
				if id <= 2 {
					short++
				} else {
					others++
					if err != nil {
						othersFailed++
						kinds[err.Error()]++
					}
				}
				mu.Unlock()
				time.Sleep(pause)
			}
		})
	}
	wg.Wait()
	snap := recording.Snapshot()
	attempts, notDone := len(snap[metrics.PersistenceSessionRefreshAttempts.Name()]), len(snap[metrics.PersistenceSessionRefreshFailures.Name()])
	t.Logf("PROBE %s: %d calls with a short deadline; of %d calls without, %d failed; pool replaced %d times in 15 s", plugin, short, others, othersFailed, attempts-notDone-1)
	for k, n := range kinds {
		t.Logf("PROBE %6d x %s", n, k)
	}
}

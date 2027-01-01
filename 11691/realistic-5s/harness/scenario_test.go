package r5s

import (
	"testing"
	"time"
)

// TestScenario runs one scenario once, with Temporal's ShardManager as the History service gets it. It only records;
// analyze.py judges the events.
func TestScenario(t *testing.T) {
	r := NewRec()
	out := Getenv("R5S_OUT", "")
	if out == "" {
		t.Skip("R5S_OUT is not set")
	}
	hook := InstallHook(r)
	scen, k := Getenv("R5S_SCENARIO", "A"), GetInt("R5S_K", 1)
	r.E("run", "", "scenario", scen, "version", Getenv("R5S_VERSION", ""), "rep", GetInt("R5S_REP", 0), "k", k, "path", "ShardManager", "instrumented", hook)
	e := Setup(r)
	e.Warm()
	stop := e.Unrelated("before")
	time.Sleep(300 * time.Millisecond)
	stop()
	call := func(timeout time.Duration) func(string, int) {
		return func(caller string, i int) { _ = e.Update(caller, "target", int32(i), timeout) }
	}
	five := e.IOTimeut
	switch scen {
	case "A", "E":
		e.Aligned(k, five, true, call(five))
	case "D":
		e.Aligned(k, 30*time.Second, true, call(30*time.Second))
	case "N1":
		e.Aligned(k, five, false, call(five))
	case "E2":
		e.Natural(k, five, true, call(five))
	case "N2":
		e.Natural(k, five, false, call(five))
	case "B":
		e.RowLock(k, call(five))
	case "C":
		e.PoolWait(k, call(five))
	default:
		t.Fatal("unknown scenario " + scen)
	}
	e.H.Close()
	e.Factory.Close()
	e.Store.Close()
	if err := r.Write(out); err != nil {
		t.Fatal(err)
	}
}

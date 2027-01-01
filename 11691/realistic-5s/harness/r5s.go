// Package r5s is a test-only harness for temporalio/temporal issue 11691. It is copied into scratch worktrees and is not
// meant to be merged. It contains: an event recorder, a pass-through PostgreSQL wire proxy that knows at which SQL stage
// each connection is, control of the PostgreSQL container (pause/unpause), and a health check that does not use Temporal.
package r5s

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/lib/pq"
	"go.temporal.io/server/common/log"
	"go.temporal.io/server/common/log/tag"
	"go.temporal.io/server/common/metrics"
)

// ---------------------------------------------------------------- recorder

type Event struct {
	T      float64        `json:"t_ms"`
	Wall   string         `json:"wall"`
	Kind   string         `json:"kind"`
	Caller string         `json:"caller,omitempty"`
	D      map[string]any `json:"d,omitempty"`
	at     time.Time
}

type Rec struct {
	Start  time.Time
	mu     sync.Mutex
	ev     []Event
	goids  sync.Map // goroutine id -> caller name
	WireOn atomic.Bool
}

func NewRec() *Rec { return &Rec{Start: time.Now()} }

func (r *Rec) E(kind, caller string, kv ...any) time.Time {
	now := time.Now()
	r.At(now, kind, caller, kv...)
	return now
}

func (r *Rec) At(now time.Time, kind, caller string, kv ...any) {
	d := make(map[string]any, len(kv)/2)
	for i := 0; i+1 < len(kv); i += 2 {
		d[kv[i].(string)] = kv[i+1]
	}
	r.mu.Lock()
	r.ev = append(r.ev, Event{at: now, Kind: kind, Caller: caller, D: d})
	r.mu.Unlock()
}

func (r *Rec) Ms(t time.Time) float64 {
	return float64(t.Sub(r.Start).Microseconds()) / 1000
}

func (r *Rec) Write(path string) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	sort.SliceStable(r.ev, func(i, j int) bool { return r.ev[i].at.Before(r.ev[j].at) })
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	for _, e := range r.ev {
		e.T, e.Wall = r.Ms(e.at), e.at.UTC().Format("15:04:05.000000")
		if err := enc.Encode(e); err != nil {
			return err
		}
	}
	return os.WriteFile(path, b.Bytes(), 0o644)
}

func Goid() string {
	var b [64]byte
	s := string(b[:runtime.Stack(b[:], false)])
	return strings.Fields(strings.TrimPrefix(s, "goroutine "))[0]
}

func (r *Rec) Bind(caller string) func() {
	id := Goid()
	r.goids.Store(id, caller)
	return func() { r.goids.Delete(id) }
}

func (r *Rec) Who() string {
	if v, ok := r.goids.Load(Goid()); ok {
		return v.(string)
	}
	return ""
}

// Chain describes an error and everything it wraps.
func Chain(err error) (chain []string, sqlstate string) {
	for e := err; e != nil; e = errors.Unwrap(e) {
		chain = append(chain, fmt.Sprintf("%T: %s", e, e.Error()))
		if p, ok := e.(*pq.Error); ok {
			sqlstate = string(p.Code)
		}
	}
	return
}

// Hook is installed in sqlplugin by the instrumented builds. See instrument.py.
func (r *Rec) Hook(kind string, kv ...any) {
	out := []any{}
	for i := 0; i+1 < len(kv); i += 2 {
		k, v := kv[i].(string), kv[i+1]
		if err, ok := v.(error); ok {
			c, st := Chain(err)
			out = append(out, k, err.Error(), k+"_chain", c, k+"_sqlstate", st)
			continue
		}
		out = append(out, k, v)
	}
	if strings.HasSuffix(kind, "_in") {
		out = append(out, "via", frames(4, 12, "sqlplugin/postgresql", "persistence/sql."))
	}
	r.E(kind, r.Who(), out...)
}

func frames(skip, n int, want ...string) []string {
	pcs := make([]uintptr, 40)
	fs := runtime.CallersFrames(pcs[:runtime.Callers(skip, pcs)])
	var out []string
	for {
		f, more := fs.Next()
		for _, w := range want {
			if strings.Contains(f.Function, w) && len(out) < n {
				out = append(out, f.Function[strings.LastIndex(f.Function, "/")+1:])
				break
			}
		}
		if !more {
			return out
		}
	}
}

// Stacks records where each registered caller is blocked right now.
func (r *Rec) Stacks(label string) {
	buf := make([]byte, 8<<20)
	all := string(buf[:runtime.Stack(buf, true)])
	for _, g := range strings.Split(all, "\n\n") {
		f := strings.Fields(g)
		if len(f) < 2 {
			continue
		}
		who, ok := r.goids.Load(f[1])
		if !ok {
			continue
		}
		var fn []string
		for _, l := range strings.Split(g, "\n")[1:] {
			if strings.HasPrefix(l, "\t") || strings.HasPrefix(l, "created by") {
				continue
			}
			if i := strings.LastIndex(l, "("); i > 0 {
				l = l[:i]
			}
			fn = append(fn, l[strings.LastIndex(l, "/")+1:])
			if len(fn) == 24 {
				break
			}
		}
		r.E("stack", who.(string), "label", label, "frames", fn)
	}
}

// ---------------------------------------------------------------- logger and metrics given to the production code

type Logger struct{ R *Rec }

func (l Logger) put(level, msg string, tags []tag.Tag) {
	d := []any{"level", level, "msg", msg}
	for _, t := range tags {
		if v := fmt.Sprint(t.Value()); len(v) < 400 {
			d = append(d, "tag_"+t.Key(), v)
		}
	}
	l.R.E("log", l.R.Who(), d...)
}
func (l Logger) Debug(string, ...tag.Tag) {}
func (l Logger) Info(msg string, t ...tag.Tag) {
	if msg == "Acquired shard" {
		l.put("info", msg, t)
	}
}
func (l Logger) Warn(msg string, t ...tag.Tag)   { l.put("warn", msg, t) }
func (l Logger) Error(msg string, t ...tag.Tag)  { l.put("error", msg, t) }
func (l Logger) DPanic(msg string, t ...tag.Tag) { l.put("dpanic", msg, t) }
func (l Logger) Panic(msg string, t ...tag.Tag)  { l.put("panic", msg, t); panic(msg) }
func (l Logger) Fatal(msg string, t ...tag.Tag)  { l.put("fatal", msg, t); panic(msg) }

var _ log.Logger = Logger{}

// Metrics records only the two pool refresh counters.
type Metrics struct {
	metrics.Handler
	R    *Rec
	tags []metrics.Tag
}

func NewMetrics(r *Rec) metrics.Handler { return Metrics{Handler: metrics.NoopMetricsHandler, R: r} }

func (m Metrics) WithTags(t ...metrics.Tag) metrics.Handler {
	m.tags = append(append([]metrics.Tag{}, m.tags...), t...)
	return m
}

func (m Metrics) Counter(name string) metrics.CounterIface {
	if !strings.HasPrefix(name, "persistence_session_refresh") {
		return m.Handler.Counter(name)
	}
	return metrics.CounterFunc(func(v int64, extra ...metrics.Tag) {
		reason := ""
		for _, t := range append(append([]metrics.Tag{}, m.tags...), extra...) {
			reason += fmt.Sprintf("%v ", t)
		}
		m.R.E("metric", m.R.Who(), "name", name, "v", v, "tags", strings.TrimSpace(reason))
	})
}

// ---------------------------------------------------------------- calls

// Call runs fn with a deadline and records start, expiry and result.
func (r *Rec) Call(caller, op, phase string, timeout time.Duration, parent context.Context, fn func(context.Context) error) error {
	defer r.Bind(caller)()
	ctx, cancel := parent, context.CancelFunc(func() {})
	var deadline time.Time
	kv := []any{"op", op, "phase", phase}
	start := time.Now()
	if timeout > 0 {
		ctx, cancel = context.WithTimeout(parent, timeout)
		deadline, _ = ctx.Deadline()
		kv = append(kv, "deadline_ms", r.Ms(deadline), "timeout_s", timeout.Seconds())
		defer r.WatchDeadline(ctx, caller)()
	}
	r.At(start, "call_start", caller, kv...)
	err := fn(ctx)
	end := time.Now()
	kv = []any{"op", op, "phase", phase, "start_ms", r.Ms(start), "took_ms", float64(end.Sub(start).Microseconds()) / 1000, "ok", err == nil}
	if timeout > 0 {
		kv = append(kv, "after_deadline_ms", float64(end.Sub(deadline).Microseconds())/1000, "ctx_err", fmt.Sprint(ctx.Err()))
	}
	if err != nil {
		c, _ := Chain(err)
		kv = append(kv, "err", err.Error(), "err_chain", c)
	}
	r.At(end, "call_end", caller, kv...)
	cancel()
	return err
}

// WatchDeadline records the moment at which ctx really expires.
func (r *Rec) WatchDeadline(ctx context.Context, caller string) func() {
	stop := context.AfterFunc(ctx, func() {
		if ctx.Err() == context.DeadlineExceeded {
			r.E("deadline_expired", caller)
		}
	})
	return func() { stop() }
}

// ---------------------------------------------------------------- PostgreSQL wire proxy

type Session struct {
	ID    int     `json:"conn"`
	Stage string  `json:"stage"` // request that the server has not answered yet
	Shard string  `json:"shard,omitempty"`
	Since float64 `json:"since_ms"`
	since time.Time
	pid   uint32
	stmt  string
	mu    sync.Mutex
}

type Proxy struct {
	Addr, Up string
	R        *Rec
	Gate     atomic.Pointer[func(s int, stage, shard string)]
	ln       net.Listener
	mu       sync.Mutex
	sess     map[int]*Session
	next     int
}

func NewProxy(r *Rec, up string) *Proxy {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	p := &Proxy{Addr: ln.Addr().String(), Up: up, R: r, ln: ln, sess: map[int]*Session{}}
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go p.serve(c)
		}
	}()
	return p
}

func (p *Proxy) Close() { _ = p.ln.Close() }

// Open returns the stage of every connection that waits for an answer, and the number of connections.
func (p *Proxy) Open() (waiting []Session, total int) {
	p.mu.Lock()
	defer p.mu.Unlock()
	for _, s := range p.sess {
		s.mu.Lock()
		if s.Stage != "" {
			waiting = append(waiting, Session{ID: s.ID, Stage: s.Stage, Shard: s.Shard, Since: p.R.Ms(s.since)})
		}
		s.mu.Unlock()
	}
	sort.Slice(waiting, func(i, j int) bool { return waiting[i].ID < waiting[j].ID })
	return waiting, len(p.sess)
}

func (p *Proxy) serve(c net.Conn) {
	defer func() { _ = c.Close() }()
	first := make([]byte, 8)
	if _, err := io.ReadFull(c, first); err != nil {
		return
	}
	n, code := int(binary.BigEndian.Uint32(first)), binary.BigEndian.Uint32(first[4:])
	rest := make([]byte, n-8)
	if _, err := io.ReadFull(c, rest); err != nil {
		return
	}
	u, err := net.Dial("tcp", p.Up)
	if err != nil {
		p.R.E("proxy_dial_error", "", "err", err.Error())
		return
	}
	defer func() { _ = u.Close() }()
	if code == 80877102 { // CancelRequest: a separate connection, sent by lib/pq when a context ends
		pid, target, shard := binary.BigEndian.Uint32(rest), 0, ""
		p.mu.Lock()
		for _, s := range p.sess {
			s.mu.Lock()
			if s.pid == pid {
				target, shard = s.ID, s.Shard
			}
			s.mu.Unlock()
		}
		p.mu.Unlock()
		p.R.E("cancel_request_sent", "", "conn", target, "shard", shard)
		_, _ = u.Write(append(first, rest...))
		_, _ = io.Copy(io.Discard, u)
		p.R.E("cancel_request_done", "", "conn", target, "shard", shard)
		return
	}
	p.mu.Lock()
	p.next++
	s := &Session{ID: p.next}
	p.sess[s.ID] = s
	p.mu.Unlock()
	p.R.E("conn_open", "", "conn", s.ID)
	defer func() {
		p.mu.Lock()
		delete(p.sess, s.ID)
		p.mu.Unlock()
		p.R.E("conn_closed", "", "conn", s.ID)
	}()
	if _, err := u.Write(append(first, rest...)); err != nil {
		return
	}
	go func() {
		p.fromServer(s, u, c)
		_ = c.Close()
		_ = u.Close()
	}()
	p.fromClient(s, c, u)
}

func label(q string) string {
	q = strings.Join(strings.Fields(q), " ")
	switch {
	case strings.HasPrefix(q, "SELECT range_id FROM shards") && strings.HasSuffix(q, "FOR UPDATE"):
		return "SELECT_SHARD_FOR_UPDATE"
	case strings.HasPrefix(q, "UPDATE shards"):
		return "UPDATE_SHARD"
	case strings.HasPrefix(q, "BEGIN"):
		return "BEGIN"
	case q == "COMMIT", q == "ROLLBACK":
		return q
	case q == ";":
		return "PING"
	}
	if len(q) > 60 {
		q = q[:60]
	}
	return q
}

func cstr(b []byte) (string, []byte) {
	i := bytes.IndexByte(b, 0)
	if i < 0 {
		return string(b), nil
	}
	return string(b[:i]), b[i+1:]
}

func bindParams(b []byte) (out []string) {
	defer func() { _ = recover() }()
	_, b = cstr(b)
	_, b = cstr(b)
	nf := int(binary.BigEndian.Uint16(b))
	b = b[2+2*nf:]
	np := int(binary.BigEndian.Uint16(b))
	b = b[2:]
	for range np {
		l := int(int32(binary.BigEndian.Uint32(b)))
		b = b[4:]
		if l < 0 {
			out = append(out, "")
			continue
		}
		v := b[:l]
		if l > 24 {
			v = v[:24]
		}
		out = append(out, string(v))
		b = b[l:]
	}
	return
}

// split cuts complete messages off acc and calls f for each of them.
func split(acc []byte, f func(t byte, body []byte)) []byte {
	for len(acc) >= 5 {
		n := int(binary.BigEndian.Uint32(acc[1:])) + 1
		if len(acc) < n {
			break
		}
		f(acc[0], acc[5:n])
		acc = acc[n:]
	}
	return acc
}

func (p *Proxy) fromClient(s *Session, c, u net.Conn) {
	buf, acc := make([]byte, 64<<10), []byte(nil)
	for {
		n, err := c.Read(buf)
		if n > 0 {
			stage := ""
			acc = split(append(acc, buf[:n]...), func(t byte, body []byte) {
				switch t {
				case 'P':
					_, q := cstr(body)
					s.stmt, _ = cstr(q)
					s.stmt = label(s.stmt)
					stage = s.stmt + ".PREPARE"
				case 'B':
					stage = s.stmt + ".EXECUTE"
					if ps := bindParams(body); s.stmt == "SELECT_SHARD_FOR_UPDATE" && len(ps) > 0 {
						s.mu.Lock()
						s.Shard = ps[0]
						s.mu.Unlock()
					}
				case 'Q':
					q, _ := cstr(body)
					stage = label(q)
				}
			})
			if stage != "" {
				now := time.Now()
				s.mu.Lock()
				if stage == "BEGIN" {
					s.Shard = ""
				}
				s.Stage, s.since = stage, now
				shard := s.Shard
				s.mu.Unlock()
				if p.R.WireOn.Load() {
					p.R.At(now, "wire_request", "", "conn", s.ID, "stage", stage, "shard", shard)
				}
				if g := p.Gate.Load(); g != nil {
					(*g)(s.ID, stage, shard)
				}
			}
			if _, werr := u.Write(buf[:n]); werr != nil {
				return
			}
		}
		if err != nil {
			_ = u.Close()
			return
		}
	}
}

func (p *Proxy) fromServer(s *Session, u, c net.Conn) {
	buf, acc, code := make([]byte, 64<<10), []byte(nil), ""
	for {
		n, err := u.Read(buf)
		if n > 0 {
			acc = split(append(acc, buf[:n]...), func(t byte, body []byte) {
				switch t {
				case 'K':
					s.mu.Lock()
					s.pid = binary.BigEndian.Uint32(body)
					s.mu.Unlock()
				case 'E':
					for b := body; len(b) > 1; {
						f := b[0]
						var v string
						v, b = cstr(b[1:])
						if f == 'C' {
							code = v
						}
					}
				case 'Z':
					now := time.Now()
					s.mu.Lock()
					stage, since, shard := s.Stage, s.since, s.Shard
					s.Stage = ""
					s.mu.Unlock()
					if stage != "" && p.R.WireOn.Load() {
						p.R.At(now, "wire_reply", "", "conn", s.ID, "stage", stage, "shard", shard, "waited_ms", float64(now.Sub(since).Microseconds())/1000, "sqlstate", code, "tx", string(body))
					}
					code = ""
				}
			})
			if _, werr := c.Write(buf[:n]); werr != nil {
				return
			}
		}
		if err != nil {
			return
		}
	}
}

// ---------------------------------------------------------------- container

type Container struct {
	Name string
	R    *Rec
	cl   http.Client
}

func NewContainer(name string, r *Rec) *Container {
	return &Container{Name: name, R: r, cl: http.Client{Transport: &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", "/var/run/docker.sock")
	}}}}
}

func (c *Container) do(method, action string) string {
	rq, _ := http.NewRequest(method, "http://docker/containers/"+c.Name+"/"+action, nil)
	rs, err := c.cl.Do(rq)
	if err != nil {
		panic(err)
	}
	defer func() { _ = rs.Body.Close() }()
	b, _ := io.ReadAll(rs.Body)
	if rs.StatusCode >= 300 {
		panic(fmt.Sprintf("docker %s: %d %s", action, rs.StatusCode, b))
	}
	return string(b)
}

// Pause freezes every process of the PostgreSQL container and returns after Docker has confirmed it.
func (c *Container) Pause() time.Time {
	c.R.E("pause_requested", "")
	c.do("POST", "pause")
	t := c.R.E("server_frozen", "")
	var st struct{ State struct{ Paused bool } }
	_ = json.Unmarshal([]byte(c.do("GET", "json")), &st)
	c.R.E("docker_state", "", "paused", st.State.Paused)
	return t
}

func (c *Container) Unpause() time.Time {
	t := c.R.E("resume_requested", "")
	c.do("POST", "unpause")
	c.R.E("server_resumed", "")
	return t
}

// ---------------------------------------------------------------- independent health check

type Health struct {
	R    *Rec
	dsn  string
	DB   *sql.DB
	stop chan struct{}
	wg   sync.WaitGroup
	mu   sync.Mutex
	ok   []time.Time // start times of successful checks
}

// NewHealth checks PostgreSQL directly, without Temporal and without the proxy: one query every 5 ms on an open
// connection, and one new connection plus query every 50 ms.
func NewHealth(r *Rec, dsn string) *Health {
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		panic(err)
	}
	h := &Health{R: r, dsn: dsn, DB: db, stop: make(chan struct{})}
	check := func(kind string, every time.Duration, f func() error) {
		for {
			select {
			case <-h.stop:
				return
			case <-time.After(every):
			}
			s := time.Now()
			err := f()
			took := time.Since(s)
			if err == nil && kind == "query" {
				h.mu.Lock()
				h.ok = append(h.ok, s)
				h.mu.Unlock()
			}
			if err != nil || took > 100*time.Millisecond || kind == "connect" {
				r.E("health_"+kind, "", "ok", err == nil, "start_ms", r.Ms(s), "took_ms", float64(took.Microseconds())/1000, "err", fmt.Sprint(err))
			}
		}
	}
	one := sql.OpenDB(must(pq.NewConnector(dsn)))
	one.SetMaxOpenConns(1)
	h.wg.Add(2)
	go func() {
		defer h.wg.Done()
		defer func() { _ = one.Close() }()
		check("query", 5*time.Millisecond, func() error { var x int; return one.QueryRow("SELECT 1").Scan(&x) })
	}()
	go func() {
		defer h.wg.Done()
		check("connect", 50*time.Millisecond, func() error {
			d := sql.OpenDB(must(pq.NewConnector(dsn)))
			defer func() { _ = d.Close() }()
			var x int
			return d.QueryRow("SELECT 1").Scan(&x)
		})
	}()
	return h
}

// WaitHealthy returns when a check that began after t has succeeded.
func (h *Health) WaitHealthy(t time.Time) time.Time {
	for {
		h.mu.Lock()
		n := len(h.ok)
		good := n > 0 && h.ok[n-1].After(t)
		h.mu.Unlock()
		if good {
			return h.R.E("database_healthy", "")
		}
		time.Sleep(200 * time.Microsecond)
	}
}

func (h *Health) Close() {
	close(h.stop)
	h.wg.Wait()
	h.mu.Lock()
	h.R.E("health_summary", "", "ok_queries", len(h.ok))
	h.mu.Unlock()
	_ = h.DB.Close()
}

func must[T any](v T, err error) T {
	if err != nil {
		panic(err)
	}
	return v
}

func Getenv(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func GetInt(k string, def int) int { return must(strconv.Atoi(Getenv(k, strconv.Itoa(def)))) }

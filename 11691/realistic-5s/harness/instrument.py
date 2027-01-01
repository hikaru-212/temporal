#!/usr/bin/env python3
"""usage: instrument.py WORKTREE. Adds observation points to db_handle.go of a scratch worktree. No decision, order or value changes."""
import sys, re
d = sys.argv[1] + '/common/persistence/sql/sqlplugin/'
s = open(d + 'db_handle.go').read()
def once(old, new):
    global s
    assert s.count(old) == 1, (s.count(old), old)
    s = s.replace(old, new)
once('\tprevConn := h.db.Load()\n\tif prevConn != nil', '\tprevConn := h.db.Load()\n\tr5s("reconnect_enter", "force", force, "had_pool", prevConn != nil, "pool", r5sID(prevConn), "since_last_refresh_ms", float64(h.timeSource.Now().Sub(h.lastRefresh).Microseconds())/1000)\n\tif prevConn != nil')
once('\t\th.db.Store(nil)\n', '\t\tr5s("pool_removed", "pool", r5sID(prevConn))\n\t\th.db.Store(nil)\n')
once('\t\th.logger.Warn("sql handle: did not refresh', '\t\tr5s("refresh_throttled", "had_pool_after", h.db.Load() != nil)\n\t\th.logger.Warn("sql handle: did not refresh')
once('\t\th.logger.Error("sql handle: unable to refresh', '\t\tr5s("refresh_connect_failed", "err", err)\n\t\th.logger.Error("sql handle: unable to refresh')
once('\th.db.Store(newConn)\n', '\th.db.Store(newConn)\n\tr5s("pool_installed", "pool", r5sID(newConn))\n')
once('func (h *DatabaseHandle) ConvertError(err error) error {', 'func (h *DatabaseHandle) convertErrorOriginal(err error) error {')
hook = '''package sqlplugin

import (
	"context"
	"database/sql/driver"
	"errors"
	"fmt"
	"sync/atomic"

	"github.com/jmoiron/sqlx"
)

// R5SHook receives observations. Only for the experiment.
var R5SHook atomic.Pointer[func(kind string, kv ...any)]

func r5s(kind string, kv ...any) {
	if f := R5SHook.Load(); f != nil {
		(*f)(kind, kv...)
	}
}

func r5sID(db *sqlx.DB) string {
	if db == nil {
		return ""
	}
	return fmt.Sprintf("%p", db)
}

func (h *DatabaseHandle) ConvertError(err error) error {
	if err == nil {
		return h.convertErrorOriginal(err)
	}
	r5s("convert_in", "err", err, "is_bad_conn", errors.Is(err, driver.ErrBadConn))
	out := h.convertErrorOriginal(err)
	r5s("convert_out", "err", out, "changed", out != err)
	return out
}

var _ = context.Canceled
'''
if 'func (h *DatabaseHandle) ConvertErrorContext(' in s:
    once('func (h *DatabaseHandle) ConvertErrorContext(ctx context.Context, err error) error {', 'func (h *DatabaseHandle) convertErrorContextOriginal(ctx context.Context, err error) error {')
    hook += '''
func (h *DatabaseHandle) ConvertErrorContext(ctx context.Context, err error) error {
	if err == nil {
		return h.convertErrorContextOriginal(ctx, err)
	}
	r5s("convert_ctx_in", "err", err, "is_bad_conn", errors.Is(err, driver.ErrBadConn), "ctx_ended", ctx.Err() != nil)
	out := h.convertErrorContextOriginal(ctx, err)
	r5s("convert_ctx_out", "err", out, "changed", out != err)
	return out
}
'''
open(d + 'db_handle.go', 'w').write(s)
open(d + 'r5s_hook.go', 'w').write(hook)

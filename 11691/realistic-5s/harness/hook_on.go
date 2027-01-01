//go:build r5shook

package r5s

import "go.temporal.io/server/common/persistence/sql/sqlplugin"

func InstallHook(r *Rec) bool { f := r.Hook; sqlplugin.R5SHook.Store(&f); return true }

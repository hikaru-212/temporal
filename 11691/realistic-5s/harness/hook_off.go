//go:build !r5shook

package r5s

func InstallHook(*Rec) bool { return false }

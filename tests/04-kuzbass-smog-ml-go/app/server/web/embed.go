package web

import "embed"

// Files — весь фронтенд дашборда, встроенный в бинарник.
//
//go:embed index.html css js
var Files embed.FS
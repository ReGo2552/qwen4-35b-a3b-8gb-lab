// kuzbass-smog — Go-сервер инференса и раздача дашборда «Чёрное небо Кузбасса».
package main

import (
	"context"
	"flag"
	"io/fs"
	"log"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"kuzbass-smog/internal/api"
	"kuzbass-smog/web"
)

func resolveArtifacts(dir string) string {
	if _, err := os.Stat(filepath.Join(dir, "model_bundle.json")); err == nil {
		return dir
	}
	// Запуск из корня репозитория: артефакты лежат в ./artifacts.
	if _, err := os.Stat(filepath.Join("artifacts", "model_bundle.json")); err == nil {
		return "artifacts"
	}
	return dir
}

func main() {
	addr := flag.String("addr", "127.0.0.1:8090", "адрес HTTP-сервера")
	artifacts := flag.String("artifacts", "../artifacts", "каталог JSON-артефактов")
	flag.Parse()

	server, err := api.New(resolveArtifacts(*artifacts))
	if err != nil {
		log.Fatalf("загрузка артефактов: %v", err)
	}
	staticFS, err := fs.Sub(web.Files, ".")
	if err != nil {
		log.Fatal(err)
	}
	// API-маршруты имеют приоритет над раздачей статики.
	apiMux := server.Handler()
	root := http.NewServeMux()
	root.Handle("/api/", apiMux)
	root.Handle("/", http.FileServer(http.FS(staticFS)))

	srv := &http.Server{
		Addr:              *addr,
		Handler:           root,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(),
		syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	go func() {
		log.Printf("kuzbass-smog слушает на http://%s", *addr)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("сервер: %v", err)
		}
	}()

	<-ctx.Done()
	log.Print("получен сигнал остановки, завершаюсь...")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		log.Printf("graceful shutdown: %v", err)
	}
	log.Print("остановлен")
}
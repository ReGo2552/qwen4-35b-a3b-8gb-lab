// Command benchdesk is the BenchDesk API server.
package main

import (
	"context"
	"errors"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"benchdesk/internal/api"
	"benchdesk/internal/runner"
	"benchdesk/internal/store"
)

func main() {
	addr := flag.String("addr", "127.0.0.1:8095", "TCP listen address")
	dataDir := flag.String("data-dir", "./data", "directory for persistent JSON storage")
	staticDir := flag.String("static", "", "directory to serve static files from (optional)")
	flag.Parse()

	st, err := store.New(*dataDir)
	if err != nil {
		log.Fatalf("store init: %v", err)
	}
	eng := runner.New(st)
	srv := api.New(st, eng, *staticDir)

	httpSrv := &http.Server{Addr: *addr, Handler: srv.Handler()}

	errCh := make(chan error, 1)
	go func() {
		log.Printf("benchdesk listening on %s (data-dir=%s)", *addr, *dataDir)
		if err := httpSrv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			errCh <- err
		}
		close(errCh)
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)

	select {
	case err := <-errCh:
		if err != nil {
			log.Fatalf("server error: %v", err)
		}
	case sig := <-stop:
		log.Printf("received %v, shutting down...", sig)
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := httpSrv.Shutdown(ctx); err != nil {
			log.Fatalf("shutdown: %v", err)
		}
	}
	log.Println("bye")
}

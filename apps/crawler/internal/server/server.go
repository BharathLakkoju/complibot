package server

import (
	"encoding/json"
	"net/http"

	"github.com/complibot/crawler/internal/crawl"
)

func New() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", handleHealth)
	mux.HandleFunc("POST /v1/crawl", handleCrawl)
	return mux
}

func handleHealth(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	_, _ = w.Write([]byte(`{"ok":true}`))
}

func handleCrawl(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	var req crawl.Request
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20))
	if err := dec.Decode(&req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid json")
		return
	}
	res, err := crawl.Run(r.Context(), req)
	if err != nil {
		status := http.StatusBadGateway
		if crawl.IsClientError(err) {
			status = http.StatusBadRequest
		}
		writeError(w, status, err.Error())
		return
	}
	if res.Pages == nil {
		res.Pages = []crawl.Page{}
	}
	if res.MissingKinds == nil {
		res.MissingKinds = []string{}
	}
	enc := json.NewEncoder(w)
	_ = enc.Encode(res)
}

func writeError(w http.ResponseWriter, status int, msg string) {
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]string{"error": msg})
}

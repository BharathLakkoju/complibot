package server

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestHealth(t *testing.T) {
	ts := httptest.NewServer(New())
	t.Cleanup(ts.Close)

	resp, err := http.Get(ts.URL + "/health")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("status %d body %s", resp.StatusCode, body)
	}
	var got map[string]bool
	if err := json.Unmarshal(body, &got); err != nil {
		t.Fatal(err)
	}
	if !got["ok"] {
		t.Fatalf("body %s", body)
	}
}

func TestCrawlRejectsLoopbackSeed(t *testing.T) {
	ts := httptest.NewServer(New())
	t.Cleanup(ts.Close)

	resp, err := http.Post(ts.URL+"/v1/crawl", "application/json", strings.NewReader(`{
		"seedUrl": "http://127.0.0.1/",
		"kinds": ["privacy"],
		"limits": {"maxPages": 1, "maxBytesPerPage": 1000, "timeoutSec": 2}
	}`))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusBadRequest {
		body, _ := io.ReadAll(resp.Body)
		t.Fatalf("status %d body %s", resp.StatusCode, body)
	}
}

package crawl

import (
	"context"
	"net"
	"net/http"
	"path/filepath"
	"runtime"
	"testing"
)

func TestNormalizePrefersHTTPSExceptLocalhost(t *testing.T) {
	t.Parallel()

	u, err := normalizeURL("http://example.com/privacy")
	if err != nil {
		t.Fatal(err)
	}
	if u.Scheme != "https" || u.Host != "example.com" || u.Path != "/privacy" {
		t.Fatalf("got %s", u)
	}

	u, err = normalizeURL("example.com/terms")
	if err != nil {
		t.Fatal(err)
	}
	if u.Scheme != "https" || u.Path != "/terms" {
		t.Fatalf("got %s", u)
	}

	u, err = normalizeURL("http://localhost:8081/index.html")
	if err != nil {
		t.Fatal(err)
	}
	if u.Scheme != "http" || u.Host != "localhost:8081" {
		t.Fatalf("localhost url rewritten: %s", u)
	}
}

func TestCrawlFixtureSite(t *testing.T) {
	seed := serveFixtures(t)
	res, err := Run(context.Background(), Request{
		SeedURL: seed,
		Kinds:   []string{"privacy", "terms", "cookie"},
		Limits:  Limits{MaxPages: 20, MaxBytesPerPage: 1_500_000, TimeoutSec: 15},
	})
	if err != nil {
		t.Fatal(err)
	}
	found := map[string]Page{}
	for _, page := range res.Pages {
		found[page.Kind] = page
		if page.StatusCode != http.StatusOK {
			t.Fatalf("%s status %d", page.Kind, page.StatusCode)
		}
		if page.Title == "" || page.Text == "" || page.URL == "" {
			t.Fatalf("incomplete page: %+v", page)
		}
	}
	for _, kind := range []string{"privacy", "terms", "cookie"} {
		page, ok := found[kind]
		if !ok {
			t.Fatalf("missing page for %s, pages=%v missing=%v", kind, res.Pages, res.MissingKinds)
		}
		if containsToken(page.Text, "DO_NOT_EXTRACT") {
			t.Fatalf("%s text kept script contents", kind)
		}
	}
	if len(res.MissingKinds) != 0 {
		t.Fatalf("missing kinds: %v", res.MissingKinds)
	}
	if !containsToken(found["privacy"].Text, "personal data") {
		t.Fatalf("privacy text = %q", found["privacy"].Text)
	}
}

func TestCrawlSoftMiss(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/", "/index.html":
			w.Header().Set("Content-Type", "text/html")
			_, _ = w.Write([]byte(`<!doctype html><html><head><title>Home</title></head><body>
				<a href="/privacy">Privacy Policy</a>
				<a href="/terms">Terms of Service</a>
				<script>var DO_NOT_EXTRACT = "secret";</script>
			</body></html>`))
		case "/privacy":
			w.Header().Set("Content-Type", "text/html")
			_, _ = w.Write([]byte(`<!doctype html><html><head><title>Privacy</title></head><body>
				<p>This privacy notice describes personal data processing.</p>
				<script>DO_NOT_EXTRACT</script>
			</body></html>`))
		case "/terms":
			w.Header().Set("Content-Type", "text/html")
			_, _ = w.Write([]byte(`<!doctype html><html><head><title>Terms</title></head><body>
				<p>These terms of service govern use of the synthetic demo.</p>
			</body></html>`))
		case "/robots.txt":
			_, _ = w.Write([]byte("User-agent: *\nDisallow: /terms\n"))
		default:
			http.NotFound(w, r)
		}
	})
	seed := serve(t, mux)

	res, err := Run(context.Background(), Request{
		SeedURL: seed,
		Kinds:   []string{"privacy", "terms", "cookie"},
		Limits:  Limits{MaxPages: 20, MaxBytesPerPage: 200000, TimeoutSec: 15},
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, page := range res.Pages {
		if page.Kind == "terms" || page.Kind == "cookie" {
			t.Fatalf("unexpected page %+v", page)
		}
		if page.Kind == "privacy" && containsToken(page.Text, "DO_NOT_EXTRACT") {
			t.Fatal("script text leaked")
		}
	}
	if len(res.MissingKinds) != 2 || res.MissingKinds[0] != "terms" || res.MissingKinds[1] != "cookie" {
		t.Fatalf("missingKinds = %#v", res.MissingKinds)
	}
}

func serveFixtures(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	dir := filepath.Join(filepath.Dir(file), "..", "..", "..", "..", "data", "fixtures", "sample", "site-scan")
	return serve(t, http.FileServer(http.Dir(dir)))
}

func serve(t *testing.T, handler http.Handler) string {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	srv := &http.Server{Handler: handler}
	go func() { _ = srv.Serve(ln) }()
	t.Cleanup(func() { _ = srv.Close() })
	port := ln.Addr().(*net.TCPAddr).Port
	return "http://localhost:" + itoa(port) + "/"
}

func containsToken(text, token string) bool {
	return len(text) >= len(token) && (text == token || len(token) == 0 || (len(text) > 0 && stringIndex(text, token)))
}

func stringIndex(text, token string) bool {
	for i := 0; i+len(token) <= len(text); i++ {
		if text[i:i+len(token)] == token {
			return true
		}
	}
	return false
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	var b [16]byte
	i := len(b)
	for n > 0 {
		i--
		b[i] = byte('0' + n%10)
		n /= 10
	}
	return string(b[i:])
}

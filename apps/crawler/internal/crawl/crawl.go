package crawl

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

const userAgent = "CompliBotCrawler/1.0"

var commonPaths = []string{
	"/privacy",
	"/privacy-policy",
	"/privacy-notice",
	"/privacy-statement",
	"/legal/privacy",
	"/terms",
	"/terms-of-service",
	"/terms-of-use",
	"/legal/terms",
	"/tos",
	"/cookie",
	"/cookie-policy",
	"/cookie-notice",
	"/cookies",
	"/legal/cookies",
}

type ClientError struct {
	Msg string
}

func (e *ClientError) Error() string { return e.Msg }

func IsClientError(err error) bool {
	var clientErr *ClientError
	return errors.As(err, &clientErr)
}

type Limits struct {
	MaxPages        int `json:"maxPages"`
	MaxBytesPerPage int `json:"maxBytesPerPage"`
	TimeoutSec      int `json:"timeoutSec"`
}

type Request struct {
	SeedURL string   `json:"seedUrl"`
	Kinds   []string `json:"kinds"`
	Limits  Limits   `json:"limits"`
}

type Page struct {
	URL        string `json:"url"`
	Kind       string `json:"kind"`
	Title      string `json:"title"`
	Text       string `json:"text"`
	StatusCode int    `json:"statusCode"`
}

type Result struct {
	Pages        []Page   `json:"pages"`
	MissingKinds []string `json:"missingKinds"`
}

func (l Limits) normalized() (Limits, error) {
	if l.MaxPages == 0 {
		l.MaxPages = 30
	}
	if l.MaxBytesPerPage == 0 {
		l.MaxBytesPerPage = 1_500_000
	}
	if l.TimeoutSec == 0 {
		l.TimeoutSec = 45
	}
	if l.MaxPages < 0 || l.MaxBytesPerPage < 0 || l.TimeoutSec < 0 {
		return Limits{}, &ClientError{Msg: "limits must be positive"}
	}
	if l.MaxPages > 100 {
		l.MaxPages = 100
	}
	if l.MaxBytesPerPage > 8_000_000 {
		l.MaxBytesPerPage = 8_000_000
	}
	if l.TimeoutSec > 120 {
		l.TimeoutSec = 120
	}
	return l, nil
}

func normalizeKinds(kinds []string) ([]string, error) {
	if len(kinds) == 0 {
		return []string{"privacy", "terms", "cookie"}, nil
	}
	seen := map[string]bool{}
	out := make([]string, 0, len(kinds))
	for _, kind := range kinds {
		kind = strings.ToLower(strings.TrimSpace(kind))
		if kind == "" {
			continue
		}
		switch kind {
		case "privacy", "terms", "cookie":
		default:
			return nil, &ClientError{Msg: "unknown kind " + kind}
		}
		if seen[kind] {
			continue
		}
		seen[kind] = true
		out = append(out, kind)
	}
	if len(out) == 0 {
		return nil, &ClientError{Msg: "kinds must include privacy, terms, or cookie"}
	}
	return out, nil
}

type candidate struct {
	u    *url.URL
	kind string
}

// Run fetches policy pages for the seed URL.
func Run(ctx context.Context, req Request) (Result, error) {
	limits, err := req.Limits.normalized()
	if err != nil {
		return Result{}, err
	}
	kinds, err := normalizeKinds(req.Kinds)
	if err != nil {
		return Result{}, err
	}
	wanted := map[string]bool{}
	for _, kind := range kinds {
		wanted[kind] = true
	}

	seed, err := normalizeURL(req.SeedURL)
	if err != nil {
		return Result{}, &ClientError{Msg: err.Error()}
	}
	allowLocal := localhostMode(seed.Hostname())

	ctx, cancel := context.WithTimeout(ctx, time.Duration(limits.TimeoutSec)*time.Second)
	defer cancel()

	if err := checkHost(ctx, seed.Hostname(), allowLocal, nil); err != nil {
		return Result{}, err
	}

	client := newClient(seed.Hostname(), allowLocal, time.Duration(limits.TimeoutSec)*time.Second)
	c := &crawler{
		client:     client,
		maxBytes:   int64(limits.MaxBytesPerPage),
		allowLocal: allowLocal,
		seedHost:   seed.Hostname(),
	}

	robots := c.loadRobots(ctx, seed)
	pages := make([]Page, 0)
	found := map[string]bool{}
	seen := map[string]bool{}
	fetched := 0

	var links []link
	if robots.allowed(seed.Path) {
		fetched++
		page, pageLinks, err := c.fetchPage(ctx, seed, "")
		if err != nil {
			return Result{}, err
		}
		links = pageLinks
		if page != nil && wanted[page.Kind] {
			pages = append(pages, *page)
			found[page.Kind] = true
			seen[dedupeKey(seed)] = true
		}
	}
	seen[dedupeKey(seed)] = true

	cands := collectCandidates(seed, links, wanted, seen)
	for _, cand := range cands {
		if fetched >= limits.MaxPages {
			break
		}
		if !SameHost(cand.u.Hostname(), seed.Hostname()) {
			continue
		}
		if !robots.allowed(cand.u.Path) {
			continue
		}
		key := dedupeKey(cand.u)
		if seen[key] {
			continue
		}
		seen[key] = true
		fetched++
		page, _, err := c.fetchPage(ctx, cand.u, cand.kind)
		if err != nil {
			continue
		}
		if page == nil || !wanted[page.Kind] {
			continue
		}
		pages = append(pages, *page)
		found[page.Kind] = true
	}

	missing := make([]string, 0)
	for _, kind := range kinds {
		if !found[kind] {
			missing = append(missing, kind)
		}
	}
	return Result{Pages: pages, MissingKinds: missing}, nil
}

func collectCandidates(seed *url.URL, links []link, wanted map[string]bool, seen map[string]bool) []candidate {
	var out []candidate
	add := func(u *url.URL, kind string) {
		if u == nil || kind == "" || !wanted[kind] {
			return
		}
		if !SameHost(u.Hostname(), seed.Hostname()) {
			return
		}
		key := dedupeKey(u)
		if seen[key] {
			return
		}
		for _, existing := range out {
			if dedupeKey(existing.u) == key {
				return
			}
		}
		out = append(out, candidate{u: u, kind: kind})
	}

	for _, ln := range links {
		u, err := resolveLink(seed, ln.href)
		if err != nil {
			continue
		}
		add(u, Classify(u.String(), ln.text))
	}
	for _, path := range commonPaths {
		u := &url.URL{Scheme: seed.Scheme, Host: seed.Host, Path: path}
		add(u, Classify(u.String(), ""))
	}
	return out
}

func resolveLink(base *url.URL, href string) (*url.URL, error) {
	href = strings.TrimSpace(href)
	if href == "" || strings.HasPrefix(strings.ToLower(href), "javascript:") || strings.HasPrefix(strings.ToLower(href), "mailto:") {
		return nil, fmt.Errorf("skip link")
	}
	ref, err := url.Parse(href)
	if err != nil {
		return nil, err
	}
	u := base.ResolveReference(ref)
	u.Fragment = ""
	if u.User != nil {
		return nil, fmt.Errorf("skip link")
	}
	host := strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
	if host == "" {
		return nil, fmt.Errorf("skip link")
	}
	if u.Scheme == "http" && !localhostMode(host) {
		u.Scheme = "https"
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return nil, fmt.Errorf("skip link")
	}
	if port := u.Port(); port != "" {
		u.Host = host + ":" + port
	} else {
		u.Host = host
	}
	if u.Path == "" {
		u.Path = "/"
	}
	return u, nil
}

func dedupeKey(u *url.URL) string {
	path := u.Path
	if len(path) > 1 {
		path = strings.TrimSuffix(path, "/")
	}
	return strings.ToLower(u.Scheme) + "://" + strings.ToLower(u.Host) + path
}

type crawler struct {
	client     *http.Client
	maxBytes   int64
	allowLocal bool
	seedHost   string
}

func (c *crawler) loadRobots(ctx context.Context, seed *url.URL) robotRules {
	robotsURL := &url.URL{Scheme: seed.Scheme, Host: seed.Host, Path: "/robots.txt"}
	status, body, err := c.get(ctx, robotsURL)
	if err != nil || status < 200 || status >= 300 {
		return robotRules{}
	}
	return parseRobots(string(body), userAgent)
}

func (c *crawler) fetchPage(ctx context.Context, u *url.URL, hinted string) (*Page, []link, error) {
	status, body, final, err := c.getFollow(ctx, u)
	if err != nil {
		return nil, nil, err
	}
	if status < 200 || status >= 300 {
		return nil, nil, nil
	}
	title, text, links, err := extractHTML(strings.NewReader(string(body)))
	if err != nil {
		return nil, nil, err
	}
	kind := Classify(final.String(), "")
	if kind == "" {
		kind = hinted
	}
	if kind == "" || text == "" {
		return nil, links, nil
	}
	return &Page{
		URL:        final.String(),
		Kind:       kind,
		Title:      title,
		Text:       text,
		StatusCode: status,
	}, links, nil
}

func (c *crawler) get(ctx context.Context, u *url.URL) (int, []byte, error) {
	status, body, _, err := c.getFollow(ctx, u)
	return status, body, err
}

func (c *crawler) getFollow(ctx context.Context, u *url.URL) (int, []byte, *url.URL, error) {
	if !SameHost(u.Hostname(), c.seedHost) {
		return 0, nil, nil, &ClientError{Msg: "url leaves seed host"}
	}
	if err := checkHost(ctx, u.Hostname(), c.allowLocal, nil); err != nil {
		return 0, nil, nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
	if err != nil {
		return 0, nil, nil, err
	}
	req.Header.Set("User-Agent", userAgent)
	req.Header.Set("Accept", "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1")
	resp, err := c.client.Do(req)
	if err != nil {
		return 0, nil, nil, err
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, c.maxBytes))
	if err != nil {
		return 0, nil, nil, err
	}
	final := resp.Request.URL
	if final == nil {
		final = u
	}
	return resp.StatusCode, body, final, nil
}

func newClient(seedHost string, allowLocal bool, timeout time.Duration) *http.Client {
	dialer := &net.Dialer{Timeout: 10 * time.Second, KeepAlive: 30 * time.Second}
	transport := &http.Transport{
		Proxy: nil,
		DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
			host, port, err := net.SplitHostPort(addr)
			if err != nil {
				return nil, err
			}
			ips, err := lookupIPs(ctx, host)
			if err != nil {
				return nil, err
			}
			for _, ip := range ips {
				if BlockedIP(ip, allowLocal) {
					return nil, &ClientError{Msg: fmt.Sprintf("ssrf: blocked address %s", normalizeIP(ip))}
				}
			}
			var last error
			ordered := preferIPv4(ips)
			for _, ip := range ordered {
				conn, err := dialer.DialContext(ctx, network, net.JoinHostPort(normalizeIP(ip).String(), port))
				if err == nil {
					return conn, nil
				}
				last = err
			}
			if last == nil {
				last = fmt.Errorf("ssrf: no addresses for %s", host)
			}
			return nil, last
		},
		TLSHandshakeTimeout:   10 * time.Second,
		ResponseHeaderTimeout: 15 * time.Second,
		MaxIdleConns:          10,
		DisableCompression:    false,
	}
	return &http.Client{
		Timeout:   timeout,
		Transport: transport,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) >= 5 {
				return errors.New("too many redirects")
			}
			if !SameHost(req.URL.Hostname(), seedHost) {
				return errors.New("redirect leaves seed host")
			}
			return nil
		},
	}
}

func preferIPv4(ips []net.IP) []net.IP {
	out := make([]net.IP, 0, len(ips))
	for _, ip := range ips {
		if ip.To4() != nil {
			out = append(out, ip)
		}
	}
	for _, ip := range ips {
		if ip.To4() == nil {
			out = append(out, ip)
		}
	}
	return out
}

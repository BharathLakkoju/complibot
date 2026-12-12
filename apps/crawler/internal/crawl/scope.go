package crawl

import (
	"net"
	"strings"
)

// SameHost reports whether a and b are the same site for the MVP scope rule:
// equal hosts, or the www and apex variants of each other.
func SameHost(a, b string) bool {
	left := siteKey(a)
	right := siteKey(b)
	return left != "" && left == right
}

func siteKey(host string) string {
	host = strings.TrimSpace(strings.ToLower(host))
	if host == "" {
		return ""
	}
	if strings.HasPrefix(host, "[") {
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
		host = strings.Trim(host, "[]")
	} else if strings.Count(host, ":") == 1 {
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
	}
	host = strings.TrimSuffix(host, ".")
	if rest, ok := strings.CutPrefix(host, "www."); ok && strings.Contains(rest, ".") {
		host = rest
	}
	return host
}

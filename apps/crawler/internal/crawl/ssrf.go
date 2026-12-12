package crawl

import (
	"context"
	"fmt"
	"net"
	"strings"
)

// BlockedIP reports whether ip is unsafe to fetch.
// Loopback is allowed only when allowLocalhost is set, which the crawler
// enables solely when the seed hostname is "localhost".
func BlockedIP(ip net.IP, allowLocalhost bool) bool {
	if ip == nil {
		return true
	}
	ip = normalizeIP(ip)
	if ip == nil {
		return true
	}
	if allowLocalhost && ip.IsLoopback() {
		return false
	}
	if ip.IsLoopback() || ip.IsPrivate() || ip.IsLinkLocalUnicast() || ip.IsLinkLocalMulticast() || ip.IsUnspecified() || ip.IsMulticast() || ip.IsInterfaceLocalMulticast() {
		return true
	}
	if v4 := ip.To4(); v4 != nil {
		// Carrier-grade NAT 100.64.0.0/10 is not covered by older IsPrivate.
		if v4[0] == 100 && v4[1]&0xc0 == 64 {
			return true
		}
	}
	return false
}

func normalizeIP(ip net.IP) net.IP {
	if ip == nil {
		return nil
	}
	if v4 := ip.To4(); v4 != nil {
		return v4
	}
	return ip
}

func localhostMode(host string) bool {
	return strings.EqualFold(strings.TrimSuffix(host, "."), "localhost")
}

type ipLookup func(ctx context.Context, host string) ([]net.IP, error)

func lookupIPs(ctx context.Context, host string) ([]net.IP, error) {
	if ip := net.ParseIP(host); ip != nil {
		return []net.IP{ip}, nil
	}
	addrs, err := net.DefaultResolver.LookupIPAddr(ctx, host)
	if err != nil {
		return nil, err
	}
	ips := make([]net.IP, 0, len(addrs))
	for _, addr := range addrs {
		ips = append(ips, addr.IP)
	}
	return ips, nil
}

func checkHost(ctx context.Context, host string, allowLocalhost bool, lookup ipLookup) error {
	host = strings.TrimSuffix(host, ".")
	if host == "" {
		return &ClientError{Msg: "ssrf: empty host"}
	}
	if lookup == nil {
		lookup = lookupIPs
	}
	ips, err := lookup(ctx, host)
	if err != nil {
		return fmt.Errorf("dns lookup %s: %w", host, err)
	}
	if len(ips) == 0 {
		return fmt.Errorf("dns lookup %s: no addresses", host)
	}
	for _, ip := range ips {
		if BlockedIP(ip, allowLocalhost) {
			return &ClientError{Msg: fmt.Sprintf("ssrf: blocked address %s", normalizeIP(ip))}
		}
	}
	return nil
}

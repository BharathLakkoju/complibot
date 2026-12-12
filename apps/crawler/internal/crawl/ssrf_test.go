package crawl

import (
	"context"
	"errors"
	"net"
	"testing"
)

func TestSSRFBlocksLoopbackWhenNotLocalhostMode(t *testing.T) {
	t.Parallel()

	loopback := net.ParseIP("127.0.0.1")
	if !BlockedIP(loopback, false) {
		t.Fatal("127.0.0.1 must be blocked when localhost mode is off")
	}
	if BlockedIP(loopback, true) {
		t.Fatal("127.0.0.1 must be allowed when localhost mode is on")
	}

	mapped := net.ParseIP("::ffff:127.0.0.1")
	if !BlockedIP(mapped, false) {
		t.Fatal("ipv4-mapped loopback must be blocked when localhost mode is off")
	}

	if !BlockedIP(net.ParseIP("::1"), false) {
		t.Fatal("::1 must be blocked when localhost mode is off")
	}
	if BlockedIP(net.ParseIP("::1"), true) {
		t.Fatal("::1 must be allowed when localhost mode is on")
	}

	for _, raw := range []string{"10.1.2.3", "192.168.0.8", "172.16.5.4", "169.254.169.254", "100.64.0.1", "0.0.0.0"} {
		ip := net.ParseIP(raw)
		if !BlockedIP(ip, false) {
			t.Fatalf("%s must be blocked", raw)
		}
		if !BlockedIP(ip, true) {
			t.Fatalf("%s must stay blocked in localhost mode", raw)
		}
	}

	if BlockedIP(net.ParseIP("8.8.8.8"), false) {
		t.Fatal("public address must be allowed")
	}
}

func TestSSRFCheckBlocksResolvedLoopbackOutsideLocalhostMode(t *testing.T) {
	t.Parallel()

	lookup := func(context.Context, string) ([]net.IP, error) {
		return []net.IP{net.ParseIP("127.0.0.1")}, nil
	}
	err := checkHost(context.Background(), "example.com", false, lookup)
	var clientErr *ClientError
	if !errors.As(err, &clientErr) {
		t.Fatalf("expected client ssrf error, got %v", err)
	}

	if err := checkHost(context.Background(), "localhost", true, lookup); err != nil {
		t.Fatalf("localhost mode should allow resolved loopback, got %v", err)
	}
}

func TestCrawlRejectsLoopbackSeed(t *testing.T) {
	t.Parallel()

	_, err := Run(context.Background(), Request{
		SeedURL: "http://127.0.0.1/",
		Kinds:   []string{"privacy"},
		Limits:  Limits{MaxPages: 1, MaxBytesPerPage: 1000, TimeoutSec: 2},
	})
	var clientErr *ClientError
	if !errors.As(err, &clientErr) {
		t.Fatalf("expected ssrf client error, got %v", err)
	}
}

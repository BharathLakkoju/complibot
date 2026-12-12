package crawl

import (
	"context"
	"testing"
	"time"
)

func TestLiveAnthemFindsPrivacyAndTerms(t *testing.T) {
	if testing.Short() {
		t.Skip("live network")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	res, err := Run(ctx, Request{
		SeedURL: "https://anthem.com",
		Kinds:   []string{"privacy", "terms", "cookie"},
		Limits:  Limits{MaxPages: 30, MaxBytesPerPage: 2_000_000, TimeoutSec: 90},
	})
	if err != nil {
		t.Fatal(err)
	}
	found := map[string]bool{}
	for _, p := range res.Pages {
		found[p.Kind] = true
		t.Logf("found %s %s textLen=%d", p.Kind, p.URL, len(p.Text))
	}
	if !found["privacy"] {
		t.Fatalf("missing privacy; missingKinds=%v", res.MissingKinds)
	}
	if !found["terms"] {
		t.Fatalf("missing terms; missingKinds=%v", res.MissingKinds)
	}
}

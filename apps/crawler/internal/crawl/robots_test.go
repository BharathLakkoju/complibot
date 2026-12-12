package crawl

import "testing"

func TestRobotPathSkipsSiteWideWildcardCollapse(t *testing.T) {
	if got := robotPath("/*.pdf$"); got != "" {
		t.Fatalf("/*.pdf$ => %q, want empty (must not become /)", got)
	}
	if got := robotPath("/wps/"); got != "/wps/" {
		t.Fatalf("got %q", got)
	}
	if got := robotPath("/health-insurance/provider-directory/*?qs"); got != "/health-insurance/provider-directory/" {
		t.Fatalf("got %q", got)
	}
}

func TestAnthemRobotsAllowsPrivacy(t *testing.T) {
	body := `User-agent: *
Disallow: /wps/
Disallow: /*.pdf$
Disallow: /member/
Disallow: /search
`
	r := parseRobots(body, userAgent)
	for _, path := range []string{"/", "/privacy", "/terms-of-use", "/cookie-policy"} {
		if !r.allowed(path) {
			t.Fatalf("path %s incorrectly disallowed", path)
		}
	}
	if r.allowed("/wps/foo") {
		t.Fatal("/wps/foo should be disallowed")
	}
	if r.allowed("/member/x") {
		t.Fatal("/member/x should be disallowed")
	}
}

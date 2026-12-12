package crawl

import "testing"

func TestClassifyFromURLPathAndLinkText(t *testing.T) {
	t.Parallel()

	cases := []struct {
		name string
		url  string
		text string
		want string
	}{
		{name: "privacy path", url: "/privacy", want: "privacy"},
		{name: "privacy-policy path", url: "/privacy-policy", want: "privacy"},
		{name: "privacy absolute", url: "https://example.com/legal/privacy-policy", want: "privacy"},
		{name: "privacy html", url: "https://example.com/privacy.html", want: "privacy"},
		{name: "terms path", url: "/terms", want: "terms"},
		{name: "terms-of-service path", url: "/terms-of-service", want: "terms"},
		{name: "tos path", url: "/tos", want: "terms"},
		{name: "terms html", url: "https://example.com/terms.html", want: "terms"},
		{name: "cookie path", url: "/cookie", want: "cookie"},
		{name: "cookie-policy path", url: "/cookie-policy", want: "cookie"},
		{name: "cookies path", url: "/cookies", want: "cookie"},
		{name: "cookies html", url: "https://example.com/cookies.html", want: "cookie"},
		{name: "privacy link text", url: "/legal", text: "Privacy Policy", want: "privacy"},
		{name: "terms link text", url: "/legal", text: "Terms of Service", want: "terms"},
		{name: "cookie link text", url: "/legal", text: "Cookie Policy", want: "cookie"},
		{name: "tos link text", url: "/legal", text: "Read the TOS", want: "terms"},
		{name: "path wins over conflicting text", url: "/privacy", text: "Cookie Policy", want: "privacy"},
		{name: "unrelated", url: "/about", text: "About us", want: ""},
		{name: "empty", url: "", text: "", want: ""},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			got := Classify(tc.url, tc.text)
			if got != tc.want {
				t.Fatalf("Classify(%q, %q) = %q, want %q", tc.url, tc.text, got, tc.want)
			}
		})
	}
}

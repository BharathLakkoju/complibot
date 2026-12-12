package crawl

import "testing"

func TestSameHost(t *testing.T) {
	t.Parallel()

	cases := []struct {
		a, b string
		want bool
	}{
		{a: "example.com", b: "example.com", want: true},
		{a: "Example.COM", b: "example.com", want: true},
		{a: "www.example.com", b: "example.com", want: true},
		{a: "example.com", b: "www.example.com", want: true},
		{a: "www.example.com", b: "www.example.com", want: true},
		{a: "example.com:443", b: "www.example.com", want: true},
		{a: "example.com.", b: "example.com", want: true},
		{a: "example.com", b: "other.com", want: false},
		{a: "notexample.com", b: "example.com", want: false},
		{a: "www.example.com", b: "www.other.com", want: false},
		{a: "blog.example.com", b: "example.com", want: false},
		{a: "", b: "example.com", want: false},
	}

	for _, tc := range cases {
		got := SameHost(tc.a, tc.b)
		if got != tc.want {
			t.Errorf("SameHost(%q, %q) = %v, want %v", tc.a, tc.b, got, tc.want)
		}
	}
}

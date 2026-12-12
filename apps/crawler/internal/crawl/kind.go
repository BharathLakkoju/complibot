package crawl

import (
	"net/url"
	"strings"
)

// Classify returns privacy, terms, or cookie from a URL path, then from link text.
// An empty string means the target is not one of those kinds.
func Classify(pageURL, linkText string) string {
	if kind := kindFromPath(pathOf(pageURL)); kind != "" {
		return kind
	}
	return kindFromText(linkText)
}

func pathOf(raw string) string {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return ""
	}
	if u, err := url.Parse(raw); err == nil && u.Path != "" {
		return u.Path
	}
	return raw
}

func kindFromPath(path string) string {
	path = strings.ToLower(path)
	for _, seg := range strings.Split(strings.Trim(path, "/"), "/") {
		seg = strings.TrimSuffix(seg, ".html")
		seg = strings.TrimSuffix(seg, ".htm")
		switch seg {
		case "cookie", "cookies", "cookie-policy", "cookie-notice", "cookiepolicy":
			return "cookie"
		case "privacy", "privacy-policy", "privacy-notice", "privacypolicy":
			return "privacy"
		case "terms", "terms-of-service", "terms-of-use", "termsofservice", "tos":
			return "terms"
		}
		switch {
		case strings.Contains(seg, "cookie"):
			return "cookie"
		case strings.Contains(seg, "privacy"):
			return "privacy"
		case strings.Contains(seg, "terms"):
			return "terms"
		}
	}
	return ""
}

func kindFromText(text string) string {
	t := strings.ToLower(text)
	switch {
	case strings.Contains(t, "cookie"):
		return "cookie"
	case strings.Contains(t, "privacy"):
		return "privacy"
	case strings.Contains(t, "terms"):
		return "terms"
	case hasWord(t, "tos"):
		return "terms"
	default:
		return ""
	}
}

func hasWord(text, word string) bool {
	for _, field := range strings.Fields(text) {
		field = strings.Trim(field, ".,;:()[]{}\"'")
		if field == word {
			return true
		}
	}
	return false
}

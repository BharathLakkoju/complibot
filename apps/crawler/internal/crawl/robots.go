package crawl

import (
	"strings"
)

type robotRule struct {
	path  string
	allow bool
}

type robotRules struct {
	rules []robotRule
}

func parseRobots(body, userAgent string) robotRules {
	type group struct {
		agents   []string
		rules    []robotRule
		hasRules bool
	}
	var groups []*group
	var cur *group

	for _, line := range strings.Split(strings.ReplaceAll(body, "\r\n", "\n"), "\n") {
		line = stripRobotComment(line)
		if line == "" {
			// Blank lines separate groups only when the next record starts a
			// new User-agent. Keep cur so Disallows after comments still apply.
			continue
		}
		key, val, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		key = strings.ToLower(strings.TrimSpace(key))
		val = strings.TrimSpace(val)
		switch key {
		case "user-agent":
			if cur == nil || cur.hasRules {
				cur = &group{}
				groups = append(groups, cur)
			}
			cur.agents = append(cur.agents, strings.ToLower(val))
		case "allow", "disallow":
			if cur == nil {
				continue
			}
			cur.hasRules = true
			path := robotPath(val)
			if path == "" {
				continue
			}
			cur.rules = append(cur.rules, robotRule{path: path, allow: key == "allow"})
		}
	}

	ua := strings.ToLower(userAgent)
	var specific, wildcard []robotRule
	for _, g := range groups {
		matchedSpecific := false
		matchedWild := false
		for _, agent := range g.agents {
			if agent == "*" {
				matchedWild = true
				continue
			}
			if agent != "" && strings.Contains(ua, agent) {
				matchedSpecific = true
			}
		}
		if matchedSpecific {
			specific = append(specific, g.rules...)
		} else if matchedWild {
			wildcard = append(wildcard, g.rules...)
		}
	}
	if len(specific) > 0 {
		return robotRules{rules: specific}
	}
	return robotRules{rules: wildcard}
}

func stripRobotComment(line string) string {
	line = strings.TrimSpace(line)
	if i := strings.IndexByte(line, '#'); i >= 0 {
		line = strings.TrimSpace(line[:i])
	}
	return line
}

// robotPath turns a robots Allow/Disallow value into a prefix rule.
// Patterns whose only usable prefix would be "/" (e.g. "/*.pdf$") are skipped:
// collapsing them to "/" would incorrectly block the entire site.
func robotPath(val string) string {
	if val == "" {
		return ""
	}
	if i := strings.IndexByte(val, '*'); i >= 0 {
		prefix := val[:i]
		if prefix == "" || prefix == "/" {
			return ""
		}
		val = prefix
	}
	// End-anchor without wildcards: treat as exact path prefix (drop $).
	val = strings.TrimSuffix(val, "$")
	if val == "" {
		return ""
	}
	if !strings.HasPrefix(val, "/") {
		val = "/" + val
	}
	return val
}

func (r robotRules) allowed(path string) bool {
	if path == "" {
		path = "/"
	}
	if !strings.HasPrefix(path, "/") {
		path = "/" + path
	}
	best := -1
	decision := true
	for _, rule := range r.rules {
		if rule.path == "" || !strings.HasPrefix(path, rule.path) {
			continue
		}
		if len(rule.path) > best || (len(rule.path) == best && rule.allow) {
			best = len(rule.path)
			decision = rule.allow
		}
	}
	return decision
}

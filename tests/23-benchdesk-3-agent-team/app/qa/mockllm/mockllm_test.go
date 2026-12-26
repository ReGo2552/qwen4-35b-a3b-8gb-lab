package mockllm

import (
	"bufio"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"
)

func post(t *testing.T, url, prompt string) *http.Response {
	t.Helper()
	body, err := json.Marshal(map[string]any{
		"model": "test-model",
		"messages": []map[string]string{
			{"role": "user", "content": prompt},
		},
		"stream": true,
	})
	if err != nil {
		t.Fatalf("marshal: %v", err)
	}
	resp, err := http.Post(url+"/v1/chat/completions", "application/json", strings.NewReader(string(body)))
	if err != nil {
		t.Fatalf("post: %v", err)
	}
	return resp
}

func TestParseDirective(t *testing.T) {
	d := ParseDirective("hello {mock scenario=normal ttft=100 chunk=25 tokens=8 reasoning=2 usage=12} world")
	if d.Scenario != "normal" || d.TTFT != 100 || d.Chunk != 25 || d.Tokens != 8 || d.Reasoning != 2 || d.Usage != 12 {
		t.Fatalf("bad parse: %+v", d)
	}
	// Round-trip through String().
	d2 := ParseDirective(DefaultDirective().String())
	if d2 != DefaultDirective() {
		t.Fatalf("round-trip mismatch: %+v vs %+v", d2, DefaultDirective())
	}
	// No directive -> defaults.
	d3 := ParseDirective("plain prompt without markers")
	if d3.Scenario != "normal" || d3.Tokens != 4 {
		t.Fatalf("defaults wrong: %+v", d3)
	}
}

func TestNormalStream(t *testing.T) {
	s := New()
	defer s.Close()

	prompt := PromptFor(Directive{Scenario: "normal", TTFT: 60, Chunk: 10, Tokens: 5, Reasoning: 2, Usage: 9})
	resp := post(t, s.URL(), prompt)
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("status %d", resp.StatusCode)
	}
	if ct := resp.Header.Get("Content-Type"); !strings.HasPrefix(ct, "text/event-stream") {
		t.Fatalf("content-type %q", ct)
	}

	start := time.Now()
	events := readSSE(t, resp.Body)
	ttft := time.Since(start)
	if ttft < 50*time.Millisecond {
		t.Fatalf("ttft %v < ~60ms directive", ttft)
	}

	var contentChunks, reasoningChunks int
	var usageCompletion int
	var sawDone bool
	for _, ev := range events {
		if ev == "[DONE]" {
			sawDone = true
			continue
		}
		var frame struct {
			Choices []struct {
				Delta map[string]string `json:"delta"`
			} `json:"choices"`
			Usage *struct {
				CompletionTokens int `json:"completion_tokens"`
			} `json:"usage"`
		}
		if err := json.Unmarshal([]byte(ev), &frame); err != nil {
			t.Fatalf("bad frame %q: %v", ev, err)
		}
		if frame.Usage != nil {
			usageCompletion = frame.Usage.CompletionTokens
		}
		for _, ch := range frame.Choices {
			if ch.Delta["content"] != "" {
				contentChunks++
			}
			if ch.Delta["reasoning_content"] != "" {
				reasoningChunks++
			}
		}
	}
	if contentChunks != 5 || reasoningChunks != 2 {
		t.Fatalf("chunks: content=%d reasoning=%d, want 5/2", contentChunks, reasoningChunks)
	}
	if usageCompletion != 9 {
		t.Fatalf("usage.completion_tokens=%d, want 9", usageCompletion)
	}
	if !sawDone {
		t.Fatal("missing data: [DONE]")
	}
}

func TestNoUsageScenario(t *testing.T) {
	s := New()
	defer s.Close()
	resp := post(t, s.URL(), PromptFor(Directive{Scenario: "nousage", Tokens: 3}))
	defer resp.Body.Close()
	events := readSSE(t, resp.Body)
	for _, ev := range events {
		if strings.Contains(ev, "\"usage\"") {
			t.Fatalf("nousage stream leaked usage: %s", ev)
		}
	}
	if events[len(events)-1] != "[DONE]" {
		t.Fatalf("last event %q, want [DONE]", events[len(events)-1])
	}
}

func TestNonStreaming(t *testing.T) {
	s := New()
	defer s.Close()
	resp := post(t, s.URL(), PromptFor(Directive{Scenario: "nostream", Tokens: 4}))
	defer resp.Body.Close()
	if ct := resp.Header.Get("Content-Type"); !strings.HasPrefix(ct, "application/json") {
		t.Fatalf("content-type %q", ct)
	}
	var out struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
		Usage struct {
			CompletionTokens int `json:"completion_tokens"`
		} `json:"usage"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if out.Choices[0].Message.Content != "tok0 tok1 tok2 tok3 " {
		t.Fatalf("content %q", out.Choices[0].Message.Content)
	}
	if out.Usage.CompletionTokens != 4 {
		t.Fatalf("usage %d", out.Usage.CompletionTokens)
	}
}

func TestBrokenSSE(t *testing.T) {
	s := New()
	defer s.Close()
	resp := post(t, s.URL(), PromptFor(Directive{Scenario: "broken", Tokens: 5}))
	defer resp.Body.Close()
	events := readSSE(t, resp.Body)
	var sawBroken bool
	for _, ev := range events {
		if strings.Contains(ev, "not-valid-json") {
			sawBroken = true
		}
		if ev == "[DONE]" {
			t.Fatal("broken stream must not contain [DONE]")
		}
	}
	if !sawBroken {
		t.Fatal("missing corrupted frame")
	}
}

func TestErrorStatuses(t *testing.T) {
	s := New()
	defer s.Close()
	for _, tc := range []struct {
		scenario string
		want     int
	}{{"error500", 500}, {"error429", 429}} {
		resp := post(t, s.URL(), PromptFor(Directive{Scenario: tc.scenario}))
		resp.Body.Close()
		if resp.StatusCode != tc.want {
			t.Fatalf("%s: status %d, want %d", tc.scenario, resp.StatusCode, tc.want)
		}
	}
}

func TestHangingAndCancel(t *testing.T) {
	s := New()
	defer s.Close()

	body := `{"model":"m","messages":[{"role":"user","content":"` + PromptFor(Directive{Scenario: "hanging"}) + `"}],"stream":true}`
	ctx, cancel := context.WithTimeout(context.Background(), 150*time.Millisecond)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, s.URL()+"/chat/completions", strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	resp, err := http.DefaultClient.Do(req)
	if err == nil {
		resp.Body.Close()
		t.Fatal("hanging scenario should not complete before cancel")
	}
	if elapsed := time.Since(start); elapsed < 100*time.Millisecond {
		t.Fatalf("hanging request returned after %v, expected to wait for cancel", elapsed)
	}

	// The slow scenario must also unblock on context cancellation.
	ctx2, cancel2 := context.WithTimeout(context.Background(), 150*time.Millisecond)
	defer cancel2()
	body2 := `{"model":"m","messages":[{"role":"user","content":"` + PromptFor(Directive{Scenario: "slow"}) + `"}],"stream":true}`
	req2, _ := http.NewRequestWithContext(ctx2, http.MethodPost, s.URL()+"/v1/chat/completions", strings.NewReader(body2))
	if resp, err := http.DefaultClient.Do(req2); err == nil {
		resp.Body.Close()
		t.Fatal("slow scenario should not complete before cancel")
	}
}

func TestAuth(t *testing.T) {
	s := New()
	defer s.Close()
	s.SetAuth("secret-key")

	// Without auth -> 401.
	resp := post(t, s.URL(), "no auth prompt")
	resp.Body.Close()
	if resp.StatusCode != 401 {
		t.Fatalf("no-auth status %d, want 401", resp.StatusCode)
	}

	// With auth -> 200 and header recorded.
	body := `{"model":"m","messages":[{"role":"user","content":"` + PromptFor(DefaultDirective()) + `"}],"stream":true}`
	req, _ := http.NewRequest(http.MethodPost, s.URL()+"/v1/chat/completions", strings.NewReader(body))
	req.Header.Set("Authorization", "Bearer secret-key")
	req.Header.Set("Content-Type", "application/json")
	resp2, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp2.Body.Close()
	if resp2.StatusCode != 200 {
		t.Fatalf("authed status %d, want 200", resp2.StatusCode)
	}
	reqs := s.Requests()
	if len(reqs) != 2 {
		t.Fatalf("recorded %d requests, want 2", len(reqs))
	}
	if reqs[1].Auth != "Bearer secret-key" {
		t.Fatalf("auth header %q", reqs[1].Auth)
	}
	if reqs[1].Model != "m" {
		t.Fatalf("model %q", reqs[1].Model)
	}
}

func TestMaxInFlight(t *testing.T) {
	s := New()
	defer s.Close()

	prompt := PromptFor(Directive{Scenario: "normal", TTFT: 0, Chunk: 60, Tokens: 4})
	var wg sync.WaitGroup
	for i := 0; i < 6; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			resp := post(t, s.URL(), prompt)
			io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
		}()
	}
	wg.Wait()
	if peak := s.MaxInFlight(); peak < 2 {
		t.Fatalf("peak in-flight %d, expected >1 with 6 concurrent clients", peak)
	}
}

func TestBothPaths(t *testing.T) {
	s := New()
	defer s.Close()
	for _, path := range []string{"/v1/chat/completions", "/chat/completions"} {
		body := `{"model":"m","messages":[{"role":"user","content":"` + PromptFor(DefaultDirective()) + `"}],"stream":true}`
		resp, err := http.Post(s.URL()+path, "application/json", strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		if resp.StatusCode != 200 {
			t.Fatalf("%s: status %d", path, resp.StatusCode)
		}
	}
	// Unknown path -> 404.
	resp, err := http.Post(s.URL()+"/v1/embeddings", "application/json", strings.NewReader("{}"))
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("unknown path status %d, want 404", resp.StatusCode)
	}
}

// PromptFor renders text + directive (local copy to avoid import cycle in
// tests of this package).
func PromptFor(d Directive) string {
	return "benchmark prompt " + d.String()
}

func readSSE(t *testing.T, r io.Reader) []string {
	t.Helper()
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 0, 64*1024), 1024*1024)
	var events []string
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		events = append(events, strings.TrimSpace(strings.TrimPrefix(line, "data:")))
	}
	if err := sc.Err(); err != nil {
		t.Fatalf("scan: %v", err)
	}
	return events
}
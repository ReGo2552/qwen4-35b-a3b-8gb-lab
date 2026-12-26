package runner

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"strings"
	"time"
)

// streamOutcome holds the parsed result of an upstream chat completion.
type streamOutcome struct {
	text            string
	ttftMs          float64
	promptTokens    int
	usageCompletion int
	contentChunks   int
}

type sseUsage struct {
	PromptTokens     int `json:"prompt_tokens"`
	CompletionTokens int `json:"completion_tokens"`
}

type sseChunk struct {
	Choices []struct {
		Delta struct {
			Content          string `json:"content"`
			ReasoningContent string `json:"reasoning_content"`
		} `json:"delta"`
	} `json:"choices"`
	Usage *sseUsage `json:"usage"`
}

// parseSSE parses an OpenAI-style text/event-stream response.
// ttft is recorded on the first chunk with non-empty delta.content or
// delta.reasoning_content. t0 is the request start time.
func parseSSE(r io.Reader, t0 time.Time) (streamOutcome, error) {
	var out streamOutcome
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 0, 64*1024), 8*1024*1024)
	ttftSet := false
	for sc.Scan() {
		line := sc.Text()
		// Skip blank lines, SSE comments (":..."), and any non-data frames
		// (keepalives etc.).
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		payload := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
		if payload == "" {
			continue
		}
		if payload == "[DONE]" {
			break
		}
		var chunk sseChunk
		if err := json.Unmarshal([]byte(payload), &chunk); err != nil {
			return streamOutcome{}, fmt.Errorf("invalid SSE chunk JSON: %v", err)
		}
		if chunk.Usage != nil {
			out.promptTokens = chunk.Usage.PromptTokens
			if chunk.Usage.CompletionTokens > 0 {
				out.usageCompletion = chunk.Usage.CompletionTokens
			}
		}
		if len(chunk.Choices) == 0 {
			continue
		}
		delta := chunk.Choices[0].Delta
		if delta.Content != "" || delta.ReasoningContent != "" {
			out.contentChunks++
			out.text += delta.Content
			if !ttftSet {
				ttftSet = true
				out.ttftMs = float64(time.Since(t0).Nanoseconds()) / 1e6
			}
		}
	}
	if err := sc.Err(); err != nil {
		return streamOutcome{}, fmt.Errorf("stream read error: %v", err)
	}
	return out, nil
}

// parseNonStreaming parses a JSON (non-streaming) chat completion response.
// ttftMs is set to totalMs per the contract.
func parseNonStreaming(r io.Reader, totalMs float64) (streamOutcome, error) {
	var out streamOutcome
	body, err := io.ReadAll(r)
	if err != nil {
		return streamOutcome{}, fmt.Errorf("response read error: %v", err)
	}
	var resp struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
		Usage *sseUsage `json:"usage"`
	}
	if err := json.Unmarshal(body, &resp); err != nil {
		return streamOutcome{}, fmt.Errorf("invalid JSON response: %v", err)
	}
	if len(resp.Choices) > 0 {
		out.text = resp.Choices[0].Message.Content
	}
	if resp.Usage != nil {
		out.promptTokens = resp.Usage.PromptTokens
		out.usageCompletion = resp.Usage.CompletionTokens
	}
	out.ttftMs = totalMs
	return out, nil
}

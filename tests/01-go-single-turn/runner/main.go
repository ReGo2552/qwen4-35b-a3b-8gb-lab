package main

import (
	"bytes"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode"
)

type EvalCase struct {
	ID          string   `json:"id"`
	Title       string   `json:"title"`
	Category    string   `json:"category"`
	VerifyGo    bool     `json:"verify_go"`
	PackageName string   `json:"package_name"`
	Prompt      string   `json:"prompt"`
	Rubric      []string `json:"rubric,omitempty"`
}

type ChatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type ChatRequest struct {
	Model           string        `json:"model"`
	Messages        []ChatMessage `json:"messages"`
	MaxTokens       int           `json:"max_tokens,omitempty"`
	Temperature     *float64      `json:"temperature,omitempty"`
	TopP            *float64      `json:"top_p,omitempty"`
	MinP            *float64      `json:"min_p,omitempty"`
	PresencePenalty *float64      `json:"presence_penalty,omitempty"`
	Stream          bool          `json:"stream"`
}

type ChatResponse struct {
	Choices []struct {
		FinishReason string `json:"finish_reason"`
		Message      struct {
			Role             string `json:"role"`
			Content          string `json:"content"`
			ReasoningContent string `json:"reasoning_content"`
		} `json:"message"`
	} `json:"choices"`
	Usage struct {
		PromptTokens     int `json:"prompt_tokens"`
		CompletionTokens int `json:"completion_tokens"`
		TotalTokens      int `json:"total_tokens"`
	} `json:"usage"`
	Timings struct {
		PromptPerSecond    float64 `json:"prompt_per_second"`
		PredictedPerSecond float64 `json:"predicted_per_second"`
		PredictedN         int     `json:"predicted_n"`
	} `json:"timings"`
	Error *struct {
		Message string `json:"message"`
	} `json:"error,omitempty"`
}

type CaseResult struct {
	Case              EvalCase
	Duration          time.Duration
	PromptTokens      int
	CompletionTokens  int
	TokPerSec         float64
	FinishReason      string
	ReasoningChars    int
	ReasoningTrunc    bool
	ContentChars      int
	CJKCount          int
	BuildOK           string
	VetOK             string
	TestOK            string
	Err               error
}

var goBlockRe = regexp.MustCompile("(?s)```(?:go|golang)\\s*\\r?\\n(.*?)```")
var fileHeaderRe = regexp.MustCompile(`^\s*//\s*file:\s*([A-Za-z0-9_.\-]+\.go)\s*$`)

func main() {
	urlFlag := flag.String("url", "http://127.0.0.1:8080/v1/chat/completions", "OpenAI-compatible chat completions URL")
	modelFlag := flag.String("model", "qwen4-35b-a3b", "Model name/alias")
	casesDir := flag.String("cases", "cases_realistic", "Directory containing case JSON files")
	filterFlag := flag.String("filter", "", "Optional substring filter for case filenames")
	sysPromptPath := flag.String("sysprompt", "", "Optional path to system prompt file")
	tempFlag := flag.Float64("temp", -1, "Override temperature (>= 0); -1 uses server default")
	topPFlag := flag.Float64("top-p", -1, "Override top_p (>= 0); -1 uses server default")
	minPFlag := flag.Float64("min-p", -1, "Override min_p (>= 0); -1 uses server default")
	presPenFlag := flag.Float64("presence-penalty", -1, "Override presence_penalty (>= 0); -1 uses server default")
	maxTokens := flag.Int("max-tokens", 6144, "max_tokens per request")
	outDir := flag.String("out", "results/run", "Output directory for results")
	flag.Parse()

	var sysPrompt string
	if *sysPromptPath != "" {
		b, err := os.ReadFile(*sysPromptPath)
		if err != nil {
			fmt.Fprintf(os.Stderr, "read sysprompt: %v\n", err)
			os.Exit(1)
		}
		sysPrompt = strings.TrimSpace(string(b))
	}

	entries, err := os.ReadDir(*casesDir)
	if err != nil {
		fmt.Fprintf(os.Stderr, "read cases dir: %v\n", err)
		os.Exit(1)
	}

	var files []string
	for _, e := range entries {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".json") {
			continue
		}
		if *filterFlag != "" && !strings.Contains(e.Name(), *filterFlag) {
			continue
		}
		files = append(files, filepath.Join(*casesDir, e.Name()))
	}
	sort.Strings(files)

	if len(files) == 0 {
		fmt.Fprintln(os.Stderr, "no matching case files found")
		os.Exit(1)
	}

	if err := os.MkdirAll(*outDir, 0o755); err != nil {
		fmt.Fprintf(os.Stderr, "mkdir outDir: %v\n", err)
		os.Exit(1)
	}

	cgoEnabled := checkCGO()
	client := &http.Client{Timeout: 10 * time.Minute}
	var results []CaseResult

	for _, f := range files {
		raw, err := os.ReadFile(f)
		if err != nil {
			fmt.Fprintf(os.Stderr, "read %s: %v\n", f, err)
			os.Exit(1)
		}
		var tc EvalCase
		if err := json.Unmarshal(raw, &tc); err != nil {
			fmt.Fprintf(os.Stderr, "parse %s: %v\n", f, err)
			os.Exit(1)
		}

		fmt.Printf("=== Running %s (%s) ===\n", tc.ID, tc.Title)
		res := runCase(client, *urlFlag, *modelFlag, sysPrompt, *tempFlag, *topPFlag, *minPFlag, *presPenFlag, *maxTokens, *outDir, cgoEnabled, tc)
		results = append(results, res)

		if res.Err != nil {
			fmt.Printf("  ERROR: %v\n", res.Err)
		} else {
			fmt.Printf("  done in %s | %.1f tok/s | comp=%d tok | reas=%d ch (trunc=%v) | cjk=%d | build=%s | vet=%s | test=%s\n",
				res.Duration.Round(100*time.Millisecond), res.TokPerSec, res.CompletionTokens,
				res.ReasoningChars, res.ReasoningTrunc, res.CJKCount, res.BuildOK, res.VetOK, res.TestOK)
		}
	}

	writeSummary(*outDir, sysPrompt != "", *tempFlag, *minPFlag, results)
}

func checkCGO() bool {
	out, err := exec.Command("go", "env", "CGO_ENABLED").Output()
	if err != nil {
		return false
	}
	return strings.TrimSpace(string(out)) == "1"
}

func countCJK(s string) int {
	n := 0
	for _, r := range s {
		if unicode.Is(unicode.Han, r) {
			n++
		}
	}
	return n
}

func looksTruncated(reasoning string) bool {
	trimmed := strings.TrimSpace(reasoning)
	if len(trimmed) < 6000 {
		return false
	}
	last := trimmed[len(trimmed)-1]
	return last != '.' && last != '!' && last != '?' && last != '`' && last != ')' && last != ':'
}

func runCase(client *http.Client, url, model, sysPrompt string, temp, topP, minP, presPen float64, maxTokens int, outDir string, cgoEnabled bool, tc EvalCase) CaseResult {
	res := CaseResult{Case: tc, BuildOK: "-", VetOK: "-", TestOK: "-"}

	var msgs []ChatMessage
	if sysPrompt != "" {
		msgs = append(msgs, ChatMessage{Role: "system", Content: sysPrompt})
	}
	msgs = append(msgs, ChatMessage{Role: "user", Content: tc.Prompt})

	reqBody := ChatRequest{
		Model:     model,
		Messages:  msgs,
		MaxTokens: maxTokens,
		Stream:    false,
	}
	if temp >= 0 {
		v := temp
		reqBody.Temperature = &v
	}
	if topP >= 0 {
		v := topP
		reqBody.TopP = &v
	}
	if minP >= 0 {
		v := minP
		reqBody.MinP = &v
	}
	if presPen >= 0 {
		v := presPen
		reqBody.PresencePenalty = &v
	}

	payload, err := json.Marshal(reqBody)
	if err != nil {
		res.Err = err
		return res
	}

	start := time.Now()
	resp, err := client.Post(url, "application/json", bytes.NewReader(payload))
	if err != nil {
		res.Err = err
		return res
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	res.Duration = time.Since(start)
	if err != nil {
		res.Err = err
		return res
	}

	if resp.StatusCode != http.StatusOK {
		res.Err = fmt.Errorf("HTTP %d: %s", resp.StatusCode, string(body))
		return res
	}

	var chatResp ChatResponse
	if err := json.Unmarshal(body, &chatResp); err != nil {
		res.Err = fmt.Errorf("unmarshal response: %w", err)
		return res
	}
	if chatResp.Error != nil {
		res.Err = fmt.Errorf("api error: %s", chatResp.Error.Message)
		return res
	}
	if len(chatResp.Choices) == 0 {
		res.Err = fmt.Errorf("empty choices")
		return res
	}

	choice := chatResp.Choices[0]
	res.FinishReason = choice.FinishReason
	res.PromptTokens = chatResp.Usage.PromptTokens
	res.CompletionTokens = chatResp.Usage.CompletionTokens
	res.TokPerSec = chatResp.Timings.PredictedPerSecond
	res.ReasoningChars = len(choice.Message.ReasoningContent)
	res.ReasoningTrunc = looksTruncated(choice.Message.ReasoningContent)
	res.ContentChars = len(choice.Message.Content)
	res.CJKCount = countCJK(choice.Message.Content)

	var verifyLog string
	if tc.VerifyGo {
		buildOK, vetOK, testOK, logText := verifyGoCode(outDir, tc, choice.Message.Content, cgoEnabled)
		res.BuildOK = buildOK
		res.VetOK = vetOK
		res.TestOK = testOK
		verifyLog = logText
	}

	var md strings.Builder
	fmt.Fprintf(&md, "# %s — %s\n\n", tc.ID, tc.Title)
	fmt.Fprintf(&md, "- **Prompt**: %s\n", strings.ReplaceAll(tc.Prompt, "\n", " "))
	fmt.Fprintf(&md, "- **Duration**: %s\n", res.Duration.Round(100*time.Millisecond))
	fmt.Fprintf(&md, "- **Tokens**: prompt=%d, completion=%d\n", res.PromptTokens, res.CompletionTokens)
	fmt.Fprintf(&md, "- **Speed**: %.1f tok/s\n", res.TokPerSec)
	fmt.Fprintf(&md, "- **Finish Reason**: `%s`\n", res.FinishReason)
	fmt.Fprintf(&md, "- **Reasoning Length**: %d chars (truncated=%v)\n", res.ReasoningChars, res.ReasoningTrunc)
	fmt.Fprintf(&md, "- **CJK artifacts in answer**: %d\n", res.CJKCount)
	if tc.VerifyGo {
		fmt.Fprintf(&md, "- **go build**: %s | **go vet**: %s | **go test**: %s\n", res.BuildOK, res.VetOK, res.TestOK)
	}
	md.WriteString("\n## Response\n\n")
	md.WriteString(choice.Message.Content)
	md.WriteString("\n")

	if verifyLog != "" {
		md.WriteString("\n## Go Verification Log\n\n```text\n")
		md.WriteString(verifyLog)
		md.WriteString("\n```\n")
	}

	if choice.Message.ReasoningContent != "" {
		md.WriteString("\n<details>\n<summary>Reasoning trace</summary>\n\n```text\n")
		md.WriteString(choice.Message.ReasoningContent)
		md.WriteString("\n```\n</details>\n")
	}

	outFile := filepath.Join(outDir, tc.ID+".md")
	if err := os.WriteFile(outFile, []byte(md.String()), 0o644); err != nil {
		res.Err = err
	}
	return res
}

func verifyGoCode(outDir string, tc EvalCase, content string, cgoEnabled bool) (string, string, string, string) {
	matches := goBlockRe.FindAllStringSubmatch(content, -1)
	if len(matches) == 0 {
		return "NO_CODE", "NO_CODE", "-", "No ```go code blocks found in response."
	}

	// Collect blocks that have a package declaration.
	type codeBlock struct {
		fileName string
		pkg      string
		code     string
		isTest   bool
	}
	var blocks []codeBlock
	pkgRe := regexp.MustCompile(`(?m)^\s*package\s+([A-Za-z0-9_]+)`)

	for i, m := range matches {
		code := m[1]
		lines := strings.Split(code, "\n")
		fileName := ""
		if len(lines) > 0 {
			if fm := fileHeaderRe.FindStringSubmatch(strings.TrimRight(lines[0], "\r")); len(fm) == 2 {
				fileName = fm[1]
				code = strings.Join(lines[1:], "\n")
			}
		}
		pm := pkgRe.FindStringSubmatch(code)
		if len(pm) < 2 {
			continue
		}
		pkg := pm[1]
		isTest := strings.Contains(code, "func Test") || strings.HasSuffix(fileName, "_test.go")
		if fileName == "" {
			if isTest {
				fileName = fmt.Sprintf("%s_%d_test.go", pkg, i)
			} else if pkg == "main" {
				fileName = fmt.Sprintf("main_%d.go", i)
			} else {
				fileName = fmt.Sprintf("%s_%d.go", pkg, i)
			}
		}
		blocks = append(blocks, codeBlock{fileName: fileName, pkg: pkg, code: code, isTest: isTest})
	}

	if len(blocks) == 0 {
		return "NO_PKG", "NO_PKG", "-", "No Go blocks with `package` declaration found (snippets only)."
	}

	workDir := filepath.Join(outDir, tc.ID+"_verify")
	_ = os.RemoveAll(workDir)
	if err := os.MkdirAll(workDir, 0o755); err != nil {
		return "ERR", "ERR", "ERR", err.Error()
	}

	goMod := "module eval/sample\n\ngo 1.24\n"
	if err := os.WriteFile(filepath.Join(workDir, "go.mod"), []byte(goMod), 0o644); err != nil {
		return "ERR", "ERR", "ERR", err.Error()
	}

	// Put different packages in separate subdirs if there are multiple distinct non-test packages.
	hasTests := false
	pkgDirs := map[string]string{}
	// If there is only one base package (e.g. main, or foo + foo_test), put them in root.
	basePkgs := map[string]bool{}
	for _, b := range blocks {
		bp := strings.TrimSuffix(b.pkg, "_test")
		basePkgs[bp] = true
	}

	for _, b := range blocks {
		if b.isTest {
			hasTests = true
		}
		dir := workDir
		if len(basePkgs) > 1 {
			bp := strings.TrimSuffix(b.pkg, "_test")
			if _, ok := pkgDirs[bp]; !ok {
				pkgDirs[bp] = filepath.Join(workDir, bp)
				_ = os.MkdirAll(pkgDirs[bp], 0o755)
			}
			dir = pkgDirs[bp]
		}
		if err := os.WriteFile(filepath.Join(dir, b.fileName), []byte(b.code), 0o644); err != nil {
			return "ERR", "ERR", "ERR", err.Error()
		}
	}

	var logBuf strings.Builder
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()

	buildCmd := exec.CommandContext(ctx, "go", "build", "./...")
	buildCmd.Dir = workDir
	buildOut, buildErr := buildCmd.CombinedOutput()
	fmt.Fprintf(&logBuf, "$ go build ./...\n%s\n", string(buildOut))
	buildStatus := "PASS"
	if buildErr != nil {
		buildStatus = "FAIL"
		fmt.Fprintf(&logBuf, "build error: %v\n", buildErr)
	}

	vetCmd := exec.CommandContext(ctx, "go", "vet", "./...")
	vetCmd.Dir = workDir
	vetOut, vetErr := vetCmd.CombinedOutput()
	fmt.Fprintf(&logBuf, "$ go vet ./...\n%s\n", string(vetOut))
	vetStatus := "PASS"
	if vetErr != nil {
		vetStatus = "FAIL"
		fmt.Fprintf(&logBuf, "vet error: %v\n", vetErr)
	}

	testStatus := "NO_TESTS"
	if hasTests {
		testArgs := []string{"test", "-v", "./..."}
		if cgoEnabled {
			testArgs = []string{"test", "-race", "-v", "./..."}
		}
		testCmd := exec.CommandContext(ctx, "go", testArgs...)
		testCmd.Dir = workDir
		testOut, testErr := testCmd.CombinedOutput()
		fmt.Fprintf(&logBuf, "$ go %s\n%s\n", strings.Join(testArgs, " "), string(testOut))
		testStatus = "PASS"
		if testErr != nil {
			testStatus = "FAIL"
			fmt.Fprintf(&logBuf, "test error: %v\n", testErr)
		}
	}

	return buildStatus, vetStatus, testStatus, logBuf.String()
}

func writeSummary(outDir string, hasSysPrompt bool, temp, minP float64, results []CaseResult) {
	var sb strings.Builder
	sb.WriteString("# Qwen4-35B-A3B Go Evaluation Summary\n\n")
	fmt.Fprintf(&sb, "- **System prompt**: %v\n", hasSysPrompt)
	if temp >= 0 {
		fmt.Fprintf(&sb, "- **Temperature**: %.2f\n", temp)
	} else {
		sb.WriteString("- **Temperature**: server default\n")
	}
	if minP >= 0 {
		fmt.Fprintf(&sb, "- **Min-P**: %.3f\n", minP)
	}
	sb.WriteString("\n| Case | Time | Speed | Comp Tok | Reasoning (trunc) | CJK | build | vet | test |\n")
	sb.WriteString("|---|---:|---:|---:|---|---:|---|---|---|\n")
	for _, r := range results {
		if r.Err != nil {
			fmt.Fprintf(&sb, "| `%s` | ERR | - | - | - | - | - | - | %v |\n", r.Case.ID, r.Err)
			continue
		}
		truncMark := ""
		if r.ReasoningTrunc {
			truncMark = " **CUT**"
		}
		fmt.Fprintf(&sb, "| [%s](%s.md) | %s | %.1f t/s | %d | %d ch%s | %d | %s | %s | %s |\n",
			r.Case.ID, r.Case.ID, r.Duration.Round(100*time.Millisecond),
			r.TokPerSec, r.CompletionTokens, r.ReasoningChars, truncMark, r.CJKCount,
			r.BuildOK, r.VetOK, r.TestOK)
	}
	_ = os.WriteFile(filepath.Join(outDir, "summary.md"), []byte(sb.String()), 0o644)
	fmt.Printf("\nSummary written to %s\n", filepath.Join(outDir, "summary.md"))
}

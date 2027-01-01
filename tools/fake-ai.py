"""A small stand-in for a service with models, for tests. It answers from this computer only and costs nothing.

    python3 tools/fake-ai.py [PORT]      prints "http://127.0.0.1:PORT/v1" when it is ready

It can be asked in three ways, with the same models behind each: /chat/completions and /responses as OpenAI has them, and /messages as
Anthropic has it. Each refuses what the real one refuses: a result without its step and a step without its result, thoughts that are
missing or altered, a missing version, too many marks for the cache. It counts tokens (four bytes for one) and remembers what it
has read before.

The model's name says what happens:
  good      a short reply in Markdown, in small pieces that cut letters in two
  slow      a long reply, a word every 20 ms          endless   one that never ends
  thinks    thinks first, as reasoning models do      whole     one answer instead of a stream
  busy      429, wait 7 seconds                       cut       the connection ends in the middle
  full      as long as it may be                      broken    500 with a page of HTML
  long      400, too much to read                     sad       an error in the middle of a stream
  echo      says back what it was sent, and whether a key came with it
  helper    lists the files, reads src/main.rs and README.md, proposes a change to each, and says so
            asked for a note, it proposes notes/note.txt and prints it, says "again" twice, and then waits for a long time
            asked about calc.py, it proposes tests for it and runs them, puts right what they find, and runs them again
  steps     asks for what the message says: {"steps": [[["read_file", {"path": "a.rs"}]], ...]}, a list for each round
  loop      asks for the files again and again, until it may not        stubborn  also when it may not
  notools   400 when there are tools        lines     the lines it was given last, with a comment behind each
  team      starts four helpers, plans, checks and writes agents, as `team` below says; it isn't in the list of models
  hurried   429 twice, wait 1 second, then like good  away      hangs up once before a word, then like good
  spent     429, no money left                        shy       doesn't know "stream_options"
  newer     has tools only behind /responses          untold    400, the service was started without tools
  deep      like steps, but thinks before each reply, and wants its thoughts back
  signed    the same, and they are bound to everything that was sent before them
Any other name is a model it doesn't have; behind /messages one that begins with "claude" is like good. With a key it must be "right-key", or what FAKE_AI_KEY says; the model "locked" doesn't answer without one, and with FAKE_AI_STRICT=1 none does.
"""
import hashlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["good", "slow", "endless", "thinks", "whole", "busy", "cut", "full", "broken", "long", "sad", "echo", "locked", "helper", "steps", "loop", "stubborn", "notools", "lines", "hurried", "away", "spent", "shy", "newer", "untold", "deep", "signed"]
REPLY = """Here is **what** to change, in `main.rs`:

```rust
fn main() {
    let files = list("."); // नमस्ते 🎉
}
```

- one
- two, with a [link](https://example.com/)

| a | b |
|---|---|
| 1 | 2 |

Done — that's all."""


def team(system, first, last, rounds, results):
    """What the model "team" does: words, or a list of steps. It is the agent, each of its helpers, the one that checks and the one that
    writes agents, depending on what it was told. Every answer takes half a second."""
    time.sleep(0.5)
    if "Write the instructions for an agent" in first:
        return "SQL reviewer\n\nYou look over SQL. Name every query that will be slow, the slowest first, with its file and line.\nChange nothing that you weren't asked to."
    if "Instead of a report answer with one fenced block of JSON" in first:
        if rounds == 0:
            return [("read_file", {"path": "src/main.rs"})]
        return "```json\n" + json.dumps([
            {"file": "src/main.rs", "line": 4, "quote": "    for i in 0..files.len() - 1 {", "wrong": "The last file is never printed, and an empty folder makes the program panic.", "sure": "high"},
            {"file": "src/main.rs", "line": 9, "quote": "    files.unwrap();", "wrong": "Made up: this line is nowhere.", "sure": "high"},
        ]) + "\n```"
    if "You are a helper: another agent" in system:
        steps = [[("list_files", {})], [("read_file", {"path": "src/main.rs"}), ("search", {"words": "files"})], [("read_file", {"path": "README.md"})]]
        if rounds < len(steps):
            return steps[rounds]
        return "**src/main.rs:4** leaves out the last file.\n\n- `0..files.len() - 1` ends one too early.\n\nWhat I could not find out: whether anybody calls it with an empty folder."
    if "The person wants a plan" in system:
        if rounds == 0:
            return [("read_file", {"path": "src/main.rs"})]
        if rounds == 1:
            return [("propose_edit", {"path": "src/main.rs", "old_text": "0..files.len() - 1", "new_text": "0..files.len()"})]
        return "The loop leaves out the last file.\n\n1. `src/main.rs`: walk over `0..files.len()`.\n2. `src/main.rs`: say how many files there were.\n\n**Checked** with `cargo test` and in an empty folder."
    helpers = [("start_helper", {"name": n, "instructions": "You look at one side of the project only.", "task": t}) for n, t in [("Bug finder", "Look for bugs in src."), ("Reader of the manual", "Does README.md tell the truth?"), ("Tester", "Which cases have no test?"), ("Guard", "Which input could do harm?")]]
    if "one at a time" in last:
        return [helpers[rounds]] if rounds < 4 else f"All {len(results)} have reported, one after the other."
    if "helpers" in last:
        return helpers if rounds == 0 else f"All {len(results)} have reported. The loop in `src/main.rs` leaves out the last file."
    if "SQL" in last:
        return [("propose_agent", {"name": "SQL reviewer", "instructions": "You look over SQL. Name every query that will be slow."})] if rounds == 0 else "The form is open. Change what you like, and save it."
    steps = [[("read_file", {"path": "src/main.rs"})], [("propose_edit", {"path": "src/main.rs", "old_text": "0..files.len() - 1", "new_text": "0..files.len()"})]]
    # The app is in Chinese, so the message that asks for a repair may be in Chinese too.
    if "Fix" not in last and "修复" not in last:
        steps[1] = [("propose_edit", {"path": "src/main.rs", "old_text": "    Ok(())\n", "new_text": "    println!(\"{} files\", files.len());\n    Ok(())\n"})]
    return steps[rounds] if rounds < 2 else "Proposed. Have a look."


def mark(*what):
    return hashlib.sha256(json.dumps(what, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def bare(x):
    """Without what doesn't count: marks for the cache."""
    if isinstance(x, dict):
        return {k: bare(v) for k, v in x.items() if k != "cache_control"}
    return [bare(v) for v in x] if isinstance(x, list) else x


def words_in(content):
    """The text of a message or a result, which is a text or a list of parts."""
    if isinstance(content, str):
        return content
    return "".join(x.get("text") or "" for x in content or [] if isinstance(x, dict))


class No(Exception):
    """The question is refused: why, and the service's own name for that."""


class Memory:
    """What was read before: marks of beginnings."""

    def __init__(self):
        self.lock, self.known, self.times = threading.Lock(), set(), {}

    def read(self, parts, marked):
        """The tokens of the parts: new, read again, and put into the memory. `marked` are the parts where it shall remember."""
        at, sizes, total = [], [], 0
        so_far = ""
        for x in parts:
            so_far = mark(so_far, bare(x))
            total += (len(json.dumps(bare(x), ensure_ascii=False).encode()) + 3) // 4
            at.append(so_far)
            sizes.append(total)
        with self.lock:
            read = max((sizes[k] for i in marked for k in range(max(0, i - 19), i + 1) if at[k] in self.known), default=0)
            put = max((sizes[i] for i in marked), default=0)
            self.known.update(at[i] for i in marked)
        return total - max(read, put), read, max(put - read, 0)

    def nth(self, what):
        with self.lock:
            self.times[what] = self.times.get(what, 0) + 1
            return self.times[what]


MEMORY = Memory()


def from_messages(q, headers):
    """Checks a question as Anthropic does, and gives it the form of the older one."""
    version = headers.get("anthropic-version")
    if not version:
        raise No("anthropic-version: header is required")
    if not isinstance(q.get("max_tokens"), int) or q["max_tokens"] < 1:
        raise No("max_tokens: Field required")
    for k in ("stream_options", "prompt_cache_key", "store", "input", "instructions", "reasoning_effort", "functions", "parallel_tool_calls"):
        if k in q:
            raise No(f"{k}: Extra inputs are not permitted")
    if version >= "2026-10-21" and any(k in q for k in ("temperature", "top_p", "top_k")):
        raise No("temperature: Extra inputs are not permitted")
    all_ = [dict(m, content=[{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]) for m in q["messages"]]
    if not all_ or all_[0]["role"] != "user":
        raise No("messages: first message must use the \"user\" role")
    if all_[-1]["role"] == "assistant":
        raise No("This model does not support assistant message prefill. The conversation must end with a user message.")
    system = [{"type": "text", "text": q["system"]}] if isinstance(q.get("system"), str) else q.get("system") or []
    tools = q.get("tools") or []
    for i, t in enumerate(tools):
        if "function" in t or ("type" not in t and t.get("input_schema", {}).get("type") != "object"):
            raise No(f"tools.{i}.custom.input_schema: Field required")
    parts = tools + system + [dict(b, role=m["role"]) for m in all_ for b in m["content"]]
    marked = [i for i, b in enumerate(parts) if b.get("cache_control")]
    if len(marked) + (1 if q.get("cache_control") else 0) > 4:
        raise No(f"A maximum of 4 blocks with cache_control may be provided. Found {len(marked)}.")
    if q.get("cache_control"):
        marked.append(len(parts) - 1)
    out, open_, before = [{"role": "system", "content": words_in(system)}] if system else [], [], []
    for i, m in enumerate(all_):
        if not m["content"]:
            raise No(f"messages.{i}: user messages must have non-empty content")
        results = [b for b in m["content"] if b["type"] == "tool_result"]
        got = [b["tool_use_id"] for b in results]
        lost = [x for x in open_ if x not in got]
        if lost:
            raise No(f"messages.{i}: `tool_use` ids were found without `tool_result` blocks immediately after: {', '.join(lost)}. Each `tool_use` block must have a corresponding `tool_result` block in the next message.")
        for x in got:
            if x not in open_ or got.count(x) > 1:
                raise No(f"messages.{i}.content.0: unexpected `tool_use_id` found in `tool_result` blocks: {x}. Each `tool_result` block must have a corresponding `tool_use` block in the previous message.")
        if m["role"] == "user" and [b["type"] == "tool_result" for b in m["content"]] != sorted([b["type"] == "tool_result" for b in m["content"]], reverse=True):
            raise No(f"messages.{i}: `tool_result` blocks must come first")
        open_, calls = [], []
        for k, b in enumerate(m["content"]):
            where = f"messages.{i}.content.{k}"
            if b["type"] == "text" and not b["text"].strip():
                raise No(f"{where}: text content blocks must contain non-whitespace text")
            if b["type"] in ("thinking", "redacted_thinking"):
                if b.get("cache_control"):
                    raise No(f"{where}.cache_control: Extra inputs are not permitted")
                if k + 1 == len(m["content"]):
                    raise No(f"messages.{i}: The final block in an assistant message cannot be `thinking`.")
                sign = b.get("signature", "") if b["type"] == "thinking" else b.get("data", "")
                own, _, bound = sign.partition(".")
                if not sign or own != mark(b.get("thinking", "")):
                    raise No(f"{where}: Invalid `signature` in `thinking` block")
                if q["model"] == "signed" and bound != bond(system, tools, before):
                    raise No(f"{where}: Invalid `signature` in `thinking` block. The block is bound to a different conversation.")
            if b["type"] == "tool_use":
                if not tools:
                    raise No("Requests which include `tool_use` or `tool_result` blocks must define tools")
                if not isinstance(b.get("input"), dict):
                    raise No(f"{where}.tool_use.input: Input should be a valid dictionary")
                if not b["id"] or not all(c.isascii() and (c.isalnum() or c in "_-") for c in b["id"] + b["name"]):
                    raise No(f"{where}.tool_use.id: String should match pattern '^[a-zA-Z0-9_-]+$'")
                open_.append(b["id"])
                calls.append({"id": b["id"], "function": {"name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)}})
        before.append(m)
        out += [{"role": "tool", "tool_call_id": b["tool_use_id"], "content": words_in(b.get("content"))} for b in results]
        said = "".join(b["text"] for b in m["content"] if b["type"] == "text" and not (results and b["text"].startswith("<system-reminder>")))
        if calls or said:
            out.append({"role": m["role"], "content": said, **({"tool_calls": calls} if calls else {})})
    if open_:
        raise No(f"messages.{len(all_) - 1}: `tool_use` ids were found without `tool_result` blocks immediately after: {', '.join(open_)}.")
    fresh, read, put = MEMORY.read(parts, marked)
    more = {"tools": tools} if tools else {}
    if (q.get("tool_choice") or {}).get("type") == "none":
        more["tool_choice"] = "none"
    return {"model": q["model"], "stream": q.get("stream", False), "messages": out, "bond": bond(system, tools, all_), **more}, (fresh, read, put)


def bond(system, tools, messages):
    """What thoughts are bound to: everything before them but other thoughts."""
    return mark(words_in(system).strip(), sorted(map(mark, bare(tools))), [[m["role"], [b for b in bare(m["content"]) if "thinking" not in b["type"]]] for m in messages])


def from_responses(q):
    """The same for OpenAI's newer way."""
    for k, better in (("messages", "'input'"), ("max_tokens", "'max_output_tokens'"), ("reasoning_effort", "'reasoning.effort'")):
        if k in q:
            raise No(f"Unsupported parameter: '{k}'. In the Responses API, this parameter has moved to {better}.")
    if "stream_options" in q:
        raise No("Unknown parameter: 'stream_options.include_usage'.")
    if q.get("store") is not False:
        raise No("Store must be set to false")
    for i, t in enumerate(q.get("tools") or []):
        if t.get("type") == "function" and "name" not in t:
            raise No(f"Missing required parameter: 'tools[{i}].name'.")
    items = [{"role": "user", "content": q["input"]}] if isinstance(q["input"], str) else q["input"]
    out = [{"role": "system", "content": q["instructions"]}] if q.get("instructions") else []
    calls, got = [], []
    for i, x in enumerate(items):
        kind = x.get("type", "message")
        after = items[i + 1] if i + 1 < len(items) else {}
        if kind == "reasoning":
            if not after or after.get("role") == "user" or after.get("type") == "function_call_output":
                raise No(f"Item '{x.get('id')}' of type 'reasoning' was provided without its required following item.")
            if x.get("encrypted_content") != "sealed-" + mark(x.get("id"), q["model"]):
                raise No(f"The encrypted content for item {x.get('id')} could not be verified.", "invalid_encrypted_content")
        elif kind == "function_call":
            calls.append(x["call_id"])
            call = {"id": x["call_id"], "function": {"name": x["name"], "arguments": x["arguments"]}}
            if out and out[-1]["role"] == "assistant":
                out[-1].setdefault("tool_calls", []).append(call)
            else:
                out.append({"role": "assistant", "content": "", "tool_calls": [call]})
        elif kind == "function_call_output":
            if x["call_id"] not in calls:
                raise No(f"No tool call found for function call output with call_id {x['call_id']}.")
            got.append(x["call_id"])
            out.append({"role": "tool", "tool_call_id": x["call_id"], "content": words_in(x["output"])})
        else:
            out.append({"role": x["role"], "content": words_in(x["content"])})
    lost = [x for x in calls if x not in got]
    if lost:
        raise No(f"No tool output found for function call {lost[0]}.")
    parts = (q.get("tools") or []) + [{"instructions": q.get("instructions", "")}] + items
    more = {"tools": q["tools"]} if q.get("tools") else {}
    if q.get("tool_choice") == "none":
        more["tool_choice"] = "none"
    return {"model": q["model"], "stream": q.get("stream", False), "messages": out, **more}, MEMORY.read(parts, range(len(parts)))


def from_chat(q):
    """The older way keeps its form, but every step needs its result."""
    open_ = []
    for x in q["messages"]:
        if x["role"] == "tool":
            if x.get("tool_call_id") not in open_:
                raise No("messages with role 'tool' must be a response to a preceeding message with 'tool_calls'.")
            open_.remove(x["tool_call_id"])
            continue
        if open_:
            raise No(f"An assistant message with 'tool_calls' must be followed by tool messages responding to each 'tool_call_id'. The following tool_call_ids did not have response messages: {', '.join(open_)}")
        for c in x.get("tool_calls") or []:
            json.loads(c["function"]["arguments"])
            open_.append(c["id"])
        if x["role"] == "assistant" and q.get("tools"):
            if q["model"] == "deep" and "reasoning_content" not in x:
                raise No("The `reasoning_content` in the thinking mode must be passed back to the API.")
            if q["model"] == "signed" and x.get("tool_calls") and "extra_content" not in x["tool_calls"][0]:
                raise No("Function call is missing a thought_signature in functionCall parts. This is required for tools to work correctly.")
    parts = (q.get("tools") or []) + q["messages"]
    return q, MEMORY.read(parts, range(len(parts)))


class Voice:
    """Says a reply in the older way. What is the same for all three is here."""

    kind = "text/event-stream"

    def __init__(self, web, q, used, whole):
        self.web, self.q, self.used, self.whole = web, q, used, whole
        self.held, self.wrote, self.phase = None, 0, "final_answer"
        self.begin()

    def begin(self):
        self.head()

    def head(self):
        self.web.send_response(200)
        self.web.send_header("Content-Type", self.kind)
        self.web.send_header("Connection", "close")
        self.web.end_headers()
        self.web.close_connection = True
        self.raw(b": hello\n\n")

    def raw(self, data):
        if self.held is not None:
            self.held += data
            return
        self.web.wfile.write(data)
        self.web.wfile.flush()

    def event(self, x):
        # Not escaped, so that letters of several bytes go over the wire.
        self.raw(("data: " + json.dumps(x, ensure_ascii=False) + "\n\n").encode())

    def tokens(self, words):
        self.wrote += len(words.encode())
        return words

    def piece(self, finish=None, **delta):
        self.event({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})

    def say(self, words):
        self.piece(content=self.tokens(words))

    def think(self, words):
        self.piece(role="assistant", content="", **{"reasoning_content" if self.q["model"] == "deep" else "reasoning": self.tokens(words)})

    def ask(self, steps):
        """Asks for steps as the big services do: names first, then the arguments in small pieces, all mixed up."""
        for i, (name, _) in enumerate(steps):
            more = {"extra_content": {"google": {"thought_signature": mark(name, len(self.q["messages"]))}}} if self.q["model"] == "signed" and i == 0 else {}
            self.piece(tool_calls=[{"index": i, "id": f"call_{len(self.q['messages'])}_{i}", "type": "function", "function": {"name": name, "arguments": ""}, **more}])
        all_ = [self.tokens(json.dumps(args, ensure_ascii=False)) for _, args in steps]
        for at in range(0, max(map(len, all_)), 9):
            for i, args in enumerate(all_):
                if args[at : at + 9]:
                    self.piece(tool_calls=[{"index": i, "function": {"arguments": args[at : at + 9]}}])
        self.end("tool_calls")

    def fail(self, message):
        self.event({"error": {"message": message}})

    def end(self, finish="stop"):
        self.piece(finish=finish)
        if (self.q.get("stream_options") or {}).get("include_usage"):
            fresh, read, put = self.used
            out = (self.wrote + 3) // 4
            self.event({"choices": [], "usage": {"prompt_tokens": fresh + read + put, "completion_tokens": out, "total_tokens": fresh + read + put + out, "prompt_tokens_details": {"cached_tokens": read}}})
        self.raw(b"data: [DONE]\n\n")


class MessagesVoice(Voice):
    """The same as Anthropic does it: one part after the other, each with a beginning and an end."""

    def begin(self):
        self.parts, self.open = [], None
        fresh, read, put = self.used
        self.usage = {"input_tokens": fresh, "cache_read_input_tokens": read, "cache_creation_input_tokens": put, "output_tokens": 1}
        self.message = {"id": "msg_1", "type": "message", "role": "assistant", "model": self.q["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": self.usage}
        if not self.whole:
            self.head()
            self.event({"type": "message_start", "message": self.message})
            self.event({"type": "ping"})

    def event(self, x):
        if not self.whole:
            self.raw(f"event: {x['type']}\ndata: {json.dumps(x, ensure_ascii=False)}\n\n".encode())

    def part(self, block):
        """Ends the open part, and begins another one."""
        if self.open is not None:
            if self.open["type"] == "thinking":
                self.open["signature"] = mark(self.open["thinking"]) + "." + self.q["bond"]
                self.event({"type": "content_block_delta", "index": len(self.parts) - 1, "delta": {"type": "signature_delta", "signature": self.open["signature"]}})
            self.event({"type": "content_block_stop", "index": len(self.parts) - 1})
        self.open = block
        if block is not None:
            self.parts.append(block)
            self.event({"type": "content_block_start", "index": len(self.parts) - 1, "content_block": dict(block)})

    def say(self, words):
        if self.open is None or self.open["type"] != "text":
            self.part({"type": "text", "text": ""})
        self.open["text"] += self.tokens(words)
        self.event({"type": "content_block_delta", "index": len(self.parts) - 1, "delta": {"type": "text_delta", "text": words}})

    def think(self, words):
        self.part({"type": "thinking", "thinking": "", "signature": ""})
        self.open["thinking"] += self.tokens(words)
        self.event({"type": "content_block_delta", "index": len(self.parts) - 1, "delta": {"type": "thinking_delta", "thinking": words}})

    def ask(self, steps):
        for i, (name, args) in enumerate(steps):
            self.part({"type": "tool_use", "id": f"toolu_{len(self.q['messages'])}_{i}", "name": name, "input": {}})
            words = self.tokens(json.dumps(args, ensure_ascii=False))
            for at in range(0, len(words), 9):
                self.event({"type": "content_block_delta", "index": len(self.parts) - 1, "delta": {"type": "input_json_delta", "partial_json": words[at : at + 9]}})
            self.open["input"] = args
        self.end("tool_calls")

    def fail(self, message):
        self.event({"type": "error", "error": {"type": "overloaded_error", "message": message}})

    def end(self, finish="stop"):
        self.part(None)
        why = {"stop": "end_turn", "length": "max_tokens", "tool_calls": "tool_use"}[finish]
        self.usage["output_tokens"] = (self.wrote + 3) // 4
        if self.whole:
            return self.web.tell(200, dict(self.message, content=self.parts, stop_reason=why))
        self.event({"type": "message_delta", "delta": {"stop_reason": why, "stop_sequence": None}, "usage": {"output_tokens": self.usage["output_tokens"]}})
        self.event({"type": "message_stop"})


class ResponsesVoice(Voice):
    """The same as OpenAI's newer way has it: items, each with a beginning and an end, and the whole answer once more at the end."""

    def begin(self):
        self.items, self.open = [], None
        self.head()
        self.event({"type": "response.created", "response": {"id": "resp_1", "object": "response", "status": "in_progress", "error": None, "output": [], "usage": None}})

    def event(self, x):
        self.raw(f"event: {x['type']}\ndata: {json.dumps(x, ensure_ascii=False)}\n\n".encode())

    def item(self, x):
        nth = len(self.items) - 1
        if self.open is not None:
            if self.open["type"] == "message":
                self.event({"type": "response.output_text.done", "item_id": self.open["id"], "output_index": nth, "content_index": 0, "text": self.open["content"][0]["text"]})
            self.event({"type": "response.output_item.done", "output_index": nth, "item": dict(self.open, status="completed") if self.open["type"] != "reasoning" else self.open})
        self.open = x
        if x is not None:
            x["id"] = f"{ {'message': 'msg', 'reasoning': 'rs', 'function_call': 'fc'}[x['type']] }_{len(self.q['messages'])}_{len(self.items)}"
            self.items.append(x)
            first = {"message": {"content": []}, "function_call": {"arguments": ""}, "reasoning": {}}[x["type"]]
            self.event({"type": "response.output_item.added", "output_index": len(self.items) - 1, "item": dict(x, **first)})

    def say(self, words):
        if self.open is None or self.open["type"] != "message":
            self.item({"type": "message", "role": "assistant", "phase": self.phase, "content": [{"type": "output_text", "text": "", "annotations": []}]})
        self.open["content"][0]["text"] += self.tokens(words)
        self.event({"type": "response.output_text.delta", "item_id": self.open["id"], "output_index": len(self.items) - 1, "content_index": 0, "delta": words})

    def think(self, words):
        self.item({"type": "reasoning", "summary": []})
        self.open["encrypted_content"] = "sealed-" + mark(self.open["id"], self.q["model"])
        self.tokens(words)

    def ask(self, steps):
        for i, (name, args) in enumerate(steps):
            words = self.tokens(json.dumps(args, ensure_ascii=False))
            self.item({"type": "function_call", "call_id": f"call_{len(self.q['messages'])}_{i}", "name": name, "arguments": words})
            for at in range(0, len(words), 9):
                self.event({"type": "response.function_call_arguments.delta", "item_id": self.open["id"], "output_index": len(self.items) - 1, "delta": words[at : at + 9]})
            self.event({"type": "response.function_call_arguments.done", "item_id": self.open["id"], "output_index": len(self.items) - 1, "arguments": words})
        self.end("tool_calls")

    def fail(self, message):
        self.event({"type": "error", "code": "server_error", "message": message, "param": None})

    def end(self, finish="stop"):
        self.item(None)
        fresh, read, put = self.used
        out = (self.wrote + 3) // 4
        cut = finish == "length"
        self.event({"type": "response.incomplete" if cut else "response.completed", "response": {
            "id": "resp_1", "object": "response", "status": "incomplete" if cut else "completed", "error": None,
            "incomplete_details": {"reason": "max_output_tokens"} if cut else None, "output": self.items,
            "usage": {"input_tokens": fresh + read + put, "input_tokens_details": {"cached_tokens": read, "cache_write_tokens": put}, "output_tokens": out, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": fresh + read + put + out}}})


class Fake(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def tell(self, status, body, kind="application/json", more=()):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for k, v in more:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def refuse(self, status, message, code=None, more=()):
        """Says no, as the one does it that is played."""
        kinds = {400: "invalid_request_error", 401: "authentication_error", 404: "not_found_error", 429: "rate_limit_error", 500: "api_error", 529: "overloaded_error"}
        e = {"type": kinds.get(status, "api_error"), "message": message}
        self.tell(status, {"type": "error", "error": e} if self.way() == "messages" else {"error": dict(e, code=code)}, more=more)

    def way(self):
        return self.path.split("?")[0].removeprefix("/v1/")

    def key(self):
        k = self.headers.get("x-api-key")
        return "Bearer " + k if k else self.headers.get("Authorization", "")

    def refused(self):
        key = self.key()
        if key and key != "Bearer " + os.environ.get("FAKE_AI_KEY", "right-key"):
            self.refuse(401, "Incorrect API key provided: " + key[7:])
            return True
        if not key and os.environ.get("FAKE_AI_STRICT"):
            self.refuse(401, "You didn't provide an API key.")
            return True
        return False

    def do_GET(self):
        if self.way() != "models":
            return self.tell(404, {"error": "no such place"})
        if self.refused():
            return
        if not self.headers.get("anthropic-version"):
            return self.tell(200, {"object": "list", "data": [{"id": m} for m in MODELS]})
        # Told in parts, twenty at a time.
        after = dict(x.partition("=")[::2] for x in self.path.partition("?")[2].split("&")).get("after_id")
        at = MODELS.index(after) + 1 if after in MODELS else 0
        now = MODELS[at : at + 20]
        self.tell(200, {"data": [{"type": "model", "id": m, "display_name": m, "max_input_tokens": 200000, "max_tokens": 64000} for m in now], "has_more": at + 20 < len(MODELS), "first_id": now[0], "last_id": now[-1]})

    def do_POST(self):
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.way() not in ("chat/completions", "messages", "messages/count_tokens", "responses"):
            return self.tell(404, {"error": "no such place"})
        if self.refused():
            return
        m = sent["model"]
        if m == "locked" and not self.key():
            return self.refuse(401, "You didn't provide an API key.")
        if m == "busy":
            return self.refuse(429, "Rate limit reached", more=[("Retry-After", "7")])
        if m == "hurried" and MEMORY.nth(m) < 3:
            return self.refuse(429, "Rate limit reached", more=[("Retry-After", "1")])
        if m == "spent":
            return self.refuse(429, "You exceeded your current quota, please check your plan and billing details.", "insufficient_quota")
        if m == "away" and MEMORY.nth(m) == 1:
            self.close_connection = True
            return
        if m == "broken":
            return self.tell(500, "<html><h1>Oh no</h1></html>", "text/html")
        if m == "long":
            return self.refuse(400, "prompt is too long: 9000 tokens > 4096 maximum" if self.way() == "messages" else "This model's maximum context length is 4096 tokens.")
        if m not in MODELS and m != "team" and not (self.way().startswith("messages") and m.startswith("claude")):
            return self.refuse(404, f"model: {m}" if self.way() == "messages" else f'model "{m}" not found, try pulling it first')
        if m == "notools" and "tools" in sent:
            return self.refuse(400, "registry.ollama.ai/library/notools:latest does not support tools")
        if m == "untold" and "tools" in sent:
            return self.refuse(400, '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set')
        if m == "shy" and "stream_options" in sent:
            return self.refuse(400, "Unrecognized request argument supplied: stream_options")
        if m == "newer" and "tools" in sent and self.way() == "chat/completions":
            return self.refuse(400, "Function tools with reasoning_effort are not supported for newer in /v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort to 'none'.")
        try:
            if self.way() == "messages/count_tokens":
                q, used = from_messages(dict(sent, max_tokens=1), self.headers)
                return self.tell(200, {"input_tokens": sum(used)})
            q, used = from_messages(sent, self.headers) if self.way() == "messages" else from_responses(sent) if self.way() == "responses" else from_chat(sent)
        except No as no:
            return self.refuse(400, *no.args)
        if m == "whole" and self.way() != "messages":
            words, usage = "All at once: ü.", {"prompt_tokens": sum(used), "completion_tokens": 4}
            if self.way() == "responses":
                return self.tell(200, {"object": "response", "status": "completed", "error": None, "output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": words}]}], "usage": {"input_tokens": sum(used), "output_tokens": 4}})
            return self.tell(200, {"choices": [{"message": {"role": "assistant", "content": words}, "finish_reason": "stop"}], "usage": usage})
        voice = {"messages": MessagesVoice, "responses": ResponsesVoice}.get(self.way(), Voice)
        try:
            self.reply(voice(self, q, used, self.way() == "messages" and (m == "whole" or not q["stream"])), q, m, sent)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def reply(self, v, q, m, sent):
        # What was asked for since the person last said something, and what came of it.
        last = max((i for i, x in enumerate(q["messages"]) if x["role"] == "user"), default=0)
        since = q["messages"][last + 1 :]
        rounds = sum(1 for x in since if x.get("tool_calls"))
        results = [x["content"] for x in since if x["role"] == "tool"]
        closed = q.get("tool_choice") == "none"
        if m == "echo":
            v.say(json.dumps({"key": bool(self.key()), "model": m, "messages": q["messages"], "sent": sent}, ensure_ascii=False))
        elif m == "whole":
            v.say("All at once: ü.")
        elif m in ("slow", "endless"):
            n = 0
            while m == "endless" or n < 400:
                v.say(f"word{n} " + ("\n\n" if n % 60 == 59 else ""))
                n += 1
                time.sleep(0.02)
        elif m == "thinks":
            v.think("Let me see.")
            time.sleep(0.1)
            v.say("Thought about it.")
        elif m == "team":
            them = [x["content"] for x in q["messages"] if x["role"] == "user"]
            does = team(q["messages"][0]["content"] if q["messages"][0]["role"] == "system" else "", them[0], them[-1], rounds, results)
            if isinstance(does, list):
                return v.ask(does)
            v.say(does)
        elif m == "helper" and ("calc.py" in q["messages"][last]["content"] or "/new problems" in q["messages"][last]["content"]):
            test = "import unittest\n\nfrom calc import mean\n\n\nclass Mean(unittest.TestCase):\n    def test_of_three(self):\n        self.assertEqual(mean([1, 2, 3]), 2)\n"
            run = ("run_command", {"command": "python3 -m unittest -v tests.test_calc", "why": "To see whether the tests pass."})
            if "/new problems" in q["messages"][last]["content"]:
                v.say("I heard: " + q["messages"][last]["content"])
            elif rounds == 0:
                v.phase = "commentary"
                v.say("I'll read it first.")
                return v.ask([("read_file", {"path": "calc.py"})])
            elif rounds == 1:
                v.phase = "commentary"
                return v.ask([("propose_file", {"path": "tests/test_calc.py", "text": test}), run])
            elif rounds == 2 and ("Exit code 1" in results[-1] or "退出码 1" in results[-1]):
                v.phase = "commentary"
                v.say("The mean divides by one too few.")
                return v.ask([("propose_edit", {"path": "calc.py", "old_text": "(len(xs) - 1)", "new_text": "len(xs)"}), run])
            else:
                v.say("All tests pass now." if ("Exit code 0" in results[-1] or "退出码 0" in results[-1]) else "It didn't work out: " + results[-1])
        elif m == "helper" and "note" in q["messages"][last]["content"].split("\n")[-1]:
            here = os.name == "nt"
            plan = [
                [("propose_file", {"path": "notes/note.txt", "text": "from the agent नमस्ते\n"}), ("run_command", {"command": "type notes\\note.txt" if here else "cat notes/note.txt", "why": "To see whether it is there."})],
                [("run_command", {"command": "echo again äé नमस्ते", "why": "To say it once more."})],
                [("run_command", {"command": "echo again äé नमस्ते", "why": "To say it once more."})],
                [("run_command", {"command": "ping -n 300 127.0.0.1>waits.txt" if here else "sleep 300", "seconds": 600, "why": "To wait for a long time."})],
            ]
            if rounds < len(plan):
                v.phase = "commentary"
                return v.ask(plan[rounds])
            v.say("That was all.")
        elif m == "helper":
            plan = [
                [("list_files", {})],
                [("read_file", {"path": "src/main.rs"}), ("read_file", {"path": "README.md"})],
                [("propose_edit", {"path": "src/main.rs", "old_text": "0..files.len() - 1", "new_text": "0..files.len()"})],
                [("propose_edit", {"path": "src/main.rs", "old_text": "    Ok(())\n", "new_text": "    println!(\"{} files\", files.len());\n    Ok(())\n"}), ("propose_edit", {"path": "README.md", "old_text": "files", "new_text": "all files"})],
            ]
            time.sleep(0.3)
            if rounds < len(plan):
                v.phase = "commentary"
                if rounds == 0:
                    v.say("I'll look at the project first.")
                return v.ask(plan[rounds])
            v.say("The loop left out the last file. I proposed `0..files.len()` and a line with the number of files.")
        elif m == "steps" and "/new problems" in q["messages"][last]["content"]:
            v.say("I heard: " + q["messages"][last]["content"])
        elif m == "newer" and '{"steps"' not in q["messages"][last]["content"]:
            v.ask([("list_files", {})])
        elif m in ("steps", "newer", "deep", "signed"):
            words = q["messages"][last]["content"]
            plan = json.loads(words[words.index('{"steps"') :])["steps"]
            if m in ("deep", "signed") and not (m == "signed" and type(v) is Voice):
                v.think(f"Round {rounds}.")
            if rounds < len(plan):
                v.phase = "commentary"
                if m == "signed":
                    v.say(f"Step {rounds}.")
                return v.ask(plan[rounds])
            v.say("\n===\n".join(results))
        elif m in ("loop", "stubborn"):
            if not closed or m == "stubborn":
                return v.ask([("list_files", {})] * 4)
            v.say(f"Enough after {len(results)}: {(results or ['nothing'])[-1]}")
        elif m == "lines":
            text = q["messages"][last]["content"]
            chosen = text[text.rindex("<file-") :]
            chosen = chosen[chosen.index("\n") + 1 : chosen.index("\n</file-")]
            for word in ["Here", " it", " is:\n", "```rust\n"] + [l + " // changed\n" for l in chosen.split("\n")] + ["```\n"]:
                v.say(word)
                time.sleep(0.05)
        elif m == "sad":
            v.say("Some of it")
            return v.fail("The engine is overloaded")
        else:
            # In small parts that cut letters in two.
            v.held = bytearray()
            for i in range(0, len(REPLY), 3):
                v.say(REPLY[i : i + 3])
            v.end("length" if m == "full" else "stop")
            all_, v.held = bytes(v.held), None
            if m == "cut":
                all_ = all_[: len(all_) // 2]
            for i in range(0, len(all_), 97):
                v.raw(all_[i : i + 97])
            return
        v.end()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 0), Fake)
    server.daemon_threads = True
    print(f"http://127.0.0.1:{server.server_port}/v1", flush=True)
    server.serve_forever()

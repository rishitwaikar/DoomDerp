"""Notes tab: ask an AI model, with YOUR API key (Settings > AI assistant). Without a key this does nothing.

Three switches next to the question decide what the model may use, each on its own:
  Notes      the question is matched against the vault (scanner/vault.py, plain keyword ranking, no embeddings) and the
             best notes are sent along as context
  Scanner    figures from the last scan are sent along: the market summary, the strongest symbols, and any symbol
             named in the question (app.py scanner_context)
  Internet   the provider's own web search tool is switched on (Anthropic, OpenAI itself, Gemini); the provider runs
             the searches, this app fetches nothing
Only the question and what the switches allow leave your computer, and only to the provider you picked.

Providers:
  anthropic   Claude, api.anthropic.com
  openai      OpenAI and anything that speaks its chat-completions format: set the base URL for OpenRouter, Groq, xAI,
              Mistral, a local Ollama (http://localhost:11434/v1, no key needed) ...
  gemini      Google Gemini, generativelanguage.googleapis.com
Add one: write a function (key, model, base, system, msgs, web) -> text and register it in PROVIDERS.
"""
import requests

SYSTEM = "You are the assistant inside a local market screener app. Be brief. You give information, never personalised investment advice."
S_NOTES = (" The user's own Markdown notes that match the question are in <notes>: use them and cite a note by its title in [[double brackets]]."
           " If they do not cover the question, say so plainly.")
S_SCAN = " Figures from the app's last scan are in <app_data>: prefer them to memory for prices, returns, ranks and stages, and say they come from the scan."
S_WEB = " You can search the web: do so for anything recent, and name your sources."
S_NOWEB = " You cannot browse the internet here: answer anything else from general knowledge, marked as such."


def system_prompt(notes, scanner, web):
    return SYSTEM + (S_NOTES if notes else "") + (S_SCAN if scanner else "") + (S_WEB if web else S_NOWEB)


def _post(url, headers, body):
    r = requests.post(url, timeout=90, headers=headers, json=body)
    try:
        d = r.json()
    except ValueError:
        raise RuntimeError(f"AI provider: HTTP {r.status_code}") from None
    if r.status_code != 200:
        e = d.get("error") if isinstance(d, dict) else None
        raise RuntimeError("AI provider: " + str((e.get("message") if isinstance(e, dict) else e) or r.status_code)[:300])
    return d


def anthropic(key, model, base, system, msgs, web=False):
    body = {"model": model, "max_tokens": 1500, "system": system, "messages": msgs}
    if web:                                          # Anthropic's server-side web search tool: it searches, we only read the text blocks
        body.update(max_tokens=3000, tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}])
    d = _post("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, body)
    return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")


def openai(key, model, base, system, msgs, web=False):
    if web:                                          # web search only exists in OpenAI's own Responses API
        if base:
            raise ValueError("Internet access needs a provider with its own web search: Anthropic, OpenAI itself (no base URL) or Gemini. Untick Internet, or switch provider.")
        d = _post("https://api.openai.com/v1/responses", {"Authorization": f"Bearer {key}"},
                  {"model": model, "instructions": system, "input": msgs, "tools": [{"type": "web_search"}]})
        return "".join(c.get("text", "") for o in d.get("output", []) if o.get("type") == "message" for c in o.get("content", []) if c.get("type") == "output_text")
    d = _post((base or "https://api.openai.com/v1").rstrip("/") + "/chat/completions", {"Authorization": f"Bearer {key}"} if key else {},
              {"model": model, "messages": [{"role": "system", "content": system}] + msgs})
    return (d.get("choices") or [{}])[0].get("message", {}).get("content") or ""


def gemini(key, model, base, system, msgs, web=False):
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in msgs]}
    if web:
        body["tools"] = [{"google_search": {}}]      # Grounding with Google Search
    d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": key}, body)
    return "".join(p.get("text", "") for p in ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts", []))


PROVIDERS = {"anthropic": ("Anthropic (Claude)", anthropic), "openai": ("OpenAI, or any OpenAI-compatible service", openai),
             "gemini": ("Google Gemini", gemini)}


def build_prompt(question, hits, extra="", notes=True):
    """hits: [(id, node, text)] from Vault.search. Returns (user message, [{"id", "label"}]). notes=False leaves the notes block out."""
    body = "\n\n".join(f'<note title="{n["label"]}">\n{text[:6000]}\n</note>' for _, n, text in hits)
    msg = (f"<notes>\n{body or '(no matching notes)'}\n</notes>\n" if notes else "") + (f"<app_data>\n{extra}\n</app_data>\n" if extra else "") + f"\nQuestion: {question}"
    return msg, [{"id": i, "label": n["label"]} for i, n, _ in hits]


def ask(question, vault, st, extra="", history=(), notes=True, web=False):
    """st: the settings dict (ai_provider, ai_api_key, ai_model, ai_base_url). extra: the scanner's figures, or "".
    notes / web: the Notes and Internet switches."""
    question = str(question or "").strip()[:2000]
    prov, key, model, base = st.get("ai_provider"), st.get("ai_api_key"), st.get("ai_model"), st.get("ai_base_url")
    if not question:
        raise ValueError("Type a question first.")
    if prov not in PROVIDERS or not model or not (key or (prov == "openai" and base)):      # a local OpenAI-compatible server needs no key
        raise ValueError("Pick a provider and add your API key and a model name in Settings > AI assistant.")
    msg, sources = build_prompt(question, vault.search(question, k=6) if notes else [], extra, notes)
    msgs = [{"role": r, "content": str(c)[:8000]} for r, c in list(history)[-6:] if r in ("user", "assistant")] + [{"role": "user", "content": msg}]
    return {"answer": PROVIDERS[prov][1](key, model, base, system_prompt(notes, bool(extra), web), msgs, web), "sources": sources, "model": model}


if __name__ == "__main__":             # python -m scanner.assistant : offline self-check (the HTTP call is replaced)
    m, src = build_prompt("why NVDA?", [(3, {"label": "NVDA"}, "bought the breakout")])
    assert '<note title="NVDA">' in m and m.endswith("Question: why NVDA?") and src == [{"id": 3, "label": "NVDA"}]
    assert "(no matching notes)" in build_prompt("x", [])[0]
    sent = []
    _post = lambda url, headers, body: sent.append((url, headers, body)) or {       # noqa: F811
        "content": [{"type": "text", "text": "A"}], "choices": [{"message": {"content": "B"}}], "candidates": [{"content": {"parts": [{"text": "C"}]}}]}
    h = [{"role": "assistant", "content": "hi"}, {"role": "user", "content": "q"}]
    assert (anthropic("k", "m", "", "s", h), openai("k", "m", "http://x/v1/", "s", h), gemini("k", "m", "", "s", h)) == ("A", "B", "C")
    assert sent[1][0] == "http://x/v1/chat/completions" and sent[1][2]["messages"][0]["role"] == "system" and sent[2][2]["contents"][0]["role"] == "model"
    assert "tools" not in sent[0][2] and "tools" not in sent[2][2]                   # no internet unless asked
    _post = lambda url, headers, body: sent.append((url, headers, body)) or {       # noqa: F811
        "content": [{"type": "server_tool_use"}, {"type": "text", "text": "A"}, {"type": "web_search_tool_result"}, {"type": "text", "text": "2"}],
        "choices": [{"message": {"content": "B"}}], "output": [{"type": "web_search_call"}, {"type": "message", "content": [{"type": "output_text", "text": "B2"}]}], "candidates": [{"content": {"parts": [{"text": "C2"}]}}]}
    assert (anthropic("k", "m", "", "s", h, True), openai("k", "m", "", "s", h, True), gemini("k", "m", "", "s", h, True)) == ("A2", "B2", "C2")
    assert sent[3][2]["tools"][0]["name"] == "web_search" and sent[4][0].endswith("/v1/responses") and sent[4][2]["tools"] == [{"type": "web_search"}] and sent[5][2]["tools"] == [{"google_search": {}}]
    try:
        openai("k", "m", "http://x/v1", "s", h, True)
        raise SystemExit("a custom base URL has no web search")
    except ValueError:
        pass
    assert "<notes>" not in build_prompt("x", [], "DATA", notes=False)[0] and "<app_data>" in build_prompt("x", [], "DATA", notes=False)[0]
    assert "[[double" in system_prompt(True, False, False) and "search the web" in system_prompt(False, True, True) and "<app_data>" not in system_prompt(True, False, False)
    assert "key=" not in sent[2][0] and sent[2][1]["x-goog-api-key"] == "k"          # keys travel in headers, never in a URL

    class V:
        search = staticmethod(lambda q, k=6: [])
    try:
        ask("q", V, {"ai_provider": "anthropic", "ai_model": "m"})
        raise SystemExit("should have refused without a key")
    except ValueError:
        pass
    assert ask("q", V, {"ai_provider": "openai", "ai_model": "m", "ai_base_url": "http://localhost:11434/v1"})["answer"] == "B"
    print("assistant ok")

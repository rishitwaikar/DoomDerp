"""Notes tab: ask an AI model about your own notes, with YOUR API key (Settings > AI assistant). Without a key this does nothing.

The question is matched against the vault (scanner/vault.py, plain keyword ranking, no embeddings), the best notes are
sent along as context, and the answer comes back with the notes it was given. Only those notes and the question leave
your computer, and only to the provider you picked.

Providers:
  anthropic   Claude, api.anthropic.com
  openai      OpenAI and anything that speaks its chat-completions format: set the base URL for OpenRouter, Groq, xAI,
              Mistral, a local Ollama (http://localhost:11434/v1, no key needed) ...
  gemini      Google Gemini, generativelanguage.googleapis.com
Add one: write a function (key, model, base, system, msgs) -> text and register it in PROVIDERS.
"""
import requests

SYSTEM = ("You answer questions about the user's own Markdown notes from a local stock screener app. Use the notes given in "
          "<notes>; cite a note by its title in [[double brackets]]. If the notes do not cover the question, say so plainly "
          "and answer from general knowledge, marked as such. Be brief. You give information, never personalised investment advice.")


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


def anthropic(key, model, base, system, msgs):
    d = _post("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"},
              {"model": model, "max_tokens": 1500, "system": system, "messages": msgs})
    return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")


def openai(key, model, base, system, msgs):
    d = _post((base or "https://api.openai.com/v1").rstrip("/") + "/chat/completions", {"Authorization": f"Bearer {key}"} if key else {},
              {"model": model, "messages": [{"role": "system", "content": system}] + msgs})
    return (d.get("choices") or [{}])[0].get("message", {}).get("content") or ""


def gemini(key, model, base, system, msgs):
    d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": key},
              {"system_instruction": {"parts": [{"text": system}]},
               "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in msgs]})
    return "".join(p.get("text", "") for p in ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts", []))


PROVIDERS = {"anthropic": ("Anthropic (Claude)", anthropic), "openai": ("OpenAI, or any OpenAI-compatible service", openai),
             "gemini": ("Google Gemini", gemini)}


def build_prompt(question, hits, extra=""):
    """hits: [(id, node, text)] from Vault.search. Returns (user message, [{"id", "label"}])."""
    notes = "\n\n".join(f'<note title="{n["label"]}">\n{text[:6000]}\n</note>' for _, n, text in hits)
    msg = f"<notes>\n{notes or '(no matching notes)'}\n</notes>\n" + (f"<app_data>\n{extra}\n</app_data>\n" if extra else "") + f"\nQuestion: {question}"
    return msg, [{"id": i, "label": n["label"]} for i, n, _ in hits]


def ask(question, vault, st, extra="", history=()):
    """st: the settings dict (ai_provider, ai_api_key, ai_model, ai_base_url)."""
    question = str(question or "").strip()[:2000]
    prov, key, model, base = st.get("ai_provider"), st.get("ai_api_key"), st.get("ai_model"), st.get("ai_base_url")
    if not question:
        raise ValueError("Type a question first.")
    if prov not in PROVIDERS or not model or not (key or (prov == "openai" and base)):      # a local OpenAI-compatible server needs no key
        raise ValueError("Pick a provider and add your API key and a model name in Settings > AI assistant.")
    msg, sources = build_prompt(question, vault.search(question, k=6), extra)
    msgs = [{"role": r, "content": str(c)[:8000]} for r, c in list(history)[-6:] if r in ("user", "assistant")] + [{"role": "user", "content": msg}]
    return {"answer": PROVIDERS[prov][1](key, model, base, SYSTEM, msgs), "sources": sources, "model": model}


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

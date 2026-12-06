"""The vault (a folder of Markdown notes, Obsidian-compatible): index every .md note into the graph the Notes tab draws, and write notes.

Graph rules: one node per note (label = file name, group = its parent folder, ~700-character excerpt).
Two notes are linked when one [[wikilinks]] the other or mentions its title. A [[wikilink]] to a note that
does not exist yet becomes a faint "unresolved" node, as in Obsidian's graph. Every node's id is its index
in the nodes list.

    python3 -m scanner.vault         # print what the indexer sees
"""
import math
import os
import re
import threading
import time
from datetime import datetime

TAG = re.compile(r"(?<![\w#/&])#([A-Za-z][\w/-]{1,30})")
FM_TAGS = re.compile(r"^tags:\s*\[?([^\]\n]*)\]?", re.M)
HUBS = {"index", "log", "agents", "vault health"}
FOLDER_W = {"Journal": 1.5, "Playbook": 1.25, "Daily": 0.9}
WIKI = re.compile(r"\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|[^\]\n]*)?\]\]")
FRONT = re.compile(r"\A---\n.*?\n---\n", re.S)
WORD = re.compile(r"[a-z0-9][a-z0-9'&.-]*")
STOP = set("""a an the and or but if then else of to in on at by for with from as is are was were be been being it its
this that these those i me my we our you your he she they them his her their what which who whom whose when where why
how all any both each few more most other some such no nor not only own same so than too very can will just should
now do does did doing have has had having about above below up down out over under again further once here there
would could into through during before after between also get got please tell show give me us vs any much many
hey hi hello ok okay think know want need like make one two way""".split())
GEN_START, GEN_END = "<!-- generated:start -->", "<!-- generated:end -->"


def _words(text):
    return [w.strip(".-'") for w in WORD.findall(text.lower()) if len(w) > 2 and w not in STOP]


def _tf(words):
    d = {}
    for w in words:
        d[w] = d.get(w, 0) + 1
    return d


def _plain(md):
    md = FRONT.sub("", md)
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    md = WIKI.sub(lambda m: m.group(1), md)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"^#+\s*", "", md, flags=re.M)
    md = re.sub(r"[*_`>|]+", "", md)
    md = re.sub(r"^\s*[-+]\s+", "• ", md, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


class Vault:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        os.makedirs(self.path, exist_ok=True)
        self._sig, self._graph, self._docs = None, None, []
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ index
    def _files(self):
        out = []
        for root, dirs, files in os.walk(self.path):
            dirs[:] = [d for d in dirs if not d.startswith(".")]          # skip .obsidian, .trash
            for f in files:
                if f.endswith(".md") and not f.startswith("."):
                    out.append(os.path.join(root, f))
        return sorted(out)

    def graph(self):
        """{"nodes": [...], "links": [...]} rebuilt only when a note was added, removed or edited."""
        files = self._files()
        sig = (len(files), max((os.path.getmtime(f) for f in files), default=0))
        with self._lock:
            if sig == self._sig and self._graph:
                return self._graph
            nodes, docs, by_title = [], [], {}
            for f in files:
                try:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        raw = fh.read()
                except OSError:
                    continue
                rel = os.path.relpath(f, self.path)
                title = os.path.splitext(os.path.basename(f))[0]
                folder = os.path.dirname(rel) or "vault"
                plain = _plain(raw)
                fm = FRONT.match(raw)
                tags = set()
                if fm:
                    for m in FM_TAGS.findall(fm.group(0)):
                        tags |= {t.strip().strip("'\"#") for t in m.split(",") if t.strip()}
                tags |= set(TAG.findall(FRONT.sub("", raw)))
                i = len(nodes)
                nodes.append({"id": i, "label": title, "group": folder.split(os.sep)[0], "path": rel,
                              "excerpt": plain[:700] + ("…" if len(plain) > 700 else ""), "size": len(plain),
                              "mtime": os.path.getmtime(f), "tags": sorted(tags)})
                words = _words(title + " " + plain)
                docs.append({"title": title, "tl": title.lower(), "text": plain, "low": plain.lower(),
                             "wiki": [w.strip() for w in WIKI.findall(re.sub(r"`[^`\n]*`", "", raw))], "words": words, "tf": _tf(words),
                             "group": folder.split(os.sep)[0], "mtime": os.path.getmtime(f)})
                by_title.setdefault(title.lower(), i)
            links = set()
            n_real = len(nodes)
            for i, d in enumerate(docs):
                if d["tl"] in HUBS:                                       # index / log link everything: keep them out of the web
                    continue
                for w in d["wiki"]:
                    j = by_title.get(w.lower())
                    if j is None:                                         # "A: B" links find the file "A - B"
                        j = by_title.get(re.sub(r"\s+", " ", re.sub(r"[:/\\]", " -", w)).strip().lower())
                    if j is None:                                         # unresolved link: no ghost nodes (subtraction)
                        continue
                    if j != i:
                        links.add((min(i, j), max(i, j)))
                for j in range(n_real):                                   # title mentions
                    if docs[j]["tl"] in HUBS:
                        continue
                    if j == i:
                        continue
                    t = docs[j]["title"]
                    if len(t) < 3:
                        continue
                    if t.isupper() and len(t) <= 5:                       # tickers: exact, case-sensitive
                        if t in d["text"] and re.search(r"(?<![A-Za-z$])\$?" + re.escape(t) + r"(?![A-Za-z])", d["text"]):
                            links.add((min(i, j), max(i, j)))
                    elif len(t) >= 4 and docs[j]["tl"] in d["low"]:
                        if re.search(r"(?<![a-z])" + re.escape(docs[j]["tl"]) + r"(?![a-z])", d["low"]):
                            links.add((min(i, j), max(i, j)))
            tag_ids = {}
            for i, n in enumerate(nodes[:0]):                              # tag hub nodes removed (they only added clutter)
                for t in n.get("tags", []):
                    if t.lower() in ("ticker",):
                        continue
                    j = tag_ids.get(t.lower())
                    if j is None:
                        j = len(nodes)
                        nodes.append({"id": j, "label": "#" + t, "group": "tag", "path": None, "size": 0,
                                      "excerpt": f"Notes tagged #{t}."})
                        tag_ids[t.lower()] = j
                    links.add((min(i, j), max(i, j)))
            deg = [0] * len(nodes)
            for a, b in links:
                deg[a] += 1
                deg[b] += 1
            # nothing floats: a note with no links joins the best-linked note of its folder (or of the whole vault)
            for i in range(n_real):
                if deg[i]:
                    continue
                pool = [j for j in range(n_real) if j != i and deg[j] and docs[j]["group"] == docs[i]["group"]] or \
                       [j for j in range(n_real) if j != i and deg[j]]
                if pool:
                    j = max(pool, key=lambda x: deg[x])
                    links.add((min(i, j), max(i, j)))
                    deg[i] += 1
                    deg[j] += 1
            for n in nodes:
                n["deg"] = deg[n["id"]]
            self._graph = {"nodes": nodes, "links": [{"source": a, "target": b} for a, b in sorted(links)],
                           "built": time.time(), "vault": self.path}
            self._docs, self._sig = docs, sig
            return self._graph

    # ------------------------------------------------------------------ retrieval
    def search(self, question, k=6, boost=()):
        """Top-k notes by BM25 relevance; title words count 3x, your journal and playbook rank a little higher,
        recent daily briefs beat old ones, and tickers/titles in `boost` are pulled to the top."""
        g = self.graph()
        q = set(_words(question))
        boost = {b.lower() for b in boost}
        docs = self._docs
        if not docs:
            return []
        N = len(docs)
        avg = sum(len(d["words"]) for d in docs) / N or 1
        df = {w: sum(1 for d in docs if w in d["tf"]) for w in q}
        now = time.time()
        scored = []
        for i, d in enumerate(docs):
            title_w = set(_words(d["title"]))
            s = 0.0
            for w in q:
                tf = d["tf"].get(w, 0)
                if tf:
                    idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
                    s += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(d["words"]) / avg))
                if w in title_w:
                    s += 3
            if d["tl"] in boost:
                s += 8
            if s <= 0:
                continue
            s *= FOLDER_W.get(d["group"], 1.0)
            if d["group"] == "Daily":
                s *= 1.3 if now - d["mtime"] < 2 * 86400 else 0.8
            scored.append((s, i))
        scored.sort(reverse=True)
        return [(i, g["nodes"][i], docs[i]["text"]) for s, i in scored[:k]]

    def backlinks(self, i):
        g = self.graph()
        out = []
        for l in g["links"]:
            j = l["target"] if l["source"] == i else l["source"] if l["target"] == i else None
            if j is not None:
                n = g["nodes"][j]
                out.append({"id": j, "label": n["label"], "group": n["group"]})
        return sorted(out, key=lambda x: (x["group"], x["label"]))

    def read(self, i):
        g = self.graph()
        if not (0 <= i < len(g["nodes"])) or not g["nodes"][i]["path"]:
            return None
        n = g["nodes"][i]
        full = os.path.join(self.path, n["path"])
        with open(full, encoding="utf-8", errors="replace") as f:
            text = f.read()
        return {**n, "text": text[:8000], "abs": full, "backlinks": self.backlinks(i)}

    # ------------------------------------------------------------------ writing
    def _safe(self, rel):
        p = os.path.abspath(os.path.join(self.path, rel))
        if not p.startswith(self.path + os.sep):
            raise ValueError("outside the vault")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    def write_generated(self, rel, body, header="", footer="## My notes\n\n"):
        """Write the generated part of a note between markers and keep anything the user wrote around it."""
        p = self._safe(rel)
        block = f"{GEN_START}\n{body.strip()}\n{GEN_END}"
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                old = f.read()
            if GEN_START in old and GEN_END in old:
                a, rest = old.split(GEN_START, 1)
                new = a + block + rest.split(GEN_END, 1)[1]
            else:
                new = old.rstrip() + "\n\n" + block + "\n"
        else:
            new = (header.strip() + "\n\n" if header else "") + block + "\n\n" + footer
        with open(p, "w", encoding="utf-8") as f:
            f.write(new)
        return p

    def write_note(self, rel, text):
        p = self._safe(rel)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def append(self, rel, text, header=""):
        """Add text to the end of a note (creating it with `header` first if needed)."""
        p = self._safe(rel)
        new = not os.path.exists(p)
        with open(p, "a", encoding="utf-8") as f:
            if new and header:
                f.write(header.rstrip() + "\n\n")
            f.write(text.rstrip() + "\n")
        return p

    def read_rel(self, rel):
        try:
            with open(os.path.join(self.path, rel), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    def exists(self, rel):
        return os.path.exists(os.path.join(self.path, rel))


def slug(s, n=48):
    s = re.sub(r"[^A-Za-z0-9 ._-]+", "", s).strip(" .")
    return (s[:n].rstrip(" .") or "note")


def today():
    return datetime.now().strftime("%Y-%m-%d")


if __name__ == "__main__":
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    v = Vault(sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "vault"))
    g = v.graph()
    print(f"{len(g['nodes'])} nodes, {len(g['links'])} links in {v.path}")
    for n in g["nodes"][:15]:
        print(f"  {n['id']:>3}  {n['group']:<12} {n['label']}  ({n['deg']} links)")

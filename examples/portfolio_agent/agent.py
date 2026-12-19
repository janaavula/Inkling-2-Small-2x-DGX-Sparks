#!/usr/bin/env python3
"""A private portfolio analyst: Inkling 2 Small answers questions about a local
SQLite database by calling tools. Nothing leaves the machine.

  python3 agent.py "Which sector is my largest?"     ask one question, show every step
  python3 agent.py --eval                            run questions.jsonl and score the answers

Standard library only. Talks to the OpenAI-compatible server from ../../start.sh."""
import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
DB = HERE / "portfolio.db"
MODEL = "Inkling-2-Small"
SYSTEM = """You are a careful portfolio analyst working on the user's private brokerage records, \
stored in a SQLite database. Use the tools to inspect the schema and query the data; never guess a number. \
If a query fails, read the error and fix the query. Today is 2026-12-01.
When you are done, explain the result in one or two sentences and finish with a last line of the form
ANSWER: <value>
where <value> is just the number (no currency sign, no thousands separators) or the single name asked for."""

TOOLS = [
    {"type": "function", "function": {
        "name": "list_tables",
        "description": "List every table in the database with its columns and row count.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "run_sql",
        "description": "Run one read-only SQLite SELECT statement and get the rows back (at most 50).",
        "parameters": {"type": "object", "required": ["query"],
                       "properties": {"query": {"type": "string", "description": "A single SELECT statement."}}}}},
]


def list_tables():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = []
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        cols = ", ".join(f"{c[1]} {c[2]}" for c in con.execute(f'PRAGMA table_info("{name}")'))
        rows = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        out.append(f"{name}({cols})  -- {rows} rows")
    con.close()
    return "\n".join(out)


def run_sql(query):
    # The file is opened read-only, so a statement that tries to write fails in SQLite itself.
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        cur = con.execute(query)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(51)
    except sqlite3.Error as e:
        return f"SQL error: {e}"
    finally:
        con.close()
    text = json.dumps({"columns": cols, "rows": rows[:50]})
    return text + ("\n(more rows not shown; add LIMIT or aggregate)" if len(rows) > 50 else "")


def call_tool(name, args):
    if name == "list_tables":
        return list_tables()
    if name == "run_sql":
        return run_sql(str(args.get("query", "")))
    return f"Unknown tool: {name}"


def chat(url, messages, effort):
    body = {"model": MODEL, "messages": messages, "tools": TOOLS, "max_tokens": 8192,
            "chat_template_kwargs": {"reasoning_effort": effort}}  # sampling: the server's defaults
    req = urllib.request.Request(url + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def ask(url, question, effort="medium", verbose=True, max_steps=12):
    """Run the tool loop. Returns (final_text, stats)."""
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": question}]
    stats = {"steps": 0, "tool_calls": 0, "sql_errors": 0, "completion_tokens": 0, "seconds": 0.0}
    t0 = time.time()
    for _ in range(max_steps):
        out = chat(url, messages, effort)
        msg = out["choices"][0]["message"]
        stats["steps"] += 1
        stats["completion_tokens"] += out["usage"]["completion_tokens"]
        calls = msg.get("tool_calls") or []
        # Send back only the fields the chat template reads.
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         **({"tool_calls": calls} if calls else {})})
        if not calls:
            stats["seconds"] = round(time.time() - t0, 1)
            return msg.get("content") or "", stats
        for c in calls:
            args = json.loads(c["function"]["arguments"] or "{}")
            result = call_tool(c["function"]["name"], args)
            stats["tool_calls"] += 1
            stats["sql_errors"] += result.startswith("SQL error")
            if verbose:
                print(f"  -> {c['function']['name']}({args.get('query', '')})")
                print("     " + result[:300].replace("\n", "\n     ") + ("..." if len(result) > 300 else ""))
            messages.append({"role": "tool", "tool_call_id": c["id"], "name": c["function"]["name"],
                             "content": result})
    stats["seconds"] = round(time.time() - t0, 1)
    return "(stopped: too many steps)", stats


def extract(text):
    m = re.findall(r"ANSWER:\s*(.+)", text)
    return m[-1].strip().strip("*`. ") if m else ""


def correct(got, want):
    if isinstance(want, str):
        return want.lower() in got.lower()
    try:
        g = float(got.replace(",", "").replace("$", "").replace("%", ""))
    except ValueError:
        return False
    return abs(g - want) <= max(0.01, 0.005 * abs(want))  # within 0.5%


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?")
    ap.add_argument("--eval", action="store_true", help="run questions.jsonl and score the answers")
    ap.add_argument("--url", default="http://127.0.0.1:8888/v1")
    ap.add_argument("--effort", default="medium", choices=["none", "minimal", "low", "medium", "high", "xhigh", "max"],
                    help="how long the model reasons before each step")
    ap.add_argument("--out", default=str(HERE / "results.json"))
    a = ap.parse_args()
    if not DB.exists():
        sys.exit("portfolio.db is missing. Run: python3 make_data.py")
    if not a.eval:
        if not a.question:
            ap.error("give a question, or --eval")
        text, stats = ask(a.url, a.question, a.effort)
        print("\n" + text + f"\n\n[{stats}]")
        return
    results = []
    for line in open(HERE / "questions.jsonl"):
        q = json.loads(line)
        text, stats = ask(a.url, q["question"], a.effort, verbose=False)
        got = extract(text)
        ok = correct(got, q["answer"])
        results.append({"question": q["question"], "expected": q["answer"], "got": got, "correct": ok, **stats})
        print(f"{'PASS' if ok else 'FAIL'}  expected {q['answer']!s:>12}  got {got:>12}  "
              f"{stats['tool_calls']} calls, {stats['seconds']}s  {q['question'][:60]}")
    n = sum(r["correct"] for r in results)
    toks, secs = sum(r["completion_tokens"] for r in results), sum(r["seconds"] for r in results)
    summary = {"correct": n, "total": len(results), "effort": a.effort, "seconds": round(secs, 1),
               "completion_tokens": toks, "sql_errors_recovered": sum(r["sql_errors"] for r in results if r["correct"])}
    json.dump({"summary": summary, "results": results}, open(a.out, "w"), indent=1)
    print(f"\n{n}/{len(results)} correct in {secs:.0f}s ({toks} generated tokens). Saved {a.out}")


if __name__ == "__main__":
    main()

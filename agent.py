# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2"]
# ///
"""Inkling 2 Mini (llama-server) に MCP サーバーの道具を持たせて、ひとりで作業させる、つなぎ役。

  uv run agent.py examples/picture-book/config.json [--name run1] [--effort medium] [--max-turns 40] [--task fix.md]

- llama-server の OpenAI 互換 API (/v1/chat/completions) と、stdio の MCP サーバーのあいだで道具の呼び出しを中継する。
- MCP の道具が画像を返したら、その画像を次のメッセージでモデルに見せる (tool メッセージには画像を入れられないため)。
- このスクリプトの道具: look_at_image (作業フォルダの画像を見る) / write_file (作業フォルダに文章を書く) / finish (終わりの報告)。
- やりとりは、作業フォルダの log.jsonl にすべて残す (画像は枚数だけ)。
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import sys
import time
import urllib.request
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
TEXT_EXT = {".md", ".txt", ".json", ".html", ".csv"}

LOCAL_TOOLS = [
    {"type": "function", "function": {
        "name": "look_at_image",
        "description": "作業フォルダの中の画像を見る (1 回に 4 枚まで)。作った絵が意図どおりかを確かめるのに使う。",
        "parameters": {"type": "object", "properties": {
            "paths": {"type": "array", "items": {"type": "string"},
                      "description": "作業フォルダからの相対パス (例 page-1.png)"}},
            "required": ["paths"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "作業フォルダに文章のファイル (.md .txt .json .html .csv) を書く。同じ名前なら上書きする。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "作業フォルダからの相対パス (例 book.md)"},
            "content": {"type": "string"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "finish",
        "description": "作業を終える。できたもの・気になっていること・人に頼みたいことを報告する。",
        "parameters": {"type": "object", "properties": {"report": {"type": "string"}}, "required": ["report"]}}},
]


def expand(value, env: dict):
    """設定の中の ${NAME} を env (なければ環境変数) で置きかえる。"""
    if isinstance(value, str):
        def sub(m):
            name = m.group(1)
            if name in env:
                return env[name]
            if name in os.environ:
                return os.environ[name]
            raise SystemExit(f"設定に ${{{name}}} がありますが、環境変数 {name} がありません")
        return re.sub(r"\$\{(\w+)\}", sub, value)
    if isinstance(value, list):
        return [expand(v, env) for v in value]
    if isinstance(value, dict):
        return {k: expand(v, env) for k, v in value.items()}
    return value


def inside(workdir: Path, rel: str) -> Path:
    p = (workdir / rel).resolve()
    if p != workdir and workdir not in p.parents:
        raise ValueError("作業フォルダの外は扱えません")
    return p


def local_tool(workdir: Path, name: str, args: dict):
    """(結果の文字列, 画像の data URL の配列)"""
    if name == "look_at_image":
        urls = []
        paths = list(args.get("paths", []))[:4]
        for rel in paths:
            p = inside(workdir, rel)
            if not p.is_file():
                raise ValueError(f"ファイルがありません: {rel}")
            mime = IMAGE_EXT.get(p.suffix.lower())
            if not mime:
                raise ValueError(f"画像ではありません: {rel}")
            urls.append(f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}")
        return f"{paths} を、次のメッセージで画像として渡します。", urls
    if name == "write_file":
        p = inside(workdir, args["path"])
        if p.suffix.lower() not in TEXT_EXT:
            raise ValueError(f"書けるのは {sorted(TEXT_EXT)} だけです")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args["content"], encoding="utf-8")
        return f"書きました: {args['path']} ({len(args['content'])} 文字)", []
    raise ValueError(f"知らない道具: {name}")


def chat(url: str, messages, tools, effort: str, max_tokens: int, seed: int | None):
    # サンプリングは Unsloth の案内どおり (temp 1.0 / top_p 1.0 / top_k 0 / min_p 0)
    body = {"messages": messages, "tools": tools, "temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0,
            "max_tokens": max_tokens, "chat_template_kwargs": {"reasoning_effort": effort}}
    if seed is not None:
        body["seed"] = seed
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3600) as r:
        return json.load(r)


def tool_spec(t) -> dict:
    schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}
    return {"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": schema}}


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="例 examples/picture-book/config.json")
    ap.add_argument("--name", default="run", help="作業フォルダの名前 (config の workdir の下に作る)")
    ap.add_argument("--task", default=None, help="お題のファイル (config の task の代わりに使う。直しの指示など)")
    ap.add_argument("--url", default=os.environ.get("INKLING_URL", "http://127.0.0.1:8189/v1"))
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()

    cfg_path = Path(a.config).resolve()
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    workdir = (cfg_path.parent / raw.get("workdir", "work") / a.name).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    cfg = expand(raw, {"WORKDIR": str(workdir), "CONFIG_DIR": str(cfg_path.parent)})
    task = (Path(a.task).resolve() if a.task else cfg_path.parent / cfg["task"]).read_text(encoding="utf-8")
    allow = set(cfg.get("allow", []))

    log = (workdir / "log.jsonl").open("w", encoding="utf-8")
    def rec(kind, **kw):
        kw.update(kind=kind, t=round(time.time(), 1))
        log.write(json.dumps(kw, ensure_ascii=False) + "\n"); log.flush()

    async with AsyncExitStack() as stack:
        sessions, tools, instructions = {}, [], []
        for sname, s in cfg["mcp_servers"].items():
            params = StdioServerParameters(command=s["command"], args=s.get("args", []),
                                           env={**os.environ, **s.get("env", {})}, cwd=s.get("cwd"))
            r, w = await stack.enter_async_context(stdio_client(params))
            sess = await stack.enter_async_context(ClientSession(r, w))
            init = await sess.initialize()
            if init.instructions:
                instructions.append(f"## {sname}\n{init.instructions}")
            for t in (await sess.list_tools()).tools:
                if allow and t.name not in allow:
                    continue
                if t.name in sessions:
                    raise SystemExit(f"道具の名前がかぶっています: {t.name}")
                sessions[t.name] = sess
                tools.append(tool_spec(t))
        tools += LOCAL_TOOLS

        system = "\n\n".join(instructions + [
            f"作業フォルダは {workdir} です。作ったファイルは、ここに置いてください。",
            "あなたは、この道具だけを使って、ひとりで作業します。人は手伝いません。道具の結果を見て、自分で次を決めてください。",
        ])
        messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
        rec("start", model_url=a.url, effort=a.effort, tools=[t["function"]["name"] for t in tools],
            system=system, task=task)
        print(f"作業フォルダ: {workdir}\n道具: {[t['function']['name'] for t in tools]}", flush=True)

        t_start = time.time()
        for turn in range(1, a.max_turns + 1):
            t0 = time.time()
            resp = chat(a.url, messages, tools, a.effort, a.max_tokens, a.seed)
            m = resp["choices"][0]["message"]
            calls = m.get("tool_calls") or []
            rec("assistant", turn=turn, wall=round(time.time() - t0, 1), finish=resp["choices"][0].get("finish_reason"),
                usage=resp.get("usage"), content=m.get("content"), reasoning=m.get("reasoning_content"), tool_calls=calls)
            print(f"[{turn}] {time.time() - t0:.0f}s {resp.get('usage', {}).get('completion_tokens')}tok "
                  f"calls={[c['function']['name'] for c in calls]}", flush=True)
            if m.get("content"):
                print("   ", m["content"][:300].replace("\n", " / "), flush=True)
            messages.append({"role": "assistant", "content": m.get("content") or "", **({"tool_calls": calls} if calls else {})})
            if not calls:
                messages.append({"role": "user", "content": "続けてください。終わったら finish を呼んでください。"})
                rec("nudge", turn=turn)
                continue

            images, report = [], None
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    if name == "finish":
                        report, out = args.get("report", ""), "了解しました。"
                    elif name in sessions:
                        res = await sessions[name].call_tool(name, args)
                        texts = []
                        for x in res.content:
                            if getattr(x, "type", "") == "image":
                                images.append(f"data:{x.mimeType if hasattr(x, 'mimeType') else x.mime_type};base64,{x.data}")
                            elif hasattr(x, "text"):
                                texts.append(x.text)
                        out = "\n".join(texts)
                        if getattr(res, "is_error", getattr(res, "isError", False)):
                            out = "エラー: " + out
                        elif any(getattr(x, "type", "") == "image" for x in res.content):
                            out += "\n(この道具が返した画像を、次のメッセージで渡します)"
                    else:
                        out, imgs = local_tool(workdir, name, args)
                        images += imgs
                except Exception as e:  # 道具のエラーはモデルに返して、自分で直させる
                    out = f"エラー: {type(e).__name__}: {e}"
                if len(out) > 12000:
                    out = out[:12000] + "\n…(長いので省略)"
                rec("tool", turn=turn, name=name, args=c["function"].get("arguments"), result=out, images=len(images))
                print(f"    -> {name}: {out[:200].replace(chr(10), ' / ')}", flush=True)
                messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
            if images:
                messages.append({"role": "user", "content": [{"type": "text", "text": "道具の画像です。"}] +
                                 [{"type": "image_url", "image_url": {"url": u}} for u in images]})
            if report is not None:
                rec("finish", turn=turn, report=report, seconds=round(time.time() - t_start))
                print("FINISH:", report, flush=True)
                break
        else:
            rec("max_turns")
            print("max turns に達しました", flush=True)


if __name__ == "__main__":
    asyncio.run(main())

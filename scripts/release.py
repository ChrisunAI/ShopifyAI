#!/usr/bin/env python3
"""Package the employee workspace and optionally test recognition using Codex."""
import argparse
import json
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PROJECT_NAME = "ShopifyAI建站助手"
EXPECTED = {f"sf-{name}" for name in ("guide", "check", "setup", "brand", "goods", "design", "pages", "qa", "gmc", "appeal")}


def sources():
    for name in ("AGENTS.md", "README.md", "VERSION", ".gitignore"):
        yield ROOT / name
    for folder, extensions in {
        ".agents/skills": {".md", ".yaml"}, "shared": {".py"}, "scripts": {".py", ".mjs", ".cjs", ".ps1", ".sh"},
        "templates": {".liquid", ".css", ".json"}, "docs": {".md"}, "tests": {".py"},
    }.items():
        for item in sorted((ROOT / folder).rglob("*")):
            if item.suffix in extensions and item.is_file() and not item.is_symlink():
                yield item


def make_zip(version):
    output = ROOT / "output" / "releases" / f"{PROJECT_NAME}-v{version}.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as package:
        for source in sources():
            package.write(source, f"{PROJECT_NAME}/{source.relative_to(ROOT)}")
    return output


def verify_cwd(cwd):
    codex_bin = shutil.which("codex") or "codex"
    with subprocess.Popen([codex_bin, "app-server", "--stdio"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, encoding="utf-8", errors="replace", cwd=cwd) as server:
        inbox = queue.Queue()

        def read_responses():
            for line in server.stdout:
                try:
                    inbox.put(json.loads(line))
                except json.JSONDecodeError:
                    continue
            inbox.put(None)

        Thread(target=read_responses, daemon=True).start()

        def request(value):
            server.stdin.write(json.dumps({"jsonrpc": "2.0", **value}) + "\n")
            server.stdin.flush()
            if "id" in value:
                while True:
                    try:
                        response = inbox.get(timeout=15)
                    except queue.Empty as error:
                        raise RuntimeError("Codex app-server 在技能发现测试中超时") from error
                    if response is None:
                        raise RuntimeError("Codex app-server did not return a response")
                    if response.get("id") == value["id"]:
                        if "error" in response:
                            raise RuntimeError(response["error"])
                        return response["result"]

        try:
            request({"id": 1, "method": "initialize", "params": {"clientInfo": {
                "name": "shopify-factory-install-check", "title": None, "version": (ROOT / "VERSION").read_text(encoding="utf-8").strip()}, "capabilities": {"experimentalApi": False}}})
            request({"method": "initialized"})
            response = request({"id": 2, "method": "skills/list", "params": {"cwds": [str(cwd)], "forceReload": True}})
            skills = {skill["name"]: skill for entry in response["data"] for skill in entry["skills"]
                      if (cwd / ".agents/skills").resolve() in Path(skill["path"]).resolve().parents
                      and skill.get("enabled", True)}
            errors = [error for entry in response["data"] for error in entry["errors"]
                      if str(cwd) in str(error.get("path", ""))]
            if skills.keys() != EXPECTED or errors:
                raise RuntimeError(f"工程 Skill 发现结果不完整：{sorted(skills)}；{errors}")
            interface = skills["sf-guide"].get("interface") or {}
            if interface.get("displayName") != PROJECT_NAME:
                raise RuntimeError(f"员工入口显示名称异常：{interface.get('displayName')!r}")
            return sorted(skills)
        finally:
            server.terminate()


def main():
    flag = argparse.ArgumentParser()
    flag.add_argument("--verify-codex", action="store_true")
    config = flag.parse_args()
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("VERSION 应是 x.y.z")
    archive = make_zip(version)
    with tempfile.TemporaryDirectory(prefix="sf-release-") as temp:
        with ZipFile(archive) as package:
            package.extractall(temp)
        installed = Path(temp) / PROJECT_NAME
        discovered = {item.parent.name for item in (installed / ".agents/skills").glob("*/SKILL.md")}
        if discovered != EXPECTED or (installed / "stores-private").exists():
            raise ValueError(f"版本包中的 Skill 或私有目录异常：{sorted(discovered)}")
        result = subprocess.check_output(
            [sys.executable, "scripts/factory.py", "menu"],
            cwd=installed,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        print(result.strip())
        if config.verify_codex:
            print("Codex 实际发现：", ", ".join(verify_cwd(installed)))
    print(archive)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()

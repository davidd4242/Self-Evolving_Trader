"""Backend adapter for the locally authenticated Codex CLI."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path


def run(system: str, user: str, *, model: str, reasoning_effort: str,
        timeout: int = 240) -> str:
    """Run one read-only Codex CLI turn and return its final answer."""
    if reasoning_effort not in {"low", "medium", "high"}:
        raise ValueError("Codex 推理强度必须是 low、medium 或 high")
    prompt = ("你是交易模拟程序的模型后端。严格遵守以下系统规则。\n\n"
              f"系统规则：\n{system}\n\n用户任务：\n{user}\n\n"
              "只返回任务要求的最终内容，不要解释你执行了什么命令。")
    executable = os.environ.get("CODEX_CLI_BIN", "codex")
    with tempfile.TemporaryDirectory(prefix="self-evolving-codex-") as tmp:
        output = Path(tmp) / "last-message.txt"
        args = [executable, "exec", "--ephemeral", "--skip-git-repo-check",
                "--sandbox", "read-only", "--color", "never", "--model", model,
                "-c", f"model_reasoning_effort={reasoning_effort}",
                "-o", str(output), "-"]
        result = subprocess.run(args, input=prompt, text=True, cwd=tmp,
                                capture_output=True, timeout=timeout,
                                check=False)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "Codex CLI 执行失败").strip()
            raise RuntimeError(f"Codex CLI 执行失败：{detail[-500:]}")
        try:
            text = output.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError("Codex CLI 没有返回最终内容") from exc
        if not text:
            raise RuntimeError("Codex CLI 返回空内容")
        return text

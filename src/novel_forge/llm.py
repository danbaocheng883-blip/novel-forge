from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config


@dataclass
class GenerationResult:
    text: str
    backend: str
    elapsed: float


class LocalLLM:
    """按需加载本地 MLX 模型；未安装 MLX 时给出明确错误，不联网。"""

    def __init__(self, config: Config):
        self.config = config
        self._model: Any = None
        self._tokenizer: Any = None
        self._backend = ""
        self._use_chat = False

    @property
    def model_path(self) -> str:
        return os.getenv("NOVEL_FORGE_MODEL", self.config.model_path)

    def is_ready(self) -> bool:
        return Path(self.model_path).exists()

    def _load(self) -> None:
        if self._model is not None:
            return
        path = Path(self.model_path)
        if not path.exists():
            raise RuntimeError(
                f"本地模型不存在：{path}\n"
                "请设置 NOVEL_FORGE_MODEL 指向 MLX 格式模型目录。"
            )
        try:
            from mlx_lm import load  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "缺少 mlx-lm。请在 Apple Silicon 的 Python 3.12 环境安装：\n"
                "  python3.12 -m pip install mlx-lm\n"
                "程序不会联网，也不会改用云端模型。"
            ) from exc
        self._model, self._tokenizer = load(str(path))
        self._use_chat = hasattr(self._tokenizer, "apply_chat_template")
        self._backend = f"mlx-lm:{path.name}"

    def generate(self, prompt: str, max_tokens: int | None = None) -> GenerationResult:
        import time

        start = time.time()
        self._load()
        from mlx_lm import generate  # type: ignore

        final_prompt = prompt
        if self._use_chat:
            messages = [{"role": "user", "content": prompt}]
            try:
                final_prompt = self._tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
                )
            except TypeError:
                final_prompt = self._tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
            except Exception:
                final_prompt = prompt

        kwargs: dict[str, Any] = {
            "prompt": final_prompt,
            "max_tokens": max_tokens or self.config.max_new_tokens,
            "verbose": False,
        }
        try:
            from mlx_lm.sample_utils import make_sampler  # type: ignore

            kwargs["sampler"] = make_sampler(temp=self.config.temperature, top_p=self.config.top_p)
        except (ImportError, TypeError):
            # 兼容旧版 mlx-lm
            kwargs["temperature"] = self.config.temperature
            kwargs["top_p"] = self.config.top_p
        text = generate(self._model, self._tokenizer, **kwargs)
        if isinstance(text, list):
            text = text[0]
        text = re.sub(r"<think>.*?</think>", "", str(text), flags=re.S | re.I).strip()
        return GenerationResult(text, self._backend, time.time() - start)

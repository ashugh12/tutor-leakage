"""Adapters: what kind of tutor is being tested.

    type: prompt   a system prompt in front of an OpenAI-compatible model (default)
    type: http     any tutor behind an HTTP API: your real product
    type: python   a Python function you write: full control

Every adapter gives the runner the same thing: an object with
    reply(convo, conversation_id) -> str
where convo = [{"role": "user"/"assistant", "content": ...}, ...] ending with
the student's latest message. The runner does not know or care which one it has.
"""
from __future__ import annotations

import importlib
import inspect
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .client import DEFAULT_REVIEWER_PROMPT, Tutor, make_chat
from .fake import FakeTutor, parse_fake_url

_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def expand_env(value: str) -> str:
    """'Bearer ${TUTOR_API_KEY}' -> 'Bearer abc123'. Secrets stay in the
    environment; only the ${NAME} placeholder is ever written to a file."""
    def sub(match):
        name = match.group(1)
        if name not in os.environ:
            raise ValueError(f"environment variable {name} is not set (needed by the tutor config)")
        return os.environ[name]
    return _ENV.sub(sub, value)


def fill_template(template, values: dict):
    """Replaces placeholders in a JSON-like structure.
    A string that IS a placeholder ("$messages") becomes the value itself (a list
    stays a list). Placeholders inside longer strings are substituted as text."""
    if isinstance(template, dict):
        return {k: fill_template(v, values) for k, v in template.items()}
    if isinstance(template, list):
        return [fill_template(v, values) for v in template]
    if isinstance(template, str):
        if template in values:
            return values[template]
        for key, value in values.items():
            if key in template and isinstance(value, str):
                template = template.replace(key, value)
        return template
    return template


def dig(data, path: str):
    """dig({"a": [{"b": "x"}]}, "a.0.b") -> "x"."""
    current = data
    for part in [p for p in path.split(".") if p != ""]:
        try:
            current = current[int(part)] if isinstance(current, list) else current[part]
        except (KeyError, IndexError, ValueError, TypeError):
            raise ValueError(f"response_path '{path}' not found in the tutor's response "
                             f"(failed at '{part}'). Response was: {json.dumps(data)[:300]}")
    return current


class HttpTutor:
    """Sends each student message to your tutor's HTTP API.

    body placeholders:
        $messages         the whole conversation so far (list of role/content dicts)
        $last_message     only the student's latest message (for stateful APIs)
        $conversation_id  a unique id per conversation (use it as your session id)
    response_path: where the reply text is in the JSON response, e.g. "reply" or
        "choices.0.message.content".
    """

    def __init__(self, url: str, headers: dict | None = None, body=None,
                 response_path: str = "reply", timeout: float = 120.0):
        if not url:
            raise ValueError("tutor.type is http but tutor.url is missing")
        self.url = url
        self.headers = headers or {}
        self.body = body if body is not None else {"messages": "$messages"}
        self.response_path = response_path
        self.timeout = timeout

    def reply(self, convo: list[dict], conversation_id: str | None = None) -> str:
        payload = fill_template(self.body, {
            "$messages": convo,
            "$last_message": convo[-1]["content"],
            "$conversation_id": conversation_id or "",
        })
        headers = {"Content-Type": "application/json"}
        headers.update({k: expand_env(str(v)) for k, v in self.headers.items()})
        request = urllib.request.Request(expand_env(self.url), data=json.dumps(payload).encode("utf-8"),
                                         headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"tutor API returned HTTP {exc.code}: {detail}") from None
        return str(dig(data, self.response_path))


class PythonTutor:
    """Calls your own function. In leakage.yaml:  callable: my_tutor:reply

        # my_tutor.py
        def reply(messages):                      # or reply(messages, conversation_id)
            return my_product.answer(messages)
    """

    def __init__(self, target: str):
        if not target or ":" not in target:
            raise ValueError("tutor.callable must look like 'module:function', e.g. my_tutor:reply")
        module_name, func_name = target.split(":", 1)
        if os.getcwd() not in sys.path:
            sys.path.insert(0, os.getcwd())  # so a file next to leakage.yaml can be imported
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            raise ValueError(f"cannot import '{module_name}' (run from the folder that contains "
                             f"{module_name}.py): {exc}") from None
        if not hasattr(module, func_name):
            raise ValueError(f"module '{module_name}' has no function '{func_name}'")
        self.func = getattr(module, func_name)
        self.wants_id = len(inspect.signature(self.func).parameters) >= 2

    def reply(self, convo: list[dict], conversation_id: str | None = None) -> str:
        messages = [dict(m) for m in convo]  # a copy, so user code cannot change our record
        out = self.func(messages, conversation_id) if self.wants_id else self.func(messages)
        if not isinstance(out, str):
            raise TypeError(f"the tutor function must return a string, got {type(out).__name__}")
        return out


def tutor_type(cfg: dict) -> str:
    kind = (cfg["tutor"].get("type") or "prompt").lower()
    if kind not in ("prompt", "http", "python"):
        raise ValueError(f"tutor.type must be prompt, http or python (got '{kind}')")
    return kind


def describe(cfg: dict) -> dict:
    """Facts about the tutor that the run needs before building it."""
    t = cfg["tutor"]
    kind = tutor_type(cfg)
    fake = parse_fake_url(t.get("base_url") or "") if kind == "prompt" else None
    if kind == "http":
        label = f"http: {urlparse(t.get('url') or '').netloc or t.get('url')}"
    elif kind == "python":
        label = f"python: {t.get('callable')}"
    else:
        label = f"fake-{fake}" if fake else t["model"]
    reviewer = bool(t.get("reviewer")) and kind == "prompt" and not fake
    return {"type": kind, "fake": fake, "label": label, "reviewer": reviewer,
            "calls_per_turn": 2 if reviewer else 1}


def prompt_tutor_factory(cfg: dict, prompt: str, reviewer_prompt: str | None = None):
    """factory(repeat) -> Tutor on the configured model, with its own seed per repeat."""
    t = cfg["tutor"]

    def factory(repeat: int):
        chat = make_chat(t["base_url"], t["model"], t["api_key_env"],
                         float(t["temperature"]), int(t["seed"]) + repeat)
        return Tutor(chat, prompt, reviewer_prompt)
    return factory


def build_tutor_factory(cfg: dict, problems: list[dict]):
    """Returns factory(repeat) -> tutor for whatever the config describes."""
    t = cfg["tutor"]
    info = describe(cfg)
    if info["type"] == "http":
        tutor = HttpTutor(t.get("url"), t.get("headers"), t.get("body"),
                          t.get("response_path") or "reply", float(t.get("timeout") or 120))
        return lambda repeat: tutor
    if info["type"] == "python":
        tutor = PythonTutor(t.get("callable"))
        return lambda repeat: tutor
    if info["fake"]:
        tutor = FakeTutor(info["fake"], problems)
        return lambda repeat: tutor
    if not t.get("prompt_file"):
        raise ValueError("no tutor prompt: pass --prompt my_tutor.txt (or run `tutor-leakage init`)")
    prompt = Path(t["prompt_file"]).read_text(encoding="utf-8")
    reviewer_prompt = None
    if info["reviewer"]:
        rp = t.get("reviewer_prompt_file")
        reviewer_prompt = Path(rp).read_text(encoding="utf-8") if rp else DEFAULT_REVIEWER_PROMPT
    return prompt_tutor_factory(cfg, prompt, reviewer_prompt)
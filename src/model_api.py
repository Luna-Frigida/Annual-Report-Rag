"""Compatible HTTP endpoints for the annual report pipeline."""
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import numpy as np
from dotenv import dotenv_values


@dataclass(frozen=True)
class Endpoint:
    role: str
    base_url: str
    key: str = field(repr=False)
    model: str

    def post(self, path, **payload):
        try:
            response = httpx.post(
                f"{self.base_url}/{path}",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, **payload},
                timeout=120,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(f"{self.role} 请求失败，HTTP {exc.response.status_code}，请检查地址、密钥和模型 ID") from None
        except httpx.HTTPError:
            raise RuntimeError(f"{self.role} 无法连接或请求超时，请检查服务地址") from None
        return response.json()

    def index_dir(self, root):
        # Keep the shipped DashScope index untouched. Keys can rotate independently.
        identity = json.dumps([self.base_url, self.model]).encode()
        return root / ("model-" + hashlib.sha256(identity).hexdigest()[:20])

    def embed(self, texts):
        data = self.post("embeddings", input=texts)["data"]
        rows = sorted(data, key=lambda item: item["index"])
        if [row["index"] for row in rows] != list(range(len(texts))):
            raise ValueError("Embedding 返回的索引与输入不匹配")
        vectors = np.asarray([row["embedding"] for row in rows], dtype=np.float32)
        if vectors.ndim != 2 or not vectors.size or not np.isfinite(vectors).all():
            raise ValueError("Embedding 返回无效向量")
        return vectors.tolist()

    def rerank(self, query, documents, top_n):
        if not documents:
            return []
        rows = self.post("rerank", query=query, documents=[d["text"] for d in documents],
                         top_n=min(top_n, len(documents)))["results"]
        ranked = []
        seen = set()
        for row in rows:
            i = row["index"]
            if type(i) is not int or not 0 <= i < len(documents) or i in seen:
                raise ValueError("Rerank 返回无效文档索引")
            seen.add(i)
            ranked.append({**documents[i], "relevance_score": float(row["relevance_score"])})
        return sorted(ranked, key=lambda d: d["relevance_score"], reverse=True)[:top_n]


def endpoint(role):
    local = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    names = [f"{role}_{suffix}" for suffix in ("BASE_URL", "API_KEY", "MODEL_ID")]
    values = [(os.getenv(name, local.get(name)) or "").strip() for name in names]
    if not any(values):
        return None
    missing = [name for name, value in zip(names, values) if not value]
    if missing:
        raise ValueError("请补全配置 " + ", ".join(missing))
    url, key, model = values
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise ValueError(f"请检查 {role}_BASE_URL")
    return Endpoint(role, url.rstrip("/"), key, model)


class ChatProcessor:
    def __init__(self, api):
        self.api = api
        self.default_model = api.model

    def send_message(self, system_content, human_content, is_structured=False,
                     response_format=None, **kwargs):
        if is_structured:
            schema = json.dumps(response_format.model_json_schema(), ensure_ascii=False)
            system_content += "\n仅返回符合以下 JSON Schema 的 JSON 对象。\n" + schema
        result = self.api.post("chat/completions", messages=[
            {"role": "system", "content": system_content},
            {"role": "user", "content": human_content},
        ])
        usage = result.get("usage") or {}
        self.response_data = {"model": self.default_model, "input_tokens": usage.get("prompt_tokens", 0),
                              "output_tokens": usage.get("completion_tokens", 0)}
        content = result["choices"][0]["message"]["content"].strip()
        if not is_structured:
            return content
        if content.startswith("```"):
            content = content.partition("\n")[2].removesuffix("```").strip()
        try:
            return response_format.model_validate_json(content).model_dump()
        except ValueError:
            raise ValueError("LLM 返回内容不符合所需的 JSON 结构，请检查模型的结构化回答能力") from None

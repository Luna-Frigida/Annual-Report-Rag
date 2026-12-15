import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from src.model_api import endpoint
from src.pipeline import Pipeline, max_config


class ModelTests(unittest.TestCase):
    def setUp(self):
        config = {}
        for role in ("LLM", "EMBEDDING", "RERANK"):
            config.update({
                role + "_BASE_URL": f"https://{role.lower()}.example/v1/",
                role + "_API_KEY": role + "-test",
                role + "_MODEL_ID": role + "-model",
            })
        self.enterContext(patch.dict(os.environ, config))
        self.calls = []
        self.enterContext(patch("src.model_api.httpx.post", side_effect=self.respond))

    def respond(self, url, headers, json, timeout):
        role = url.split("//")[1].split(".")[0].upper()
        self.assertEqual(headers["Authorization"], "Bearer " + role + "-test")
        self.assertEqual(json["model"], os.environ[role + "_MODEL_ID"])
        self.calls.append(url)
        if role == "EMBEDDING":
            data = {"data": [{"index": i, "embedding": [1 - i, i]}
                             for i in reversed(range(len(json["input"])))]}
        elif role == "RERANK":
            self.assertEqual(json["documents"], ["甲", "乙"])
            data = {"results": [{"index": 1, "relevance_score": 0.9}]}
        else:
            self.assertIn("乙", json["messages"][1]["content"])
            data = {"choices": [{"message": {"content": self.answer}}]}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    def test_pipeline(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "subset.csv").write_text("sha1,company_name\na,中芯国际\n")
        pipeline = Pipeline(root, run_config=max_config)
        docs = pipeline.paths.documents_dir
        docs.mkdir(parents=True)
        report = {"metainfo": {"company_name": "中芯国际", "sha1": "a"},
                  "content": {"chunks": [{"text": "甲", "lines": [1, 2]},
                                         {"text": "乙", "lines": [3, 4]}]}}
        (docs / "a.json").write_text(json.dumps(report))
        self.answer = json.dumps(dict(step_by_step_analysis="", reasoning_summary="",
                                      relevant_pages=[3], final_answer="乙"))
        pipeline.create_vector_dbs()
        result = pipeline.answer_single_question("中芯国际主营业务？")
        self.assertEqual(result["final_answer"], "乙")
        self.assertEqual(result["relevant_lines"], [[3, 4]])
        self.assertEqual(self.calls, [
            "https://embedding.example/v1/embeddings",
            "https://embedding.example/v1/embeddings",
            "https://rerank.example/v1/rerank",
            "https://llm.example/v1/chat/completions",
        ])
        os.environ["EMBEDDING_MODEL_ID"] = "other"
        with self.assertRaisesRegex(ValueError, "建库"):
            pipeline.answer_single_question("中芯国际主营业务？")
        self.assertEqual(len(self.calls), 4)
        pipeline.create_vector_dbs()
        os.environ["LLM_MODEL_ID"] = "new-chat"
        for suffix in ("BASE_URL", "API_KEY", "MODEL_ID"):
            os.environ["RERANK_" + suffix] = ""
        pipeline.answer_single_question("中芯国际主营业务？")
        self.assertEqual(len(self.calls), 7)

    def test_partial_config(self):
        os.environ["LLM_API_KEY"] = ""
        with self.assertRaisesRegex(ValueError, "LLM_API_KEY"):
            endpoint("LLM")

    def test_bad_index(self):
        with self.assertRaisesRegex(ValueError, "无效文档索引"):
            with patch.object(httpx, "post", return_value=httpx.Response(
                    200, json={"results": [{"index": -1}]}, request=httpx.Request("POST", "https://example.org"))):
                endpoint("RERANK").rerank("问题", [{"text": "甲"}], 1)

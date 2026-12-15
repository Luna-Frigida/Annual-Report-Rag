import os
import json
import pickle
from typing import List
from pathlib import Path
from tqdm import tqdm
from tempfile import NamedTemporaryFile

from dotenv import load_dotenv
from src.model_api import endpoint
from rank_bm25 import BM25Okapi
import faiss
import numpy as np
import dashscope
from dashscope import TextEmbedding

# BM25Ingestor：BM25索引构建与保存工具
class BM25Ingestor:
    def __init__(self):
        pass

    def create_bm25_index(self, chunks: List[str]) -> BM25Okapi:
        """从文本块列表创建BM25索引"""
        tokenized_chunks = [chunk.split() for chunk in chunks]
        return BM25Okapi(tokenized_chunks)
    
    def process_reports(self, all_reports_dir: Path, output_dir: Path):
        """
        批量处理所有报告，生成并保存BM25索引。
        参数：
            all_reports_dir (Path): 存放JSON报告的目录
            output_dir (Path): 保存BM25索引的目录
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        all_report_paths = list(all_reports_dir.glob("*.json"))

        for report_path in tqdm(all_report_paths, desc="Processing reports for BM25"):
            # 加载报告
            with open(report_path, 'r', encoding='utf-8') as f:
                report_data = json.load(f)
                
            # 提取文本块并创建BM25索引
            text_chunks = [chunk['text'] for chunk in report_data['content']['chunks']]
            bm25_index = self.create_bm25_index(text_chunks)
            
            # 保存BM25索引，文件名用sha1_name
            sha1_name = report_data["metainfo"]["sha1"]
            output_file = output_dir / f"{sha1_name}.pkl"
            with open(output_file, 'wb') as f:
                pickle.dump(bm25_index, f)
                
        print(f"Processed {len(all_report_paths)} reports")

# VectorDBIngestor：向量库构建与保存工具
class VectorDBIngestor:
    def __init__(self):
        self.api = endpoint("EMBEDDING")
        if not self.api:
            load_dotenv()
            dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")

    def _get_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("分块为空，请检查年报分块数据")
        embeddings = []
        for start in range(0, len(texts), 10):
            batch = texts[start:start + 10]
            if self.api:
                embeddings.extend(self.api.embed(batch))
            else:
                response = TextEmbedding.call(model="text-embedding-v1", input=batch)
                if not response.output or len(response.output["embeddings"]) != len(batch):
                    raise RuntimeError("DashScope 向量生成失败，请检查密钥和输入")
                embeddings.extend(row["embedding"] for row in response.output["embeddings"])
        return embeddings

    def _create_vector_db(self, embeddings: List[float]):
        # 用faiss构建向量库，采用内积（余弦距离）
        embeddings_array = np.array(embeddings, dtype=np.float32)
        dimension = len(embeddings[0])
        index = faiss.IndexFlatIP(dimension)  # Cosine distance
        index.add(embeddings_array)
        return index
    
    def _process_report(self, report: dict):
        # 针对单份报告，提取文本块并生成向量库
        text_chunks = [chunk['text'] for chunk in report['content']['chunks']]
        # 保持分块和向量一一对应
        max_len = 2048
        text_chunks = [t[:max_len] for t in text_chunks]
        embeddings = self._get_embeddings(text_chunks)
        index = self._create_vector_db(embeddings)
        return index

    def process_reports(self, all_reports_dir: Path, output_dir: Path):
        # 批量处理所有报告，生成并保存faiss向量库
        all_report_paths = list(all_reports_dir.glob("*.json"))
        output_dir.mkdir(parents=True, exist_ok=True)

        if not all_report_paths:
            raise ValueError("未找到分块报告")
        if self.api:
            output_dir = self.api.index_dir(output_dir)
            output_dir.mkdir(parents=True, exist_ok=True)
        for report_path in tqdm(all_report_paths, desc="Processing reports for FAISS"):
            # 加载报告
            with open(report_path, 'r', encoding='utf-8') as f:
                report_data = json.load(f)
            index = self._process_report(report_data)
            # 用 metainfo['sha1'] 作为 faiss 文件名，避免中文和特殊字符
            sha1 = report_data["metainfo"].get("sha1", "")
            if not sha1:
                raise ValueError(f"分块报告 {report_path} 缺少 sha1 字段，无法保存 faiss 文件！")
            faiss_file_path = output_dir / f"{sha1}.faiss"
            with NamedTemporaryFile(dir=output_dir, delete=False) as tmp:
                temp = Path(tmp.name)
            try:
                faiss.write_index(index, str(temp))
                temp.replace(faiss_file_path)
            finally:
                temp.unlink(missing_ok=True)

        print(f"Processed {len(all_report_paths)} reports")
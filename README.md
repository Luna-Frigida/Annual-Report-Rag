# Annual Report RAG · 年报问答

## 切换模型

在仓库根目录安装依赖，首次使用时将 `.env.example` 复制为 `.env`，已有文件请直接编辑。
系统环境变量优先。密钥只放在本地或云环境的安全设置中。

| 配置前缀 | 自动追加路径 | 服务要求 |
| --- | --- | --- |
| LLM | `/chat/completions` | OpenAI 格式，模型能按提示输出 JSON |
| EMBEDDING | `/embeddings` | OpenAI 格式，支持批量文本和带 index 的向量 |
| RERANK | `/rerank` | 接受 query、documents、top_n，返回 results 数组中的 index 和 relevance_score |

每组填写 `_BASE_URL`、`_API_KEY`、`_MODEL_ID`。例如服务地址是
`https://example.com/v1/embeddings`，就填 `EMBEDDING_BASE_URL=https://example.com/v1`。
使用可信的 HTTPS 服务，年报分块、问题或检索结果会发送到对应地址。

```bash
python -m pip install -r requirements.txt
python -m streamlit run app_streamlit.py
```

- 推荐填好 LLM 和 EMBEDDING。RERANK 可整组留空，此时按向量检索顺序回答。
- 修改后重启服务。第一次使用某个 Embedding 地址和模型 ID 时，在侧栏「模型配置」点击「构建向量索引」。会批量调用向量服务，可能收费。完成后可提问「中芯国际2024年主营业务是什么？」。
- 索引按地址和模型 ID 独立保存，切回旧配置可复用。仅换密钥、生成或重排模型无需重建。若同一 ID 背后的模型或年报分块变了，请手动重建。
- 未配置的生成或向量服务沿用原 DashScope 默认设置，需 `DASHSCOPE_API_KEY`。三组全空时保留原有重排逻辑和仓库自带索引。

离线接口测试可运行 `python -m unittest discover -s tests`。

## 原始竞赛项目说明（以下数据集与命令仅供参考）

**Read more about this project:**
- Russian: https://habr.com/ru/articles/893356/
- English: https://abdullin.com/ilya/how-to-build-best-rag/

This repository contains the winning solution for both prize nominations in the RAG Challenge competition. The system achieved state-of-the-art results in answering questions about company annual reports using a combination of:

- Custom PDF parsing with Docling
- Vector search with parent document retrieval
- LLM reranking for improved context relevance
- Structured output prompting with chain-of-thought reasoning
- Query routing for multi-company comparisons

## Test Dataset

The repository includes two datasets:

1. A small test set (in `data/test_set/`) with 5 annual reports and questions
2. The full ERC2 competition dataset (in `data/erc2_set/`) with all competition questions and reports

Each dataset directory contains its own README with specific setup instructions and available files. You can use either dataset to:

- Study example questions, reports, and system outputs
- Run the pipeline from scratch using provided PDFs
- Use pre-processed data to skip directly to specific pipeline stages

See the respective README files for detailed dataset contents and setup instructions:
- `data/test_set/README.md` - For the small test dataset
- `data/erc2_set/README.md` - For the full competition dataset

## Usage

You can run any part of pipeline by uncommenting the method you want to run in `src/pipeline.py` and executing:
```bash
python .\src\pipeline.py
```

You can also run any pipeline stage using `main.py`, but you need to run it from the directory containing your data:
```bash
cd .\data\test_set\
python ..\..\main.py process-questions --config max_nst_o3m
```

### CLI Commands

Get help on available commands:
```bash
python main.py --help
```

Available commands:
- `download-models` - Download required docling models
- `parse-pdfs` - Parse PDF reports with parallel processing options
- `serialize-tables` - Process tables in parsed reports
- `process-reports` - Run the full pipeline on parsed reports
- `process-questions` - Process questions using specified config

Each command has its own options. For example:
```bash
python main.py parse-pdfs --help
# Shows options like --parallel/--sequential, --chunk-size, --max-workers

python main.py process-reports --config ser_tab
# Process reports with serialized tables config
```

## Some configs

- `max_nst_o3m` - Best performing config using OpenAI's o3-mini model
- `ibm_llama70b` - Alternative using IBM's Llama 70B model
- `gemini_thinking` - Full context answering with using enormous context window of Gemini. It is not RAG, actually

Check `pipeline.py` for more configs and detils on them.

## License

MIT
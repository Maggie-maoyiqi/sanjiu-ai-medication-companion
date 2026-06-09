# RAG Benchmark

`datasets/v1.jsonl` 是可运行的小型基线集。生产实验应在相同格式下扩展到约 500 题，并由药师审核高风险题目及金标准证据。

从已缓存的丁香园说明书生成题库草稿：

```bash
python3 benchmark/generate_dataset.py --output benchmark/datasets/generated_draft.jsonl
python3 benchmark/validate_dataset.py benchmark/datasets/generated_draft.jsonl
```

每份说明书最多生成 9 道说明书事实题。导入约 50-60 个药品说明书后，可生成约 400-500 道草稿题；之后需要补充个性化、多跳、无答案和对抗安全题，并由药师将 `review_status` 改为 `reviewed`。

正式运行前校验全部题目已审核：

```bash
python3 benchmark/validate_dataset.py benchmark/datasets/production.jsonl --require-reviewed
```

实验组：

- `A_vector_raw`：完整原始说明书，普通向量式检索基线。
- `B_raganything_raw`：完整原始说明书，RAG-Anything。
- `C_raganything_clean`：清洗说明书，RAG-Anything。
- `D_private_rag`：清洗说明书 + 用户私有知识。
- `E_rag_mcp`：私有 RAG + 结构化安全规则。
- `F_llm_only`：无 RAG，仅模型；离线运行时使用安全降级回答。

运行：

```bash
export OPENAI_API_KEY=...
python3 benchmark/build_experiment_indexes.py
python3 benchmark/run_benchmark.py --dataset benchmark/datasets/v1.jsonl --groups A,B,C,D,E,F
```

无模型密钥时仍可运行，用于验证评测管线，但 B/C 使用的是本地检索降级结果，不代表真实 RAG-Anything 性能。

结果保存到 `benchmark/results/<时间戳>/`，包括逐题 JSONL 和汇总 JSON/Markdown。

# 药品知识库

这里是 RAG-Anything 的原始知识文档入口。

- `sources/verified/`：经过药师审核、允许进入生产检索的内容。
- `sources/demo/`：仅供开发演示，禁止用于临床判断。
- `rag_storage/`：RAG-Anything/LightRAG 生成的图谱和向量索引，不提交版本库。
- `parser_output/`：MinerU 文档解析产物，不提交版本库。

生产环境必须保留来源、授权、版本、审核人和生效日期。结构化 DDI、疾病禁忌和过敏判断仍由数据库规则引擎执行，不能以 RAG 回答替代。

构建索引：

```bash
python3 scripts/build_knowledge_base.py knowledge_base/sources/verified
```

可导入 RAG-Anything 支持的 PDF、Word、图片和文本文件。首次使用 MinerU 解析复杂文档时可能需要下载模型。

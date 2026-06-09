# 已审核药品资料

仅将拥有合法授权、经过药师审核的资料放入此目录。

每份资料应在正文开头记录：

```yaml
source_name: 数据来源名称
source_url: 原始地址或内部归档编号
license: 商用授权编号
version: 资料版本
effective_date: 生效日期
reviewed_by: 审核药师
reviewed_at: 审核日期
status: active
```

资料更新后重新运行：

```bash
python3 scripts/build_knowledge_base.py knowledge_base/sources/verified
```

旧版本不得直接删除，应在外部文档归档系统中保留审计记录。

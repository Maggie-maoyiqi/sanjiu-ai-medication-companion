---
name: medication-companion
description: 查询药品知识、检查用药安全、查看服药计划和确认服药
always: true
---

# 用药伴侣工具

药品知识采用 RAG-Anything 检索；高风险安全结论采用结构化规则。

调用原则：

1. 一般知识问题调用 `medication_knowledge_query`。
2. 用户问两种药能否同服，或准备新增药品时，调用 `medication_safety_check`。
3. 用户询问今天服药安排，调用 `medication_today_schedule`。
4. 只有用户明确说已经服药时，调用 `medication_confirm_taken`。
5. 工具结果不足时明确说资料不足，不得补造医学结论。
6. 收到微信图片时，使用消息中的本地图片路径调用 `recognize_medication_image`。
7. 涉及用户自身药箱与计划的问题调用 `personalized_medication_query`。
8. 用户只提供药名并要求加入药箱时，调用 `propose_medication_plan`；展示自动生成的计划，用户接受后调用 `confirm_recognized_medication`，不得追问规格、批准文号或用法用量。

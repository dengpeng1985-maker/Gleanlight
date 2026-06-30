# conflict-resolution.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：冲突检测 + 状态流转 + 解决方式
> **版本**：v1.0 | 2026-06-26

---

## 1. 冲突定义

同一知识对象存在相互矛盾的陈述（不同来源/不同时间/不同页面）。

## 2. 冲突检测三方式

| 方式 | 说明 |
|---|---|
| 入库查重时 | 新页与现有页语义近似但结论相反 |
| 巡检时 | 批量扫描同域同类页面矛盾 |
| 时间序列 | 新证据推翻旧结论（valid_until/updated）|

## 3. conflict_status 状态流转

```
none → detected → reviewing → resolved
```

严重冲突 → 知识页 status 降 draft（冲突降级）。

## 4. 四种解决方式

| 方式 | 说明 |
|---|---|
| 保留新弃旧 | 旧页归档（reason=superseded）|
| 保留旧弃新 | 新页不入库 |
| 并存标注 | 两页都保留，标注分歧与适用边界 |
| 合并 | 整合为一页（见 wiki-page-refactor.md）|

## 5. 解决留记录

- 冲突解决是关键决策，需用户确认
- 解决过程写 SQLite 日志，conflict_status=resolved

---

> **记忆读写**：读 knowledge向量(检测)；写 YAML(conflict_status)、log_entries；解决需用户确认。

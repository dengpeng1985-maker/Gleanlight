# asset-maintenance.md

> **类别**：maintenance/（维护流程·操作性）
> **职责**：统一附件管理 + 孤儿检测
> **版本**：v1.0 | 2026-06-26

---

## 1. 附件存储结构

```
01-sources/_assets/<YYYY-MM>/<文件名>
```

- 附件只由 sources 产生（S0）
- 命名前缀与对应 Raw 关联

## 2. 各层附件关系

| 层 | 附件关系 |
|---|---|
| sources | 原始附件存 _assets |
| knowledge | **引用不复制**（attachment_ref 指向 sources/_assets）|
| outputs | 一般不含附件 |

## 3. 跨层引用处理

- 知识页引用 sources 附件：用相对路径引用，不复制副本
- 附件不随知识页删除而物理删除（不物理删除原则）

## 4. 孤儿检测（巡检）

```
扫描 _assets → 检查每个附件是否仍被引用
→ 无引用的孤儿附件 → 提示用户（不自动删除）
```

## 5. 关键约束

- 附件物理删除需用户确认（关键操作）
- 删除前确认无任何 knowledge/sources 引用

---

## 记忆读写清单

- 读：knowledge/sources 引用关系（attachment_ref）
- 写：log_entries（孤儿检测结果）；附件物理删除需用户确认
- Harness 管控点：附件不随知识页删除；删除前确认无引用

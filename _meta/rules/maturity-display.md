# maturity-display.md

> **类别**：rules/（核心规则·声明性）
> **职责**：maturity 成熟度的可视化图标/颜色映射
> **版本**：v1.0 | 2026-06-26

---

## 1. maturity 图标映射

| maturity | 图标 | 含义 | 颜色（建议）|
|---|---|---|---|
| `seedling` | 🌱 | 嫩芽（新建/不完整）| 浅绿 |
| `growing` | 🌿 | 成长中 | 绿 |
| `evergreen` | 🌳 | 常青（高质量稳定）| 深绿 |
| `decay` | 🍂 | 衰退（过时）| 橙褐 |

## 2. 呈现方式（当前建设期·方案A）

- maturity 字段已存于知识页 YAML
- Obsidian 通过主题/CSS 片段按 maturity 显示图标/颜色
- 可选 dataview 插件按 maturity 聚合
- **AI 无需额外动作**：maturity 由提纯/巡检维护，可视化是 Obsidian 渲染层

## 3. 阶段4（方案C Web）

- Web 端用进度条/颜色卡片呈现 maturity
- 半成品（growing/seedling）可标注"正在生长"（见 publish-rules.md）

## 4. 一致性

maturity 取值与 quality-rules.md §3 的成熟度推导保持一致（seedling/growing/evergreen/decay）。

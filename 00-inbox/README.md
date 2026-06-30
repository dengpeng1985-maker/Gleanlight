# 00-inbox · 临时收集层

> 数据流向：**inbox(00)** → sources(01) → knowledge(02) → archive(03) / outputs(04)

## 职责

- 待整理的原始素材临时存放区，**不作为知识依据**
- 用户随意丢入：网页保存、PDF、Word/Excel/PPT、图片、音视频、Markdown、TXT、HTML 等
- AI 清洗后移入 `01-sources/`，本目录文件被清理

## 规则

- 无子目录要求、无命名规范（临时区）
- 附件不受保护，清洗后清理
- 滞留 7 天未处理 → 巡检提示
- 本层不参与检索

## 对应规则

- 维护规则：`../_meta/maintenance/raw-maintenance.md`

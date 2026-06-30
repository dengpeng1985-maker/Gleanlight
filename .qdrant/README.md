# .qdrant · 嵌入式向量库（占位）

> 本目录为 Qdrant 嵌入式部署的数据目录占位。实际向量数据由部署脚本初始化后生成。

## 规划的 4 个 Collection

| Collection | 来源 | 向量类型 |
|---|---|---|
| `knowledge_vectors` | 02-knowledge 知识页 | dense(1024) + sparse |
| `sources_vectors` | 01-sources Raw | dense(1024) + sparse |
| `archive_metadata` | 03-archive 仅元数据 | dense(1024) + sparse |
| `tags_vectors` | 标签语义 | dense(1024) |

## 说明

- 嵌入式部署：Qdrant 本地数据目录，无需独立服务进程
- 初始化与 embedding（BGE-M3 dense+sparse）由部署脚本生成
- 向量随知识页/Raw 变更同步更新，失败标记 pending_sync 由巡检补偿

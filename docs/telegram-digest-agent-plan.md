# OpenClaw 知识简报 Agent 方案

## 1. 目标

做一个可配置的 Agent，每天自动完成：

1. 按你关心的领域或话题采集最新信息
2. 对内容做去重、筛选、总结、打标签
3. 生成一份结构化简报
4. 通过 Telegram Bot 发送到指定聊天

## 2. 推荐定位

建议把这个 Agent 设计成一个“日报流水线”，而不是单轮问答 Agent。

原因：

- 你的核心需求是定时、稳定、低维护
- 简报生成更适合批处理和工作流编排
- 后面如果接更多渠道（邮件、飞书、Notion）也更容易扩展

## 3. 核心架构

建议拆成 5 个模块：

### A. Topic 配置层

定义你关心什么。

每个 topic 建议包含：

- `id`
- `name`
- `description`
- `keywords`
- `sources`
- `language`
- `priority`
- `summary_style`

示例：

```json
{
  "id": "ai_agents",
  "name": "AI Agents",
  "description": "关注 AI Agent 产品、框架、创业案例和关键技术变化",
  "keywords": ["AI agents", "agent workflow", "tool use", "multi-agent", "agent startup"],
  "sources": ["rss", "x", "reddit", "hackernews", "github"],
  "language": "zh",
  "priority": 1,
  "summary_style": "founder_brief"
}
```

### B. 采集层 Fetcher

负责从不同来源拉取原始内容。

建议先做这些来源：

1. RSS / 网站
2. Hacker News
3. Reddit
4. GitHub Trending / Release
5. X / Twitter

MVP 阶段建议优先：

- RSS
- Hacker News
- Reddit
- GitHub

因为这四类接入成本更低、稳定性更好。

### C. 处理层 Processor

负责把原始内容变成“能生成简报”的结构化材料。

处理步骤建议：

1. 清洗正文
2. 提取标题、摘要、链接、发布时间、来源
3. 与历史内容去重
4. 按 topic 进行匹配打分
5. 选出高价值内容
6. 生成单条摘要和整体日报

### D. 生成层 Brief Generator

把候选内容整理成一份日报。

建议固定输出结构：

1. 今日总览
2. 最重要的 3-5 条
3. 分主题简报
4. 值得跟进的信号
5. 原始链接列表

### E. 分发层 Delivery

通过 Telegram Bot 发送。

支持两种模式：

1. 纯文本消息
2. 图文分段消息

MVP 建议先用纯文本分段发送，最稳。

## 4. 与 OpenClaw 的集成方式

建议把它作为 OpenClaw 里的一个专用 Agent 或 Workflow：

### 方案 A：作为定时 Agent

OpenClaw 负责：

- 定时触发
- 执行 workflow
- 记录运行日志
- 管理 topic 配置

你的日报 Agent 负责：

- 拉取内容
- 总结内容
- 发送 Telegram

这是最推荐的方案。

### 方案 B：作为一个工具链节点

如果 OpenClaw 本身支持多节点编排，可以拆成：

1. `fetch_news`
2. `rank_items`
3. `summarize_digest`
4. `send_telegram`

优点是更灵活，后期能复用节点。

### 方案 C：外部服务 + OpenClaw 调用

如果 OpenClaw 不适合长流程任务，可以把日报系统做成单独服务：

- OpenClaw 只负责调用 `run_daily_digest`
- 真正逻辑在独立服务中执行

如果你后面想把它产品化，我更推荐这个方向。

## 5. 推荐数据流

```text
Scheduler
  -> Load Topics
  -> Fetch From Sources
  -> Normalize Items
  -> Deduplicate
  -> Score By Topic
  -> LLM Summarize
  -> Build Digest
  -> Send Telegram
  -> Save Run Log / History
```

## 6. 建议的数据结构

至少准备 4 张表或 4 类存储对象：

### `topics`

- topic 基本配置

### `raw_items`

- 原始抓取结果
- 标题
- 链接
- 来源
- 发布时间
- 原始正文

### `processed_items`

- 清洗后的内容
- 去重哈希
- topic 分数
- LLM 摘要
- 标签

### `digest_runs`

- 每次日报执行记录
- 运行时间
- 纳入条数
- 发送状态
- Telegram message id

如果你现在想先快跑，甚至可以先用：

- `SQLite` 存历史
- `JSON/YAML` 存 topic 配置

## 7. 简报内容设计

推荐日报格式：

```text
【AI 创业情报日报 | 2026-03-11】

今日重点
1. ...
2. ...
3. ...

主题 1：AI Agents
- 事件：
- 为什么重要：
- 你该关注什么：
- 链接：

主题 2：Open-source Models
- ...

值得跟进
- 新产品趋势：
- 新融资/创业信号：
- 开源机会：

原始链接
- ...
```

如果你的目标是“帮助创业判断”，我建议每条内容都补一个字段：

- `business_impact`

例如：

- 对创业者意味着什么
- 是需求信号、供给变化、还是竞品动作

这样简报会比普通新闻摘要更有价值。

## 8. LLM 在流程里的职责

不要让 LLM 负责“找新闻”，而是负责“理解和压缩信息”。

推荐职责分工：

### 规则层负责

- 采集
- 时间过滤
- 去重
- 基础排序

### LLM 负责

- 判断和 topic 是否相关
- 输出 2-4 句摘要
- 提炼“为什么重要”
- 生成中文日报

这样成本更可控，也更稳定。

## 9. Telegram 发送建议

用 Telegram Bot API 即可。

你需要：

1. 创建 bot，拿到 `BOT_TOKEN`
2. 获取接收端的 `chat_id`
3. 调用 `sendMessage`

建议注意：

- Telegram 单条消息长度有限，日报太长要分段发送
- 使用 Markdown 或 HTML 格式时要注意转义
- 发送失败时要自动重试

建议实现：

- `send_digest(messages: list[str])`

内部自动切段并顺序发送。

## 10. 调度策略

建议每天固定时间跑一次，比如早上 8:00 或 9:00。

可选增强：

1. 工作日运行
2. 支持多个 digest
3. 支持临时手动触发
4. 支持“只推高优先级 topic”

## 11. 排序和打分建议

每条内容可以做一个综合分数：

`final_score = relevance * 0.5 + freshness * 0.2 + source_weight * 0.1 + engagement * 0.2`

你可以先不用太复杂，但最好保留这些维度：

- 与 topic 的相关度
- 发布时间新鲜度
- 来源质量
- 社区热度

## 12. MVP 版本建议

第一阶段不要追求全网抓取，先做“能稳定每天发出来”。

### MVP 范围

- topic 配置
- RSS / HN / Reddit / GitHub 四类来源
- SQLite 历史去重
- LLM 摘要
- Telegram 推送
- 每天定时执行

### 先不要做

- 复杂 UI
- 太多来源
- 高级个性化推荐
- 多语言复杂翻译链路

## 13. 推荐技术栈

如果你想快速落地，我建议：

- 语言：Python
- 配置：YAML
- 存储：SQLite
- 定时：OpenClaw scheduler 或 cron
- 抓取：`feedparser`、`httpx`
- 清洗：`trafilatura` 或 `readability-lxml`
- LLM：你在 OpenClaw 里现有可调用模型
- Telegram：Bot API

原因是 Python 对抓取、数据处理和定时任务都更顺手。

## 14. 目录建议

```text
fetch_knowlege/
  docs/
    telegram-digest-agent-plan.md
  configs/
    topics.yaml
    sources.yaml
  src/
    app.py
    scheduler.py
    pipelines/
      daily_digest.py
    fetchers/
      rss_fetcher.py
      hn_fetcher.py
      reddit_fetcher.py
      github_fetcher.py
    processors/
      normalize.py
      dedup.py
      scoring.py
      summarizer.py
      digest_builder.py
    deliveries/
      telegram_sender.py
    storage/
      db.py
      repositories.py
  data/
    app.db
  tests/
```

## 15. 最推荐的落地路径

### 第一步

先把主题配置和 Telegram 发送打通。

### 第二步

只接 RSS + GitHub，验证整个链路。

### 第三步

补 HN / Reddit、去重、打分。

### 第四步

再把它正式挂到 OpenClaw 调度里。

## 16. 我对你这个项目的建议

如果你的真实目标是“每天获得创业决策有用的信息”，不要把项目做成通用新闻机器人，建议直接定义成：

`Founder Intelligence Agent`

它每天输出的不是“新闻”，而是：

- 哪些方向在升温
- 哪些产品值得盯
- 哪些开源项目在变强
- 哪些信号会影响你接下来做产品

这样它的价值会高很多，也更适合长期迭代。

## 17. 下一步

如果继续推进，建议立刻做这三件事：

1. 定义 3-5 个核心 topic
2. 选 2-4 个首批信息源
3. 实现一个最小版日报 pipeline

后续就可以直接开始搭项目骨架和第一版代码。

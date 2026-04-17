# Agent Tool Hub 项目文档

| 条目 | 内容 |
|------|------|
| **项目名称** | agent-tool-hub |
| **代码仓库** | 本地项目（私有） |
| **Python 版本** | 3.13+ |
| **核心依赖** | [httpx](https://www.python-httpx.org/)、[Pydantic](https://docs.pydantic.dev/)、[click](https://click.palletsprojects.com/)、[PyYAML](https://pyyaml.org/)、[tqdm](https://tqdm.github.io/) |
| **入口命令** | `agent-tool-hub` 或 `python -m agent_tool_hub` |
| **输出目录** | `output/agent-{type}.json` × 6 |

## 1 项目背景与动机

Claude Code、Codex、Cursor 这一代 AI 编程助手围绕 [Model Context Protocol（MCP）](https://modelcontextprotocol.io/specification/2025-11-25)和 [Claude Code Plugins](https://docs.claude.com/en/docs/claude-code/plugins) 等标准，催生了一个庞大但分散的扩展生态。一个开发者想给自家 Agent 接入数据库、添加自定义 Slash Command、或者下载一份成熟的 Skill 库时，需要在 GitHub awesome 列表、官方仓库、零散的个人仓库之间反复跳转。每种扩展类型还有不同的目录结构约定（Skill 必须有 `SKILL.md`、Plugin 必须有 `.claude-plugin/plugin.json`），靠人工浏览根本无法做到完整覆盖与公平评估。

agent-tool-hub 把这个问题转化成一条可重复执行的数据流水线。它从 [seeds/awesome-seeds.yaml](../seeds/awesome-seeds.yaml) 这份按类型组织的种子清单出发，递归解析 awesome README、抓取仓库 Git Tree、按"目录约定"为每种扩展类型独立识别条目，再统一打分，最终输出 6 份按质量降序排列的 JSON 目录。整条流水线带增量检查点（Incremental Checkpoint），任何一个阶段中途被速率限制打断都能从断点恢复，开发者下次启动只需补跑缺失的部分。

> 📌 **重点**：项目当前形态是**按类型分文件**的目录系统——每种扩展类型一份独立的 `agent-{type}.json`，而不是一个混合大目录。这样消费方（如插件市场、Web 前端）可以只加载自己关心的类型，且每种类型可以独立扩展过滤与打分逻辑。

---

## 2 系统架构总览

agent-tool-hub 采用"共享抓取 + 类型分支"的双层架构。所有需要跨类型共享的网络抓取（仓库元数据、Git Tree、awesome README）只执行一次，结果缓存在 `_shared` 子目录；之后每个类型在自己的命名空间下独立运行识别、过滤、去重、打分流程，互不干扰。一种类型的失败不会拖垮整次运行。

### 2.1 模块依赖关系

```
┌────────────────────────────────────────────────────────────────────────┐
│                          agent_tool_hub.cli                            │
│   build <type> | build-all | stats <type>   (Click subcommands)        │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │
                ┌────────────────▼────────────────┐
                │     agent_tool_hub.pipeline     │
                │     build_types() orchestrator  │
                └──┬───────────┬───────────┬──────┘
                   │           │           │
        ┌──────────▼──┐  ┌─────▼─────┐  ┌──▼──────────┐
        │   content/  │  │identifiers│  │  per-type   │
        │  (shared    │  │/ (rule    │  │  pipeline   │
        │   fetch)    │  │ matchers) │  │  steps      │
        └──────┬──────┘  └─────┬─────┘  └──┬──────────┘
               │               │           │
        ┌──────▼──────┐        │   ┌───────▼────────┐
        │ awesome.py  │        │   │   filter.py    │
        │ repos.py    │        │   │   dedup.py     │
        │ trees.py    │        │   │   scorer.py    │
        │ fetcher.py  │        │   │ frontmatter.py │
        │ frontmatter │        │   └────────────────┘
        └──────┬──────┘        │
               │               │
        ┌──────▼───────────────▼──────┐
        │   github_client.py          │
        │ (rate-limited async client) │
        └──────────────┬──────────────┘
                       │
              ┌────────▼────────┐
              │   checkpoint.py │
              │  (atomic JSON   │
              │   per phase)    │
              └─────────────────┘
```

### 2.2 模块职责一览

| 模块 | 行数 | 职责 |
|------|-----:|------|
| `cli.py` | 211 | Click 子命令：`build`、`build-all`、`stats`、`--enrich-descriptions` 开关 |
| `pipeline.py` | 388 | 共享抓取 + 每种类型 5 阶段流水线编排 |
| `content/awesome.py` | 145 | awesome README 抓取与 GitHub 链接提取 |
| `content/repos.py` | 138 | 仓库元数据并发抓取 |
| `content/trees.py` | 55 | Git Tree（递归）抓取 |
| `content/fetcher.py` | 131 | 共享缓存编排器（`SharedCache`） |
| `content/frontmatter.py` | 165 | 可选的 YAML/JSON 元数据增强 |
| `identifiers/skill.py` | 35 | `<path>/SKILL.md` 模式匹配 |
| `identifiers/subagent.py` | 34 | `agents/<name>.md` 模式匹配 |
| `identifiers/command.py` | 39 | `commands/<name>.md` 模式匹配 |
| `identifiers/plugin.py` | 170 | 三路径插件识别（manifest / marketplace / 仓库级） |
| `identifiers/hook.py` | 26 | 仓库级 hook 关键词识别 |
| `identifiers/mcp_server.py` | 20 | 仓库级 + 子路径 MCP Server 识别 |
| `filter.py` | 63 | 黑名单 / 星标阈值 / 测试夹具路径过滤 |
| `dedup.py` | 52 | `(repo, path)` 仓库内 + 跨仓库去重 |
| `scorer.py` | 94 | 5 维度质量评分 |
| `github_client.py` | 282 | 异步客户端、双速率限制池、指数退避重试 |
| `checkpoint.py` | – | 原子写入 + 部分检查点 |
| `models.py` | 78 | Pydantic 数据模型（`AgentExtensionItem`、`RepoMetadata`、`CatalogOutput`） |
| `seeds.py` | 88 | YAML 种子清单加载与去重 |
| `config.py` | 126 | 评分权重、阈值、路径常量 |

---

## 3 七种扩展类型

`AgentExtensionType` 是流水线的一等公民——每种类型有自己的识别规则、自己的输出文件、自己的检查点目录。理解这七种类型的差异是理解流水线设计的关键。

| 枚举值 | 含义 | 识别约定 | 输出文件 |
|--------|------|---------|---------|
| `SKILL` | Agent 技能包 | 路径形如 `(.+/)?skills?/<name>/SKILL.md` | `agent-skill.json` |
| `SUBAGENT` | 子代理 | `(.+/)?agents?/<name>.md` | `agent-subagent.json` |
| `COMMAND` | 自定义 Slash 命令 | `(.+/)?commands?/<name>.md` | `agent-command.json` |
| `PLUGIN` | Claude Code 插件 | 三种路径：manifest / marketplace / 仓库级 | `agent-plugin.json` |
| `HOOK` | 生命周期钩子 | 仓库级（名称/描述/topic 含 `hook`） | `agent-hook.json` |
| `MCP_SERVER` | MCP 协议服务器 | 仓库级 + `(.+/)?(servers?\|packages?)/<name>` 子路径 | `agent-mcp_server.json` |
| `REPO` | 通用扩展仓库 | 不导出独立目录，仅作为内部回退类型 | （不输出） |

> 💡 **最佳实践**：当一个仓库同时包含多种类型的扩展（例如 `obra/superpowers` 既是 plugin 又含若干 skill），它会在每个相关类型的 catalog 中独立出现。流水线不试图"猜"主类型，而是让每种类型的识别器独立判断。

---

## 4 共享抓取层（content/）

共享抓取层是性能优化的关键。无论用户运行 `build skill` 还是 `build-all`，所有类型用到的"种子仓库 + 它们引用的仓库 + 这些仓库的元数据 + 它们的 Git Tree"都只抓取一次，结果按 ETag 风格的 TTL 缓存在 `.cache/_shared/` 下。

### 4.1 SharedCache 结构

```
SharedCache:
  repos        : dict[str, RepoMetadata]   # owner/repo → 元数据
  trees        : dict[str, list[TreeEntry]] # owner/repo → Git Tree 条目列表
  awesome_md   : dict[str, str]            # owner/repo → README 原始 markdown
  links_by_source:                         # awesome README → 提取出的链接
    dict[str, list[{full_name, subpath}]]
```

抓取顺序固定为四步：先 `load_seeds()` 解析 `awesome-seeds.yaml`，得到每种类型对应的种子仓库；然后 `fetch_awesome_readmes()` 拉取所有 awesome README；接着 `extract_github_links()` 从 README 中提取 `https://github.com/{owner}/{repo}(?:/tree/{branch}/{subpath})?` 形式的链接；最后 `fetch_repo_metadata()` 与 `fetch_trees()` 并发拉取所有候选仓库的元数据与 Git Tree。

### 4.2 链接提取的关键细节

awesome README 中的链接形式高度异质：有的是简单的 `https://github.com/owner/repo`，有的带 `/tree/main/path/to/skills`，还有的混杂着 issues / pulls / sponsors 等非仓库 URL。`content/awesome.py` 的链接提取器使用一个保守的正则配合 `NON_OWNER_SEGMENTS` 与 `NON_REPO_SEGMENTS` 黑名单（`{orgs, sponsors, marketplace, apps, topics, explore, issues, pulls, blob, wiki, ...}`）剔除非仓库链接，并保留 `/tree/<branch>/<path>` 中的 subpath，作为后续识别器的"在仓库中从这里开始找"的提示。

> ⚠️ **注意**：subpath 至关重要。例如 `https://github.com/microsoft/markitdown/tree/main/packages/markitdown-mcp` 这一条链接，应该把 `microsoft/markitdown` 这个仓库的"`packages/markitdown-mcp` 子目录"识别为一个 MCP Server，而不是把整个 `microsoft/markitdown` 仓库当成 MCP Server。subpath 的丢失会导致大量"通用工具仓库被误判为 MCP Server"的假阳性。

---

## 5 类型识别器（identifiers/）

每种类型有一个独立的识别器，输入 `(tree, repo, subpath)`、输出 `list[IdentifiedItem]`。识别器是纯函数，不发起网络请求，只对内存中的 Git Tree 条目做规则匹配——这让识别逻辑既快速又可单元测试。

### 5.1 路径模式匹配

skill / subagent / command 三种类型走相同的路径正则路线，由 `config.py` 中的 `SKILL_PATH_RE`、`SUBAGENT_PATH_RE`、`COMMAND_PATH_RE` 定义。以 skill 为例：

```python
SKILL_PATH_RE = r"^(?:.+/)?skills?/([^/]+)/SKILL\.md$"
```

正则锚定了"路径以 `skill/` 或 `skills/` 开头（可前缀任意目录）、紧跟一个目录名、再紧跟 `SKILL.md`"。匹配成功的目录名既是 `name` 也是 `path_in_repo` 的最后一段。subagent 与 command 的正则形式类似，但目标是 `<name>.md` 文件本身。

`config.py` 还维护了一份 `IDENTIFIER_EXCLUDED_NAMES = {"readme", "agents", "contributing", "license", "changelog", "code_of_conduct"}`，避免把仓库根目录下的 `agents.md` 之类元信息文件当成 subagent。

### 5.2 三路径 plugin 识别

Claude Code 插件比其他类型复杂——一个仓库可能以三种完全不同的方式发布插件，识别器必须三种都覆盖：

| 路径 | 触发条件 | 例子 |
|------|---------|------|
| **A：manifest** | 子目录中存在 `.claude-plugin/plugin.json` | `trailofbits/skills/plugins/codeql/.claude-plugin/plugin.json` |
| **B：marketplace** | 仓库根含 `.claude-plugin/marketplace.json`，其 `plugins[]` 数组列出本仓库内的子插件 | `trailofbits/skills` 通过 `marketplace.json` 一次性声明 38 个插件 |
| **C：仓库级回退** | 仓库根直接是 `.claude-plugin/plugin.json` | `obra/superpowers` 整个仓库就是一个插件 |

路径 B 需要额外抓取 `marketplace.json` 文件正文，因此 `pipeline._fetch_marketplaces()` 会在 plugin 流水线启动前一次性把所有 `marketplace.json` 拉回来缓存。三条路径在 `identify_with_marketplace()` 中合并去重（按 `path_in_repo`），保证一个插件不会被重复列出。

### 5.3 仓库级类型（hook / mcp_server）

hook 与 mcp_server 不强制要求特定的子目录结构——一个名叫 `awesome-claude-hooks` 的仓库整体就是一个 hook 集合。识别器对这两种类型走"仓库级关键词"路线：检查 `repo.name`、`repo.description`、`repo.topics` 是否含 `HOOK_KEYWORDS = ("hook", "hooks")` 等关键词，匹配则把整个仓库作为一个条目（`path_in_repo = None`）。

mcp_server 额外接受子路径粒度——awesome 列表里直接深链到 `microsoft/markitdown/tree/main/packages/markitdown-mcp` 的条目会被识别为该子路径下的 MCP Server，与仓库级条目共存。

---

## 6 流水线全景

每种类型的流水线由 `pipeline._run_type()` 编排，5 个阶段顺序执行，每个阶段写一份独立检查点到 `.cache/{type}/`：

```
01_identified  →  02_filtered  →  03_deduped  →  04_enriched  →  05_scored
                                       │
                          (--enrich-descriptions)
                                       │
                                       ▼
                              03b_frontmatter
```

### 6.1 阶段 01：identification

`_identify_for_type()` 遍历共享缓存中的所有 `(repo, subpath)` 上下文，对每个上下文调用对应类型的识别器。直接列在种子里的仓库会被标记为 `identified_from = "direct"`，从 awesome README 链接里发现的仓库会被标记为它来自的那份 awesome 仓库的 full_name——这条溯源信息会一直保留到最终 JSON。

### 6.2 阶段 02：filter

`filter_items()` 应用三层过滤：黑名单关键词（`BLOCKLISTED_KEYWORDS` 当前为 `dictatorship`、`propaganda` 等明确无关词汇）、最低星标（`MIN_STARS = 3`）、测试夹具路径（`EXCLUDED_PATH_FRAGMENTS = ("tests/fixtures/", "test/fixtures/", "tests/invalid/", "test/invalid/", "__tests__/")`）。第三类过滤是 Round 3 调优的产物——某些上游仓库在自己的 `tests/fixtures/` 下放了"故意写错的"`plugin.json` / `SKILL.md` 用作单元测试，这些不应进入目录。

### 6.3 阶段 03：dedup

`deduplicate()` 走两级流程。第一级按 `(item_type, normalized_name, repo_full_name)` 分组，保留描述最长的副本——对应"同一仓库内同名条目被多次匹配"的情况。第二级按 `(item_type, normalized_name)` 分组，保留星标最高的副本，并把其他副本的 topics 合并到胜出者中。名称归一化会把大小写、连字符、下划线、空格全部抹平，使 `my-skill`、`my_skill`、`MySkill` 视为同一条目。

### 6.4 阶段 03b：frontmatter（可选）

只有传入 `--enrich-descriptions` 时才会执行。`content/frontmatter.py` 的 `enrich_item_descriptions()` 为每个条目按类型抓取它的"主元数据文件"：skill 抓 `<path>/SKILL.md` 的 YAML frontmatter，subagent / command 抓 `<path>.md` 自身的 YAML frontmatter，plugin 抓 `<path>/.claude-plugin/plugin.json`（JSON 而非 YAML）。解析得到的 `name` 与 `description` 直接覆盖原本从仓库描述继承来的字段，让每个条目都有"自己说自己是什么"的精确文本。

> 📌 **重点**：这一阶段把 plugin 描述的"重复率"从近 100%（同一仓库内所有 plugin 共享仓库描述）压到 0%。代价是每个条目多一次 GitHub API 调用——对 6 类合计约 1700 次新增请求，仍稳稳低于 5000 次/小时的核心配额。

### 6.5 阶段 04：enrichment

`_enrich_items()` 给每个条目补充两项跨条目共享的元数据：仓库的 `contributors_count` 与作者的 `author_followers`。这两项数据按"仓库 / 用户"维度去重后并发抓取，结果分别缓存在 `contributors.json` 与 `followers.json`，后续运行时即使条目集合发生变化，已抓过的数据也不会重抓。

### 6.6 阶段 05：scoring

`score_items()` 按 5 个维度计算分数（详见第 7 节），加权合成为 0–100 的 `quality_score`，最后按降序排列写入 `output/agent-{type}.json`。整个写入过程同样是原子的——先写 `.tmp` 再 `rename`，保证消费方不会读到半个文件。

---

## 7 评分系统

评分系统是流水线的"价值变现"环节——它把成千上万条机械识别出的条目转化为一份有优先级的推荐目录。每个条目从 5 个维度独立打分，然后按 `config.SCORING_WEIGHTS` 加权求和。

### 7.1 五维度模型

```
                       ┌──────────────────┐
                       │  quality_score   │
                       │     (0–100)      │
                       └────────┬─────────┘
           ┌──────────┬─────────┼─────────┬──────────┐
           │          │         │         │          │
     ┌─────▼─────┐ ┌──▼───┐  ┌──▼───┐  ┌──▼───────┐ ┌▼───────────┐
     │popularity │ │relev.│  │recen.│  │mainten.  │ │credibility │
     │   25%     │ │ 25%  │  │ 20%  │  │   15%    │ │    15%     │
     └───────────┘ └──────┘  └──────┘  └──────────┘ └────────────┘
```

### 7.2 各维度计算方式

| 维度 | 权重 | 计算方式 | 设计意图 |
|------|----:|---------|---------|
| **popularity** | 25% | `log1p(stars)/log1p(max) × 0.6 + log1p(forks)/log1p(max) × 0.4` | 社区认可度，对数压缩头部 |
| **relevance** | 25% | `type_bonus × 0.5 + desc_quality × 0.3 + topic_richness × 0.2` | 与 Agent 工具的相关程度 |
| **recency** | 20% | `exp(-0.005 × days_since_push)` | 鼓励活跃维护，约 139 天衰减至 50% |
| **maintenance** | 15% | `has_license × 0.5 + log1p(contributors)/log1p(20) × 0.5` | 项目规范性与社区参与度 |
| **credibility** | 15% | `log1p(followers)/log1p(10000)` | 作者声誉，10k 粉丝为饱和值 |

类型相关性奖励（Type Relevance Bonus）按类型差异化基础分：SKILL 0.9 > SUBAGENT 0.85 > MCP_SERVER / PLUGIN 0.8 > COMMAND 0.75 > HOOK 0.7 > REPO 0.5。这个梯度反映了"专门定义的扩展类型比通用仓库更可能对 Agent 开发有价值"的判断，并不试图在同类内排序——同类排序由 popularity / recency 等其他维度负责。

### 7.3 质量分层

`stats` 子命令按分数把条目分为五档，方便快速判断目录的整体质量：

| 层级 | 分数区间 | 含义 |
|------|---------|------|
| Excellent | 90–100 | 顶级工具，社区广泛认可 |
| Good | 75–89 | 高质量，可直接使用 |
| Fair | 60–74 | 中等质量，需要评估后使用 |
| Risky | 40–59 | 质量存疑，谨慎使用 |
| Poor | <40 | 低质量或不活跃 |

> ⚠️ **注意**：`recency` 用指数衰减而非线性衰减，意味着 30 天前更新的项目得分约 0.86，6 个月前更新的项目仅约 0.41。长期不维护的项目会被显著降权，这是有意为之。

---

## 8 GitHub API 客户端

`GitHubClient` 是流水线与 GitHub 之间的隔离层，封装了认证、双速率限制池追踪、重试和并发控制。所有 HTTP 调用都通过 `httpx.AsyncClient` 走异步路径，外部由 `asyncio.Semaphore(25)` 限流。

### 8.1 双速率限制池

[GitHub REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 维护两个独立的配额池：搜索 API（30 次/分钟）与核心 API（5,000 次/小时）。客户端通过响应头 `X-RateLimit-Resource` 区分本次请求所属池，分别追踪各自的剩余配额与重置时间。每次请求前主动检查——搜索池剩余少于 2、核心池剩余少于 50 时主动 sleep 至重置时间。响应式上，429 按 `Retry-After` 休眠，403 + `X-RateLimit-Remaining=0` 同样 sleep。

### 8.2 贡献者计数的优化技巧

`fetch_contributors_count()` 的实现值得一提：它以 `per_page=1` 请求贡献者列表，然后从响应头 `Link` 字段中的 `rel="last"` URL 解析出最后一页的页码——该页码恰好等于贡献者总数。这把"统计 N 个贡献者"从 N/100 次 API 调用压缩到 1 次。同样的技巧可以推广到任何 GitHub 列表型端点。

### 8.3 认证与令牌解析

`resolve_token()` 按优先级解析令牌：先看 `GITHUB_TOKEN` 环境变量，再尝试 `gh auth token`（[GitHub CLI](https://cli.github.com/)），都失败时抛带指导信息的 `RuntimeError`。个人访问令牌（Personal Access Token，PAT）无需任何特殊权限——默认的公开仓库读取权限即可获得 5,000 次/小时配额；如果消费量超过这个上限，[GitHub App 安装令牌](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/rate-limits-for-github-apps)可以提升至 15,000 次/小时。

---

## 9 检查点系统

检查点系统让流水线对中断和速率限制有近乎免疫力。完整一次冷启动可能需要十几分钟到一小时——任何一个阶段被打断都不应该意味着一切要从头来。

### 9.1 完整 vs 部分检查点

```
PipelineCheckpoint:
  ├── save(phase, data)         # 阶段结束写入，is_fresh() 返回 true
  └── save_partial(phase, data) # 阶段中途写入，下次仍会续跑该阶段
```

`save()` 用于阶段最终快照，写入时打上 `complete: true`，下次启动时若该阶段在 TTL 内 `is_fresh()` 返回 true，直接加载。`save_partial()` 用于长阶段的中间快照（比如逐批抓取贡献者计数），打上 `complete: false`，下次启动时仍会重新进入该阶段，但会先 `load_partial()` 拿到已抓过的数据，只补缺。这种"键控部分缓存"的模式让 `_enrich_items()` 与 `enrich_item_descriptions()` 这种"按 ID 一个一个抓"的阶段天然支持断点续跑。

### 9.2 原子写入

所有检查点先写 `.tmp` 文件，再通过 POSIX `rename` 原子操作替换目标文件。即使在写入过程中断电或进程被杀，也只会留下一个未替换的 `.tmp`，目标文件本身不会损坏。流水线启动时 `cleanup_stale_tmp_files()` 会清理这些遗留 `.tmp` 文件。

### 9.3 TTL 过期与失效

检查点有效期由 `--cache-ttl HOURS`（默认 24 小时）控制。超期的检查点 `is_fresh()` 返回 false，触发该阶段重算。`--no-cache` 直接跳过 `is_fresh()` 检查，强制全量重跑。

> ⚠️ **注意**：TTL 仅基于时间戳，不追踪配置或代码变更。修改了 `config.py` 中的过滤规则、评分权重、识别正则后，应该手动删除受影响的 `.cache/{type}/02_filtered.json` 等文件，或者直接 `--no-cache`，否则旧的中间结果会继续被复用。

---

## 10 使用指南

### 10.1 安装

```bash
# Clone the repository
git clone <repo-url>
cd agent-tool-hub

# Install the package along with dev dependencies
pip install -e ".[dev]"
```

### 10.2 GitHub 认证配置

流水线必须能访问 GitHub API。提供令牌有两种方式：

```bash
# Method 1: explicit env var
export GITHUB_TOKEN="ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"

# Method 2: rely on `gh` CLI (auto-detected)
gh auth login
```

### 10.3 运行流水线

```bash
# Build a single type (catalog written to output/agent-skill.json)
agent-tool-hub build skill --stats

# Build all six types in one shared-fetch run
agent-tool-hub build-all --stats

# Same, but also fetch per-item YAML/JSON frontmatter for accurate names/descriptions
agent-tool-hub build-all --enrich-descriptions --stats

# Show quality histogram for a previously built catalog
agent-tool-hub stats subagent

# Force a clean run (ignore all caches)
agent-tool-hub build-all --no-cache

# Verbose debug logging
agent-tool-hub build-all -v
```

### 10.4 CLI 参数一览

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--output-dir DIR` | `output/` | 写出 `agent-{type}.json` 的目录 |
| `--seeds PATH` | `seeds/awesome-seeds.yaml` | 种子清单路径 |
| `--cache-dir DIR` | `.cache/` | 检查点根目录 |
| `--cache-ttl HOURS` | 24 | 检查点有效期 |
| `--no-cache` | off | 忽略所有缓存，强制全量重跑 |
| `--enrich-descriptions` | off | 抓取 SKILL.md / `<path>.md` / `plugin.json` 元数据覆盖描述 |
| `--stats` | off | 输出后打印质量分层直方图 |
| `-v, --verbose` | off | 启用 DEBUG 日志 |

### 10.5 输出格式

每份 `agent-{type}.json` 顶层结构遵循 `CatalogOutput` 模型：

```json
{
  "version": "2026-04-16",
  "item_type": "skill",
  "total": 773,
  "items": [
    {
      "item_id": "tree:anthropics/skills:skills/pdf",
      "item_type": "skill",
      "name": "pdf",
      "description": "Process and analyze PDF files...",
      "author": "anthropics",
      "source_url": "https://github.com/anthropics/skills/tree/main/skills/pdf",
      "repo_full_name": "anthropics/skills",
      "path_in_repo": "skills/pdf",
      "identified_from": "direct",
      "stars": 1500,
      "forks": 120,
      "license": "MIT",
      "language": "Python",
      "updated_at": "2026-04-15T10:23:00Z",
      "topics": ["claude", "skills"],
      "author_followers": 50000,
      "contributors_count": 18,
      "scores": {
        "popularity": 0.82,
        "relevance": 0.92,
        "recency": 0.96,
        "maintenance": 0.74,
        "credibility": 0.85
      },
      "quality_score": 87.3
    }
  ]
}
```

`item_id` 的命名约定为 `{source}:{owner/repo}:{path_or_name}`，`source` 当前固定为 `tree`（识别自 Git Tree 扫描）。

### 10.6 日志系统

每次运行同时输出到控制台（stderr）与日志文件（`logs/agent_tool_hub_YYYYMMDDHHMMSS.log`）。日志文件 UTF-8 编码，含完整时间戳与模块名。`--verbose` 会把每个被过滤掉的条目的原因都打到日志里，便于排查"为什么我熟悉的某个仓库没出现在目录里"。

---

## 11 测试

项目使用 [pytest](https://docs.pytest.org/) 框架，异步测试通过 [pytest-asyncio](https://pytest-asyncio.readthedocs.io/) 支持。当前测试覆盖：每种识别器的路径正则、过滤规则（含测试夹具路径过滤）、两级去重、链接提取、客户端头部、配置常量、检查点原子写入、5 维度评分、Pydantic 模型校验、awesome 解析。

```bash
# Run the full suite
python -m pytest -q

# Filter to one module
python -m pytest tests/test_filter.py -v

# Lint check
ruff check agent_tool_hub/ tests/
```

测试使用 `tmp_path` fixture 实现文件系统隔离，辅助函数（`_make_item()`、`_repo()`）封装常用的测试数据构造，避免每个用例都手写完整 Pydantic 对象。

## Reference

- [Model Context Protocol Specification](https://modelcontextprotocol.io/specification/2025-11-25)
- [Claude Code Plugins Documentation](https://docs.claude.com/en/docs/claude-code/plugins)
- [GitHub REST API Rate Limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [GitHub Apps Rate Limits](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/rate-limits-for-github-apps)
- [Pydantic Documentation](https://docs.pydantic.dev/)
- [httpx Documentation](https://www.python-httpx.org/)
- [Click Documentation](https://click.palletsprojects.com/)
- [PyYAML Documentation](https://pyyaml.org/)

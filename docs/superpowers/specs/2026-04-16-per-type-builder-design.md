# Per-Type Builder — Design Spec

| 条目 | 内容 |
|------|------|
| **日期** | 2026-04-16 |
| **目标** | 重构 agent-tool-hub：按 AgentExtensionType 分别爬取、筛选、去重、增强、打分；每类型一条命令、一个输出文件、一套独立 checkpoint |
| **范围** | 删除旧流水线（pipeline/discovery/filter/classifier）并用新架构替换；保留并复用 `github_client`、`checkpoint`、`dedup`、`scorer`、`models`、`utils` |
| **非目标** | 读取 `SKILL.md` / `agent.md` 文件内容解析 YAML frontmatter；LLM 验证；链接 reachability 主动探活 |

## 1. 背景

当前流水线把 6 种 extension 类型揉在一条输出里，启发式类型推断噪声很大（大型仓库被错分为 skill 或 mcp-server），且以 GitHub 搜索为入口，信号低、API 消耗大。用户要求：

1. 非 repo 类型维护手工 awesome 仓库列表，按类型分别爬取
2. 每类型一条独立命令，输出一个独立 JSON
3. 共享已有模块化能力，保留 checkpoint、报错日志、断点恢复
4. 最少 GitHub API 调用获取最多信息
5. 中间结果按 `.cache/{TYPE}/` 组织
6. 先 commit 再重写，不要历史包袱

## 2. 架构总览

两层结构：共享 fetch 层（awesome README → 链接 → 仓库元数据 → git tree）和类型特定提取层（identifier → filter → dedup → enrich → score → write）。`build all` 时共享层只跑一次，多类型共享结果。

```
cli.py (click subcommands)
    │
    └─► pipeline.build_types(types: list[AgentExtensionType], ...)
           │
           ├─► ContentFetcher (shared)
           │     ├─ load seeds for requested types (union-dedup by repo)
           │     ├─ fetch awesome READMEs               .cache/_shared/awesome_readmes.json
           │     ├─ extract & validate github links     .cache/_shared/awesome_links.json
           │     ├─ fetch repo metadata                 .cache/_shared/repo_metadata.json
           │     ├─ fetch repo trees                    .cache/_shared/repo_trees.json
           │     └─ maintain dead_links quarantine      .cache/_shared/dead_links.json
           │
           └─► for each type:
                 TypeBuilder(type).run(shared_cache)
                     ├─ identify(tree, repo, subpath) → items         .cache/{type}/01_identified.json
                     ├─ filter_items (blocklist, min stars)           .cache/{type}/02_filtered.json
                     ├─ dedup (within-repo + cross-repo)              .cache/{type}/03_deduped.json
                     ├─ enrich (contributors, author followers)       .cache/{type}/04a_contributors.json
                     │                                                 .cache/{type}/04b_followers.json
                     ├─ score (5 dims, reuse scorer)                  .cache/{type}/05_scored.json
                     └─ write CatalogOutput                           output/agent-{type}.json
```

## 3. 文件结构

| 文件 | 状态 | 职责 |
|------|------|------|
| `agent_tool_hub/cli.py` | 改 | `click` 子命令：`build`, `build-all`；共享参数 |
| `agent_tool_hub/pipeline.py` | **重写** | `build_types()` 入口：shared fetch + per-type build |
| `agent_tool_hub/seeds.py` | **新** | 加载 `seeds/awesome-seeds.yaml`，返回 `dict[AgentExtensionType, list[str]]` |
| `agent_tool_hub/content/awesome.py` | **新** | 抓 awesome README、提取 + 验证 GitHub 链接（含深链 subpath） |
| `agent_tool_hub/content/repos.py` | **新** | 批量抓仓库元数据 + dead link quarantine |
| `agent_tool_hub/content/trees.py` | **新** | 批量抓 git tree |
| `agent_tool_hub/identifiers/__init__.py` | **新** | `IDENTIFIERS: dict[AgentExtensionType, Identifier]` 注册表 |
| `agent_tool_hub/identifiers/base.py` | **新** | `Identifier` 协议 + `IdentifiedItem` 数据类 |
| `agent_tool_hub/identifiers/skill.py` | **新** | SKILL 识别器 |
| `agent_tool_hub/identifiers/subagent.py` | **新** | SUBAGENT 识别器 |
| `agent_tool_hub/identifiers/command.py` | **新** | COMMAND 识别器 |
| `agent_tool_hub/identifiers/hook.py` | **新** | HOOK 识别器（仅仓库级） |
| `agent_tool_hub/identifiers/plugin.py` | **新** | PLUGIN 识别器（含 marketplace.json 展开） |
| `agent_tool_hub/identifiers/mcp_server.py` | **新** | MCP_SERVER 识别器（按 seed 链接粒度） |
| `agent_tool_hub/github_client.py` | 小改 | 新增 `fetch_raw_file(full_name, path)` 用于读取 marketplace.json |
| `agent_tool_hub/checkpoint.py` | 保留 | 支持按目录区分，无需改动 |
| `agent_tool_hub/dedup.py` | 保留 | 两级去重逻辑通用 |
| `agent_tool_hub/scorer.py` | 保留 | 5 维度评分通用 |
| `agent_tool_hub/filter.py` | 改 | 提供 `filter_repos(repos)` + `filter_items(items)` 两个函数 |
| `agent_tool_hub/models.py` | 改 | `CatalogOutput` 新增 `item_type` 字段；AgentExtensionItem 新增 `identified_from` 字段 |
| `agent_tool_hub/utils.py` | 保留 | logger 工厂 |
| `agent_tool_hub/config.py` | 改 | 删除旧 `CORE_QUERIES` / `EXTENDED_QUERIES` / `KNOWN_CONTAINER_REPOS` / `CONTAINER_NAME_PATTERNS` / `TREE_SCAN_KEYWORDS` / `MCP_KEYWORDS`；保留评分权重、速率限制、cache 常量 |
| `agent_tool_hub/discovery.py` | **删** | 被 content/ 和 identifiers/ 替代 |
| `agent_tool_hub/classifier.py` | **删** | 启发式分类器被规则 identifier 替代 |
| `seeds/awesome-seeds.yaml` | **新** | 按类型分段的 awesome 仓库列表 |
| `extra-repos.txt` | **删** | 被 seeds 机制替代 |
| `agent-tools.json` | **删** | 旧混合输出 |
| `output/` | **新** | 每类型一个 JSON 文件的输出目录 |
| `tests/test_seeds.py` | **新** | seeds 加载 + 跨类型去重测试 |
| `tests/test_content_awesome.py` | **新** | README 链接提取 + 深链 subpath + 静态校验 |
| `tests/test_identifiers_*.py` | **新** | 每个 identifier 一个测试文件 |
| `tests/test_pipeline.py` | **新** | 集成测试：mock GitHubClient 跑完整单类型流水线 |
| `tests/test_discovery.py` | **删** | 对应旧 discovery 模块 |
| `tests/test_classifier.py` | **删** | 对应旧 classifier 模块 |

## 4. 数据模型

### 4.1 AgentExtensionType（已存在，无需改）

```python
class AgentExtensionType(StrEnum):
    SKILL = "skill"
    SUBAGENT = "subagent"
    COMMAND = "command"
    PLUGIN = "plugin"
    HOOK = "hook"
    REPO = "repo"
```

注：REPO 保留用于 identifier 兜底或未来手动条目；本次重构的主要产物是前五类。

### 4.2 RepoMetadata（新增，替代旧的 repo dict）

```python
class RepoMetadata(BaseModel):
    full_name: str = Field(description="owner/repo")
    name: str = Field(description="Repo name")
    owner: str = Field(description="Owner login")
    description: str = Field(description="Repo description, '' if None upstream")
    stars: int
    forks: int
    license: str | None
    language: str | None
    topics: list[str] = Field(default_factory=list)
    updated_at: str | None
    created_at: str | None
    html_url: str
    default_branch: str = Field(default="main", description="Branch name for source_url construction")
```

### 4.3 AgentExtensionItem（改：新增 identified_from）

```python
class AgentExtensionItem(BaseModel):
    item_id: str
    item_type: AgentExtensionType
    name: str
    description: str
    author: str
    source_url: str
    repo_full_name: str
    path_in_repo: str | None = None
    identified_from: str = Field(default="direct",
        description="Source awesome repo full_name, or 'direct' for seed-listed repos")
    # metadata + scoring fields unchanged
    ...
```

### 4.4 CatalogOutput（改：新增 item_type 字段）

```python
class CatalogOutput(BaseModel):
    version: str
    item_type: AgentExtensionType = Field(description="The type this catalog holds")
    total: int
    items: list[AgentExtensionItem]
```

### 4.5 AwesomeLink（新，内部数据结构，不持久化为 Pydantic）

以 `TypedDict` 表示，因为只是缓存 JSON 中的条目：

```python
class AwesomeLink(TypedDict):
    full_name: str      # owner/repo
    subpath: str | None # /tree/{branch}/{path} 中的 path，若无则 None
```

### 4.6 Seeds（纯 dict，不单独建 BaseModel）

```python
Seeds = dict[AgentExtensionType, list[str]]
```

## 5. Seeds 文件格式

`seeds/awesome-seeds.yaml`：

```yaml
# 每个类型下列 awesome 仓库的 owner/repo
# 同一仓库可在多个类型下出现；pipeline 会去重
skill:
  - anthropics/skills
  - openai/skills
  - hesreallyhim/awesome-claude-code
subagent:
  - VoltAgent/awesome-claude-code-subagents
  - hesreallyhim/awesome-claude-code
command:
  - hesreallyhim/awesome-claude-code
hook:
  - hesreallyhim/awesome-claude-code
plugin:
  - hesreallyhim/awesome-claude-code
mcp_server:
  - punkpeye/awesome-mcp-servers
  - modelcontextprotocol/servers
```

加载函数返回 `dict[AgentExtensionType, list[str]]`。用户通过编辑此文件扩充种子。

## 6. 共享 Fetch 层

`.cache/_shared/` 作为独立 `PipelineCheckpoint` 实例，阶段键不带前缀：

### 6.1 Awesome README 抓取

输入：所有请求类型的 seeds 去重后的 `list[str]`（`full_name`）。
输出：`{full_name: readme_text | None}`，存 `awesome_readmes.json`，增量 checkpoint。

### 6.2 链接提取与验证

对每个非空 README 用 `GITHUB_REPO_PATTERN` 提取 `owner/repo[/tree/branch/path]` 形式的链接。

**静态校验**（纯函数，0 API）：
- URL 必须匹配 `github.com/{owner}/{repo}(/tree/{branch}/{path})?`
- owner 不在 `NON_OWNER_SEGMENTS`（orgs, sponsors, marketplace, apps, topics, explore）
- repo 不在 `NON_REPO_SEGMENTS`（issues, pulls, blob, wiki, releases, actions）
- 保留 `/tree/{branch}/{path}` 深链的 `path` 作为 `subpath`

输出：`{source_awesome_full_name: [AwesomeLink, ...]}`，存 `awesome_links.json`。

### 6.3 仓库元数据抓取

输入：`awesome_links.json` 的所有 `full_name` 去重 ∪ seeds 本身。
输出：
- 成功：`{full_name: RepoMetadata dict}` → `repo_metadata.json`
- 失败（404 / 403 / timeout 重试耗尽）：`{full_name: reason}` → `dead_links.json`

每次启动前先加载 `dead_links.json`，直接跳过已死链（不重试）。Dead link 保留 14 天（TTL），过期后重新尝试。

### 6.4 Git tree 抓取

输入：`repo_metadata.json` 的所有成功仓库。
输出：`{full_name: tree_entries | None}` → `repo_trees.json`。

失败同样记入 dead_links。

### 6.5 共享层接口

```python
class ContentFetcher:
    async def fetch_all(
        self,
        seeds: Seeds,
        types: list[AgentExtensionType],
    ) -> SharedCache:
        """一次性完成 awesome → links → metadata → trees 的抓取。
        返回在内存中的 SharedCache 结构（已加载 JSON）。"""
```

`SharedCache` 是一个简单的命名元组 / dataclass：

```python
@dataclass
class SharedCache:
    links_by_source: dict[str, list[AwesomeLink]]
    repos: dict[str, RepoMetadata]
    trees: dict[str, list[dict]]
```

## 7. 识别器层

### 7.1 Identifier 协议

```python
# identifiers/base.py
class IdentifiedItem(TypedDict):
    path_in_repo: str | None  # None 表示仓库级
    name: str
    description: str          # 若无信息则用 repo description 或 path 最后一段

Identifier = Callable[
    [list[dict], RepoMetadata, str | None],  # tree, repo, subpath
    list[IdentifiedItem],
]
```

`subpath` 来自 `AwesomeLink.subpath`：
- 若非 None：只在该子目录下搜索匹配项
- 若 None：在整个仓库搜索

### 7.2 注册表

```python
# identifiers/__init__.py
IDENTIFIERS: dict[AgentExtensionType, Identifier] = {
    AgentExtensionType.SKILL: skill.identify,
    AgentExtensionType.SUBAGENT: subagent.identify,
    AgentExtensionType.COMMAND: command.identify,
    AgentExtensionType.HOOK: hook.identify,
    AgentExtensionType.PLUGIN: plugin.identify,
    AgentExtensionType.MCP_SERVER: mcp_server.identify,
}
```

### 7.3 每类型规则

#### 7.3.1 SKILL
匹配 `^(?:.+/)?skills?/([^/]+)/SKILL\.md$`（大小写不敏感）。
- `path_in_repo = 路径到 SKILL.md 的父目录`
- `name = 父目录名`
- `description = repo.description`（不读 frontmatter，YAGNI）

同一仓库内一个 SKILL 目录只产出一个 item（按父目录去重）。

#### 7.3.2 SUBAGENT
匹配 `^(?:.+/)?agents?/([^/]+)\.md$`（大小写不敏感，排除 `README.md`、`AGENTS.md` 这类非 agent 文件）。
- `path_in_repo = 文件完整路径`
- `name = 文件名去掉 .md`
- 排除规则：`name in {"readme", "agents", "contributing", "license"}`（大小写不敏感）

#### 7.3.3 COMMAND
匹配 `^(?:.+/)?commands?/([^/]+)\.md$`。
- 规则与 SUBAGENT 对称，同样排除 README 等

#### 7.3.4 HOOK（仅仓库级）
规则：
- 仓库名、描述、topics 任一包含 `hook`（大小写不敏感）→ 仓库级 item
- `path_in_repo = None`
- 不扫描 `hooks/` 目录下的单文件（噪声过大）

#### 7.3.5 PLUGIN（复合规则）
三条识别路径，按顺序执行：

**(A) 目录级 manifest**：任何目录下存在 `.claude-plugin/plugin.json` 文件 → 该目录是一个 plugin item。

**(B) Marketplace 展开**：仓库根（或任一子目录）存在 `.claude-plugin/marketplace.json` → 读取该文件（需新增 `fetch_raw_file` API 调用），解析 `plugins[]` 数组：
- 每个 entry 的 `source` 字段：
  - 若是相对路径（`./plugins/foo`）→ 仓库内 plugin item，`path_in_repo = plugins/foo`
  - 若是 `{"source": "github", "repo": "owner/repo"}` 形式 → 外部 plugin，**暂不处理**（需要跨仓库 fetch，复杂度不合算；记 log warning 即可）

**(C) 仓库级 fallback**：仓库名或 topics 包含 `plugin` 且无 manifest 签名 → 仓库级 plugin item，仅当 subpath 为 None 时启用（避免误识别）。

实际顺序：先跑 (A)，然后检查仓库根 marketplace.json 跑 (B)，最后若无任何 (A)/(B) 结果，再按 (C) 兜底。

#### 7.3.6 MCP_SERVER（按 seed 链接粒度）
- 如果 awesome README 链接带 subpath（`/tree/branch/src/foo`）→ 子目录级 item：`path_in_repo = src/foo`, `name = foo`
- 否则仓库级 item：`path_in_repo = None, name = repo.name`
- 不硬编码容器仓库列表

### 7.4 冲突处理

同一 path 可被多个 identifier 命中（例如 plugin 目录内含 SKILL.md）。**每个 identifier 独立产出**，不做全局优先级仲裁。Dedup 阶段按 `(name, type)` 分组，不同 type 天然不冲突。

## 8. TypeBuilder 流水线（单类型）

```python
class TypeBuilder:
    def __init__(self, item_type: AgentExtensionType, gh: GitHubClient, cache_dir: Path):
        self.item_type = item_type
        self.identifier = IDENTIFIERS[item_type]
        self.checkpoint = PipelineCheckpoint(cache_dir / item_type.value, ...)
        ...

    async def run(self, seeds_for_type: list[str], shared: SharedCache) -> list[AgentExtensionItem]:
        # 1. Identify: 对每个链接到的仓库 + seed 仓库本身跑 identifier
        items = self._identify(seeds_for_type, shared)
        # 2. Filter: blocklist + min_stars（共享 filter 逻辑）
        items = filter_items(items)
        # 3. Dedup: 两级（复用 dedup 模块）
        items = deduplicate(items)
        # 4. Enrich: contributor_count + author_followers（复用现有逻辑）
        items = await self._enrich(items)
        # 5. Score: 5 维度（复用 scorer）
        items = score_items(items)
        # 6. Sort + write
        items.sort(key=lambda i: i.quality_score, reverse=True)
        return items
```

每步后面都有独立 checkpoint（`01_identified.json` / `02_filtered.json` / ...）。Enrich 阶段保留现有的 `save_partial` 双子阶段结构。

## 9. 顶层 Pipeline

```python
# pipeline.py
async def build_types(
    types: list[AgentExtensionType],
    seeds_path: Path = Path("seeds/awesome-seeds.yaml"),
    output_dir: Path = Path("output"),
    cache_dir: Path = Path(".cache"),
    no_cache: bool = False,
    cache_ttl: int = 24,
    verbose: bool = False,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Build catalogs for requested types."""
    seeds = load_seeds(seeds_path)
    gh = GitHubClient(resolve_token())
    async with httpx.AsyncClient() as client:
        fetcher = ContentFetcher(gh, client, cache_dir / "_shared", ...)
        shared = await fetcher.fetch_all(seeds, types)
        results: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        # 每类型独立，崩溃隔离
        tasks = [
            _run_type(t, seeds[t], shared, gh, client, cache_dir, ...)
            for t in types
        ]
        results_list = await asyncio.gather(*tasks, return_exceptions=True)
        for t, result in zip(types, results_list):
            if isinstance(result, Exception):
                logger.error(f"Type {t.value} failed: {result}")
                results[t] = []
            else:
                results[t] = result
                _write_catalog(t, result, output_dir)
    return results
```

## 10. CLI

```bash
# 单类型
agent-tool-hub build skill
agent-tool-hub build skill --verbose

# 多类型
agent-tool-hub build skill subagent

# 所有类型
agent-tool-hub build-all
agent-tool-hub build-all --no-cache --cache-ttl 12 --stats
```

共享参数：`--output-dir PATH`, `--seeds PATH`, `--no-cache`, `--cache-ttl HOURS`, `--verbose/-v`, `--stats`。

CLI 使用 `click` 而非 `argparse`（子命令支持更友好）。

## 11. 过滤与评分（复用）

- `filter.filter_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]`：按 blocklist 关键词和 min_stars 过滤。黑名单和阈值同旧实现。
- `filter.filter_repos(repos: list[RepoMetadata]) -> list[RepoMetadata]`：用于 shared 层提前剔除明显噪声仓库。
- `dedup.deduplicate(items)`：两级去重逻辑不变。
- `scorer.score_items(items)`：5 维度权重与阈值不变。已知局限：文件级 item 继承仓库 contributors/followers，无法反映单 item 的真实贡献度（代理指标）。

## 12. 错误处理 & 日志 & 恢复

- **日志**：每次运行写 `logs/agent_tool_hub_{timestamp}.log`；single-type 运行在 stderr 也同步打印。
- **网络失败**：`GitHubClient` 已有重试与速率限制，失败项记 warning 不 raise。
- **识别器异常**：每个 identifier 用 try/except 包裹，异常时记录 `(repo, error)` 并返回空列表。
- **断点恢复**：所有批量网络阶段用 `save_partial`，中断后自动续跑。
- **dead link quarantine**：14 天 TTL 后重新尝试。
- **类型崩溃隔离**：`build-all` 用 `asyncio.gather(..., return_exceptions=True)`，一类失败不影响其他。

## 13. 测试策略

| 测试文件 | 覆盖 |
|---|---|
| `tests/test_seeds.py` | YAML 加载、跨类型去重、空/缺失字段容错 |
| `tests/test_content_awesome.py` | 链接提取、深链 subpath、静态校验（非 github/保留词/片段剔除） |
| `tests/test_identifiers_skill.py` | SKILL 路径匹配、大小写、子路径 subpath 过滤 |
| `tests/test_identifiers_subagent.py` | SUBAGENT 匹配 + README/AGENTS 排除 |
| `tests/test_identifiers_command.py` | COMMAND 匹配 + README 排除 |
| `tests/test_identifiers_hook.py` | 仓库级 hook 识别（name/description/topics 信号） |
| `tests/test_identifiers_plugin.py` | plugin.json 路径、marketplace.json 展开、fallback |
| `tests/test_identifiers_mcp_server.py` | 子目录 vs 仓库级粒度选择（按 subpath） |
| `tests/test_pipeline.py` | 集成：mock GitHubClient 跑完整单类型流水线，断言 output JSON |
| 已有 `test_checkpoint.py`, `test_dedup.py`, `test_scorer.py`, `test_github_client.py`, `test_models.py`, `test_filter.py` | 保留，少量更新以匹配新签名 |

删除：`test_discovery.py`, `test_classifier.py`（对应模块删除）。

## 14. 实施顺序

1. 先 `git commit` 当前所有脏改动（用户明确要求）
2. 删除旧文件：`pipeline.py`, `discovery.py`, `classifier.py`, `agent-tools.json`, `extra-repos.txt`, `tests/test_discovery.py`, `tests/test_classifier.py`
3. 更新 `models.py`（CatalogOutput 加 item_type，AgentExtensionItem 加 identified_from）+ `config.py`（清理无用常量）
4. 实现 `seeds.py` + `seeds/awesome-seeds.yaml`（先只填 skill 的 3-5 个种子）
5. 实现 `content/` 层三个模块 + 单测
6. 实现 `identifiers/base.py` + `identifiers/skill.py` + 单测
7. 实现 `pipeline.py` 的 `build_types` + `TypeBuilder` + CLI 的 `build` 子命令
8. 小规模实验：`agent-tool-hub build skill -v` 跑完整链路，检查 `output/agent-skill.json`
9. 依次实现 subagent、command、hook、plugin、mcp_server identifier + 单测
10. 补 `build-all` 子命令 + 集成测试
11. 更新 `README.md` 和 `docs/spec-agent-tool-hub.md`

## 15. 设计权衡备忘

| 问题 | 决策 | 理由 |
|---|---|---|
| 是否读 SKILL.md / agent.md frontmatter | 不读 | 每个 item 多一次 API，SKILL 可能上千个；name 从路径推断够用 |
| PLUGIN 是否支持外部 `{source: github, repo: x/y}` | 不支持 | 需要跨仓库 fetch + 新的种子关系，复杂度不合算 |
| HOOK 是否支持文件级 | 不支持 | 文件级 hook 噪声极大（每个 setup.json 片段都会变 item），价值低 |
| MCP_SERVER 是否硬编码容器仓库 | 不硬编码 | 粒度完全由 seed 链接决定；保持规则通用 |
| 是否做链接 reachability 主动探活 | 不做 | 每条几百链接 × 多种子 = 上万调用；fetch_repo 失败时自然 quarantine 更经济 |
| 是否用 orchestrator + type_builder 分文件 | 合并到 `pipeline.py` | 单类型时职责重叠；YAGNI |
| 是否新增 `TypedCatalog` 模型 | 给 `CatalogOutput` 加 `item_type` 字段 | 不重复造结构 |
| 识别器冲突仲裁 | 不仲裁，独立产出 | 不同 type 去重天然隔离；plugin+skill 并存对消费者有价值 |
| 文件级 item 的 contributors / followers | 继承仓库值（代理指标） | 读 blame 代价过高；spec 中标明已知局限 |

## 16. 与旧系统的对比

| 维度 | 旧系统 | 新系统 |
|---|---|---|
| 入口 | GitHub search (20 queries × 3 pages) | 手工 awesome seeds |
| 类型推断 | 关键词启发式（噪声大） | 规则 identifier（精确） |
| 输出 | 单个 `agent-tools.json` | `output/agent-{type}.json` 每类一文件 |
| Checkpoint | 按阶段 `.cache/0X_phase.json` | 分层 `.cache/_shared/` + `.cache/{type}/` |
| 批量运行 | 一次 run 全部混合 | `build-all` 共享 fetch，类型隔离 |
| 扩展方式 | 改 config.py + 改 pipeline 多处 | 新增一个 identifier 模块 |

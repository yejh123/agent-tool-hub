# Execution & Validation Requirements

> User directive (2026-04-16): "编写完代码后，验证、执行、验证、调优，直到你拿到了最终的所有json文件，并且确保完全没有问题。注意：不是完成任务就结束了，你要确保工程上达到效率和产出的最优，并且实验不同的设计和参数。如果遇到rate limit，设置定时任务，提醒自己每隔一段时间断点执行。先把我的要求整理在/docs中，每次验证、执行、验证、调优都看一遍，并且把每轮的问题、调优方案、结果都总结在这里，及时更新"

## Binding requirements

1. **Never stop at "code compiles"**. After writing code, enter a
   loop: **validate → execute → validate → tune** until every JSON
   output (`output/agent-skill.json`, `output/agent-subagent.json`,
   `output/agent-command.json`, `output/agent-hook.json`,
   `output/agent-plugin.json`, `output/agent-mcp_server.json`) is
   produced **and audited to be correct**.

2. **Optimise for engineering outcome**, not for finishing the task.
   Measure throughput, cache hit ratio, API usage, false-positive rate
   in each category, and score distribution. Retune identifiers,
   filters, and scoring parameters until results are demonstrably good.

3. **Experiment with designs and parameters**. Try alternative
   identifier heuristics, different filter thresholds, and different
   score weights. Compare outputs and keep the best combination.

4. **Rate-limit handling**. If the GitHub core/search pool is
   exhausted, checkpoint progress and schedule a resume — use a
   background job or a periodic reminder so the pipeline can pick up
   after the reset window. Never burn retries in a tight loop.

5. **Keep this document current**. Before starting any new
   validate/execute/tune round, re-read this page. After each round,
   append a numbered entry under **Round log** covering:
   - **Issue** — what was wrong or what you wanted to measure
   - **Tuning plan** — exactly what you changed and why
   - **Result** — concrete numbers (counts, scores, API calls,
     time), JSON diffs, remaining issues

---

## Standing acceptance criteria

Before declaring the refactor done, all of the following must hold:

- [ ] `agent-tool-hub build skill` produces `output/agent-skill.json`
  with ≥ 10 genuine skills and **zero** items whose `path_in_repo`
  doesn't end at a directory containing a `SKILL.md`.
- [ ] `agent-tool-hub build subagent` produces a list where every
  item's name is not one of `readme`, `agents`, `contributing`,
  `license`.
- [ ] `agent-tool-hub build command` similar guarantee.
- [ ] `agent-tool-hub build hook` contains only repo-level items;
  no `path_in_repo` set.
- [ ] `agent-tool-hub build plugin` contains items produced via at
  least the (A) `.claude-plugin/plugin.json` path and the (B)
  `marketplace.json` expansion path — verified by spot-check.
- [ ] `agent-tool-hub build mcp_server` shows both subpath-granularity
  items (from deep-link seeds) and repo-level items (from plain seeds).
- [ ] `agent-tool-hub build-all` runs the shared fetch layer **once**
  and produces every per-type catalog. Confirm via log + cache
  inspection.
- [ ] All per-type JSON files list items sorted by `quality_score`
  descending, with `quality_score > 0` for every item.
- [ ] No catalog contains duplicate `item_id` values.
- [ ] `logs/agent_tool_hub_*.log` contains no ERROR lines other than
  expected dead-link warnings.

---

## Round log

### Round 0 — pre-flight feasibility probe (2026-04-16)

- **Issue**: Before committing to the full implementation, verify the
  riskiest pieces against real GitHub data.
- **Tuning plan**: Wrote three stand-alone probes under
  `/tmp/ath-feasibility/`:
  - `test_link_extraction.py` — 8 synthetic-markdown cases for
    GitHub link extraction with `/tree/branch/path` subpath
    preservation.
  - `test_identifiers.py` — 30 synthetic tree-entry cases across
    SKILL/SUBAGENT/COMMAND/PLUGIN/MARKETPLACE.
  - `test_e2e.py` — real GitHub probes: fetch README of
    `hesreallyhim/awesome-claude-code`, tree of `anthropics/skills`,
    marketplace.json of `EveryInc/compound-engineering-plugin`, plus
    a rate-limit check.
- **Result**:
  - Synthetic regex tests: **100% pass** (8/8 + 30/30).
  - Real-world run:
    - `hesreallyhim/awesome-claude-code` README → 74 KB, 179 unique
      links extracted, 8 with deep `/tree/branch/path` subpath.
    - `anthropics/skills` tree → 473 entries, 17 unique skill
      directories identified (clean signal, no false positives on
      spot-check).
    - `.claude-plugin/marketplace.json` contains `plugins[]` with
      relative `source` paths (`./plugins/coding-tutor`) — matches
      spec assumption that external `{source: "github", repo: x/y}`
      entries can be ignored in v1.
    - Rate limits after 5 API calls: core 4984/5000, search 30/30 —
      ample headroom for a single build run.
  - **Decision**: proceed directly to implementation, no spec changes
    required.

### Round 1 — initial end-to-end build-all (2026-04-16)

- **Issue**: Prove the full pipeline end-to-end. Gather counts, audit
  paths, and identify low-hanging tuning targets.
- **Tuning plan**: Run `agent-tool-hub build skill --stats` first to
  smoke-test, then `agent-tool-hub build-all --stats`. Audit all six
  JSONs against standing acceptance criteria.
- **Result**:
  - Wall-clock for `build-all` from cold cache: **16m 5s** (shared
    fetch layer: 2,279 repos; per-type enrichment: 1,470+ contributors,
    1,095 followers).
  - Catalog counts: skill 807, subagent 330, command 484, plugin 122,
    hook 15, mcp_server 1094. Total 2,852 items.
  - **Standing criteria audit (all PASS):**
    - [x] All item_ids unique across each catalog.
    - [x] All catalogs sorted by `quality_score` desc, all scores > 0.
    - [x] skill: 807 items, **0** with bad `path_in_repo` (every path
      has a corresponding `SKILL.md` blob in the cached tree).
    - [x] subagent: 330 items, **0** with bad filename; no
      readme/contributing/license false positives.
    - [x] command: 484 items, **0** bad filenames.
    - [x] hook: 15 items, all repo-level (no `path_in_repo`).
    - [x] plugin: 122 items. Path A+B (manifest/marketplace) = **106**,
      Path C (repo-level fallback) = **16**. Spot-checked
      `trailofbits/skills/plugins/*` (marketplace expansion, path B)
      and `affaan-m/everything-claude-code` (repo-level fallback).
    - [x] mcp_server: 1094 items, **33** subpath-level (e.g.
      `microsoft/markitdown/packages/markitdown-mcp`) + 1061
      repo-level. Subpath granularity confirmed.
  - **Known cosmetic issues, NOT criteria failures:**
    - Skill descriptions fall back to repo `description`, so e.g. all
      185 skills from `affaan-m/everything-claude-code` share the same
      text. Fixing requires fetching each SKILL.md's YAML frontmatter
      (≈ 1 extra API call per skill, 807 new calls). Deferred until we
      have a cheap bulk-fetch path.
    - `punkpeye/awesome-mcp-servers` contributes 1,034 of 1,094
      mcp_servers; many have ≤ 3 stars and score < 40. Current `MIN_STARS=3`
      filter is very permissive for this flat mega-list.
  - **API usage**: core pool ~4900/5000 used (enrichment-heavy); no 403s.
  - **Decision**: Proceed to Round 2 to address the two cosmetic issues
    and investigate whether score distribution warrants parameter
    retuning for mcp_server.

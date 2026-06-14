# Resume prompt — paste at the start of the next chat

Use this verbatim. It assumes you (the human) want to continue with
Phase 2 (rollback to any commit). If you want a different next step,
edit the **要做什么** block at the bottom before pasting.

---

```
项目：BOT050（图谱编辑助手）。

请先读 docs/PHASE_D_FOLLOWUP_HANDOFF.md 拿到完整上下文。然后核对：

1. 当前 HEAD 是 `9eaf37b feat(history): commit-style timeline view (Phase 1, view-only)`。
2. 工作树有 9 个 modified + 3 untracked 文件，那是用户的 MiMo provider WIP，
   与你接下来的工作互不重叠 —— 不要碰、也不要 stash。
3. 最近 4 个 commit（de47ed1, b869e64, 56869f4, 9eaf37b）刚落库，是上一会话
   完成的 4 个修复：scene 隔离、scene 重名、历史会话 UI、commit-style timeline
   Phase 1。这 4 个 commit 已 push 到工作分支 main。
4. 测试基线：`pytest tests/backend -q` → 585 passed，
   `cd frontend && npx vitest run` → 190 passed。

要做什么（Phase 2，按优先级）：

A. 让所有手动编辑（PATCH/POST/DELETE 单 row）也分配 commit_id：
   - 每条路由调用前生成 `Commit(source="manual_edit")`，把 id 透传给
     `record_revision`。
   - 路由：entities / relations / groups / issues / solutions 五张表的
     单 row 写接口。
   - 这是 B 步骤的前置 —— 没有这一步，回滚到某个 commit 时手动编辑会被跳过。

B. 实现 reset-to-commit 回滚：
   - 新接口 `POST /api/commits/{id}/restore`。
   - 反向 apply 逻辑见 handoff §2.3，注意 entity 跨场景的
     "scope to scene_id" 决定。
   - 写一个原子事务包住 5 张表的反向 apply。
   - 回滚自身写一个 `actor=system:restore:<commit_id>` 的新 commit ——
     不重写历史，可以 roll forward。
   - 前端：RevisionsTimeline 每行加 "回到此版本" 按钮，点击弹
     confirmation modal "将撤销此后 X 次提交、Y 条变动" 后调接口。

每完成一个步骤先写测试再写实现 —— `tests/backend/api/test_revisions.py`
里已有 2 个 commit-grouping 测试可以借鉴 fixture 风格。

注意事项：
- entities 表是项目全局的（migration 0004 注释说明），restore 必须
  scope 到 target_scene 否则会破坏其它场景的状态。
- migration 0031 已经定义了 commits 表的 source 字段为 free-form
  VARCHAR — 'manual_edit' 'agent_commit' 'synthetic_orphan'
  'system_restore' 都可以加新值，不需要新 migration。
- 不要触碰当前工作树里的 MiMo provider WIP（agent.py / runner.py /
  config.py / chat/api.ts / chat/types.ts / mimo_client.py）—— 那是
  另一个并行任务，会引发冲突。如果你的 Phase 2 改动正好落在这些
  文件里（agent.py 几乎肯定会），用我上次用过的 stash + backup 模式
  隔离 WIP 再做 commit。

完成后把 4 个 commit 的成果加上 Phase 2 的成果重写一份新的 handoff
（覆盖 docs/PHASE_D_FOLLOWUP_HANDOFF.md 或新建 PHASE_E_HANDOFF.md），
记录新增的接口、迁移、API 行为差异和已知 caveat。
```

---

## 备选续做指令（按需替换上面的"要做什么"块）

### 选项 X — 暂不做 Phase 2，先做 entity_scene_links 修补

```
要做什么：实现 docs/PHASE_D_FOLLOWUP_HANDOFF.md §2.1 的 entity_scene_links
表，关闭"孤立 entity commit 后失踪"这一架构 gap。

- 新 migration `0032_entity_scene_links.sql`：表
  `entity_scene_links(entity_id VARCHAR REFERENCES entities(id), scene_id
  VARCHAR REFERENCES scenes(id), added_at TIMESTAMP, PRIMARY KEY
  (entity_id, scene_id))`。
- 在 `commit_session_drafts` 里：每条 commit 里出现的 entity_id（无论
  pure-add 还是 commit_replace）都 `INSERT OR IGNORE INTO
  entity_scene_links` 写一条。
- 在 `_visible_entity_ids(ctx)` 里，把 `entity_scene_links.entity_id
  WHERE scene_id = ctx.scene_id` 加入可见集合。
- 测试：在新场景里 `add_entity` + `commit`，断开会话再创建会话，
  `query_graph` 应当看到这个孤立 entity（当前会失踪）。
```

### 选项 Y — 先做 commit message UI

```
要做什么：实现 docs/PHASE_D_FOLLOWUP_HANDOFF.md §5.3 的 commit message UI。

- 后端：`AgentCommitRequest` 加 `message: str | None = None`，
  `routes/agent.py:commit_session_drafts` 把它写入 `Commit.message`。
  `RevisionsTimeline` 已经会读 `commit.message`，已经能渲染。
- 前端：ChatPanel 草稿条提交按钮旁加一个可选 textarea（默认折叠，
  点击"添加备注"展开），提交时把 message 一起发。
- 测试：commit-with-message API 测；前端测 textarea 内容能传到 fetch
  body。
```

### 选项 Z — 写 Phase 2 设计文档不动代码

```
要做什么：基于 docs/PHASE_D_FOLLOWUP_HANDOFF.md §2.3，写一份完整的
Phase 2 实施方案 docs/PHASE_2_DESIGN.md：

- 接口签名 + 错误码 + edge case（commit 不存在 / 跨场景悬挂引用 / 当前
  scene 已被删除）。
- 反向 apply 算法的伪代码 + 数据库 transaction 边界。
- 前端 UI 的 wireframe 说明（用 ASCII 草图）。
- 测试矩阵：每个 op 类型 × 每个 edge case 的覆盖。

不写代码、不动 schema、不改测试。先让我看完设计再决定动手。
```

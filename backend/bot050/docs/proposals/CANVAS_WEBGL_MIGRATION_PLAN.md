# Canvas / WebGL 图引擎替换计划

面向 **BOT050 策略图主画布**（`PolicyGraphCanvas` + `@xyflow/react`）：在 DOM/SVG 路径下节点与边数量上升后仍卡顿，准备 **迁移到以 Canvas 或 WebGL 为主的渲染管线**。本文档为准备阶段的技术计划，便于排期、分阶段实施与验收。

---

## 1. 目标与非目标

### 1.1 目标

- **交互帧率**：典型大屏场景（≥200 节点、≥300 边）平移/缩放保持流畅（目标：稳定 ≥45fps，理想 60fps）。
- **功能对等**：与当前画布在业务上一致（选区、高亮、分组框、草稿态、子实体折叠、问题锚点、拖拽落盘、连线创建关系等）。
- **可维护性**：引擎边界清晰，便于后续调参（边样式、LOD、标签策略）而不牵动全应用。

### 1.2 非目标（本阶段不承诺）

- 一次 PR 内完成替换；采用 **特性开关 + 并行实现 + 再切换**。
- 复刻 React Flow 全部内置能力（如无障碍树与部分插件生态）；只保证 BOT050 已用子集。
- 服务端布局算法重写（`clusteredLayout` / `dagre` 可继续运行在主线程或后续迁 Worker）。

---

## 2. 现状摘要（迁移影响面）

| 区域 | 路径 / 职责 |
|------|-------------|
| 主画布 | `frontend/src/canvas/PolicyGraphCanvas.tsx` — 节点/边状态、`useNodesState`/`useEdgesState`、多 `useEffect` 补丁、键盘删除、`handleConnect` |
| 图元构建 | `frontend/src/canvas/graphElements.ts` — `buildFlowNodes` / `buildFlowEdges` / `buildContainmentEdges` / `buildGroupOverlayBounds` |
| 布局与位置 | `frontend/src/canvas/layout.ts` — `clusteredLayout`、`loadPositions`/`savePositions`、`applySavedPositions` |
| 高亮 | `frontend/src/canvas/highlight.ts` — `computeHighlightSets`（实体/关系/分组/问题） |
| 节点/边 UI | `PolicyNode.tsx`、`PolicyEdge.tsx` / `PolicyEdgeLite`、`ContainmentEdge.tsx`、`GroupOverlay.tsx` |
| 数据投影 | `frontend/src/store/selectors.ts` — `selectDisplayGraph`（折叠子实体、关系重写、containment 列表） |
| 全局状态 | `policyGraphStore` — `selection`、`expandedParentIds`、`issues`、增删改 API |

**关键依赖**：画布不是纯展示组件，而是 **Zustand 选区、创建关系、删除、分组 dwell 高亮、问题锚点** 的枢纽；新引擎必须在同一套 `DisplayGraph` + `selection` 合同上工作。

---

## 3. 引擎短名单与选型建议

| 方案 | 渲染 | React 契合 | 大图性能 | 自定义节点外观 | 风险 |
|------|------|------------|----------|------------------|------|
| **Sigma.js v2** + `@react-sigma/core` | WebGL 点/边，标签常 DOM/HTML 叠加 | 较好 | 优 | 中：节点多为「sprite/简化几何 + 悬浮 HTML」 | 标签与交互需自建 LOD |
| **Cytoscape.js** | Canvas（可扩展） | 中： imperative API + `react-cytoscapejs` | 良～优 | 高：stylesheet 表达力强 | 与 React 状态同步样板多 |
| **Reagraph** | WebGL | 高（React 组件） | 优 | 中：节点为 3D/简化块，强定制要 fork | 包体积与定制成本 |
| **自研 Pixi/WebGPU** | WebGL | 低 | 理论最优 | 全自控 | 工期长、维护成本高 |

**建议路径**：

1. **Phase 0 技术验证**：用同一套 `selectDisplayGraph` 导出数据，做两个 **只读** spike（各 1～2 天量级）：
   - **Sigma v2**：验证 500 节点 + 800 边平移缩放、边曲线/箭头、拾取。
   - **Cytoscape**：验证相同样本下的帧率与样式表维护成本。
2. **默认推进线**：若 Sigma spike 满足帧率与拾取精度，**优先 Sigma + 薄 React 封装**；若强依赖「节点即复杂 DOM 卡片」，再评估 **Cytoscape + 缩略节点 + 选中时侧栏详情** 的产品折中（画布简绘、信息在侧栏）。

---

## 4. 架构方向：画布适配层

在 `PolicyGraphCanvas` 与引擎之间引入 **窄接口**（名称可调整），避免引擎 API 泄漏到 store：

```text
policyGraphStore + selectDisplayGraph
        ↓
  GraphCanvasAdapter（纯函数 / hook）
  · 输入：entities, relations, containmentPairs, groups,
          selection, issues, expandedParentIds, …
  · 输出：引擎无关的「渲染模型」+ 事件回调意图
        ↓
  SigmaGraphView | ReactFlowGraphView（特性开关）
```

**渲染模型建议字段**（示例，实施时 TypeScript 化）：

- 节点：`id`、`x`、`y`、`width`、`height`、实体摘要（标签、类型色、草稿、子实体数、展开态）、`issueBadge`、`dimmed`、`selected`
- 边：`id`、`source`、`target`、`interactionType`、`direction`、`label`（可 LOD 隐藏）、`draft`、`dimmed`、`selected`、`isContainment`
- 分组：`GroupOverlayBounds` 等价矩形 + dwell 逻辑（可仍在 DOM 层叠于 WebGL 之上）

**事件上行**（与现有一致语义）：

- `onSelectEntity` / `onSelectRelation` / `onSelectGroup` / `onPaneClick`
- `onNodeDragEnd` → `savePositions`
- `onConnect`（若保留拖拽连线）→ `createRelation`
- 键盘 Delete（保持「非输入框聚焦时删除选区」）

---

## 5. 分阶段实施计划

### Phase 0 — 决策与 Spike（约 3～5 人日）

- [x] 固定 **基准场景**：程序合成 `DisplayGraph` 三档 small / medium / large（50/200/500 节点；见 `frontend/src/canvas/benchmark/syntheticDisplayGraph.ts`）。可选后续再补 DuckDB 导出 JSON。
- [ ] 实现 **只读** 双引擎 demo（独立路由或 story），指标：`FPS`、首帧时间、内存。
  - [x] Sigma：`dev` 下 `/?canvasSpike=sigma`（`SigmaReadonlySpike`）。
  - [x] Cytoscape：`dev` 下 `/?canvasSpike=cytoscape`（`CytoscapeReadonlySpike`）。
- [ ] 记录：**标签策略**（全量文字 vs 缩放阈值 vs 仅选中显示）、**边样式**（与 `edgeVisualFor` 对齐表）。进展见 `docs/proposals/CANVAS_ENGINE_SPIKE.md`。

**产出**：`docs/proposals/CANVAS_ENGINE_SPIKE.md`（结论表 + 推荐引擎 + 不可行项）。

### Phase 1 — 适配层与特性开关（约 5～8 人日）

- [x] 定义 `PolicyGraphRenderModel` + `GraphCanvasCallbacks`（TypeScript，见 `frontend/src/canvas/graphRenderModel.ts`）。
- [x] 将 store → `selectDisplayGraph` / issues / drafts / selection 等订阅抽到 **`usePolicyGraphRenderModel`**；布局与 React Flow `nodes`/`edges` 状态机仍在 `PolicyGraphCanvas`。
- [x] **Phase 1 收尾**：纯函数 **`buildReactFlowSeedFromRenderModel`**（`frontend/src/canvas/buildReactFlowSeedFromRenderModel.ts`）封装「渲染模型 → dagre + `loadPositions` → RF 种子 nodes/edges」；Sigma / 第二引擎可复用同一输入。展开/折叠动画与选区淡化仍留在组件内。
- [x] 环境变量：`VITE_CANVAS_ENGINE=sigma|xyflow`（未设置时默认 **`sigma`**；显式 `xyflow` 为 React Flow）；`sigma` 时主画布渲染 **`SigmaPolicyGraphView`**（与 RF 同源 `buildReactFlowSeedFromRenderModel` + `seedToSigmaGraph`）。

### Phase 2 — Sigma（或选定引擎）交互闭环（约 10～15 人日）

- [x] 视口：平移/缩放（Sigma 默认 + ZoomControl）；**fit view** 使用 `sigmaCameraFit`（`setCustomBBox` + `animatedReset`）于换图后。
- [x] 拾取：节点 / 边 / 空白 → `setSelection`（`SigmaPolicyGraphView`）；containment 边不触发关系选区。
- [x] **高亮/淡化**：`computeHighlightSets` → `seedToSigmaGraph` 节点/边颜色（简化版，非 alpha 动画）。
- [x] **拖拽**：`useSigmaGraphInteractions` — `downNode` + `mousemovebody` 更新 graphology `x`/`y`，`mouseup` 全量 `savePositions(activeSceneId, …)`（与 RF 落盘格式一致）。
- [x] **边**：颜色/箭头/有向与 `edgeVisualFor` + `edgeStyleFor` 对齐；虚线/草稿边以 **SVG 叠层**（`SigmaDashedEdgesLayer`）对齐 RF，不再要求进 WebGL shader。

### Phase 3 — 功能对等（约 10～20 人日，可与 Phase 2 交错）

按优先级排序（建议）：

| 优先级 | 能力 | 说明 |
|--------|------|------|
| P0 | 选区、pane 清空、键盘删除 | RF 与 Sigma 均已对齐 Delete/Backspace（Sigma：`useSigmaGraphInteractions`） |
| P0 | 子实体展开/折叠 | 依赖 `expandedParentIds` + `selectDisplayGraph` 已存在 |
| P0 | 草稿/替换视觉 | `draftEntityIds` / `draftRelationIds` 等 |
| P1 | 分组框 + dwell 高亮 | DOM 覆盖层可保留在 WebGL 之上（与当前 GroupOverlay 思路一致） |
| P1 | 问题锚点徽章 | 简化为小圆点 + 侧栏详情 |
| P1 | 连线创建关系 | 若 Sigma 侧成本高，可临时改为「工具栏选源/目标」 |
| P2 | 展开/折叠动画 | 可降级为首帧直接到位 |
| P2 | MiniMap | WebGL 下可后续用缩略 FBO 或省略 |

### Phase 4 — 切换与清理（约 3～5 人日）

- [x] 默认引擎切到 WebGL/Canvas 路径（`getCanvasEngine` / `normalizeCanvasEngine` 未设 env 时为 `sigma`）；保留 `xyflow` 分支一个版本周期或标签备份。
- [ ] 删除未使用的 `@xyflow/react` 依赖与死代码；更新 `frontend/README.md` / 开发文档（待产品确认，见 handoff）。
- [x] **回归清单（自动化）**：`npm run test -- src/canvas src/store src/components` 全绿（133 用例，2026-04-30）。
- [ ] **回归清单（手测）**：large 场景 + 选区 + 删除 + 保存位置等 — 以 `docs/CANVAS_SIGMA_UAT_CHECKLIST.md` 勾选为准。

---

## 6. 测试与验收

- **自动化**：扩展现有 `PolicyGraphCanvas.test.tsx` 为「适配层」单测；引擎视图用 **mock 渲染器** 断言回调被正确调用。
- **性能**：在 CI 或本地脚本记录「中/大场景」下 pan/zoom 的 fps（可用 `performance.mark` 或浏览器 Performance panel 手测写入 spike 文档）。
- **无障碍**：WebGL 画布需 **aria-label + 键盘焦点策略**（至少与当前「应用 role」不降级）。

---

## 7. 风险与缓解

| 风险 | 缓解 |
|------|------|
| 文本标签拖慢 WebGL | LOD：缩放低于阈值只显示色块；hover/选中再显示全名 |
| 与 Agent/右侧面板耦合 | 选区仍只走 `policyGraphStore`，引擎不直接调 API |
| 工期膨胀 | Phase 0 强制二选一；Phase 2 允许视觉简化清单 |
| 回归遗漏 | 特性开关长期保留直至 UAT 签字 |

---

## 8. 开放问题（产品 / 设计）

1. **大图上是否接受「画布简绘 + 详情在侧栏」**，以换更激进的性能？
2. **连线创建关系** 是否必须保留为「拖拽句柄」？
3. **MiniMap** 在 WebGL 方案下是否仍需要？
4. 是否考虑 **布局迁 Web Worker**（与换引擎正交，可并行排期）？

---

## 9. 建议的下一步（「开始替换」的第一周）

1. 合并/确认基准数据集与验收 fps 数字。
2. 开 Phase 0 spike 分支，产出 `CANVAS_ENGINE_SPIKE.md` 与二选一名单。
3. 在 `PolicyGraphCanvas` 抽出 `usePolicyGraphRenderModel`（仍接 React Flow），为 Phase 1 铺路。

---

*文档版本：准备稿 v1 · 与实现状态无关；实施时请在 PR 中链接本文并更新勾选状态。*

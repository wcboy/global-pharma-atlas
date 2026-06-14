# Sigma 画布 — 手测 / UAT 清单

用于 Phase 4 与发版前回归（默认引擎为 Sigma 时）。与 `docs/CANVAS_WEBGL_HANDOFF.md` §3「如何本地验证」配套：本清单负责逐项手测与勾选签字，handoff 负责进度与关键路径索引。

**自动化（工程师侧）**：`cd frontend && npm run test -- src/canvas src/store src/components` — 见下文「自动化回归状态」，**不能替代**浏览器手测。

---

## 自动化回归状态


| 日期         | 命令                                                    | 结果             |
| ---------- | ----------------------------------------------------- | -------------- |
| 2026-04-30 | `npm run test -- src/canvas src/store src/components` | 20 文件、133 用例通过 |


覆盖要点（节选）：`normalizeCanvasEngine` 默认 `sigma` / `xyflow`（`canvasEngine.test.ts`）；`sigmaCameraFit`、`seedToSigmaGraph`、虚线叠层（`sigmaDashOverlay`）、多选修饰键（`pointerModifiers`）、RF 种子与渲染模型、分组/高亮/布局、`PolicyGraphCanvas` / `CanvasToolbar`、store 行为等。

---

## 环境与开关（手测签字）

- 不设 `VITE_CANVAS_ENGINE` 或 `=sigma`：主画布为 Sigma。
- `VITE_CANVAS_ENGINE=xyflow`：主画布为 React Flow（回归对照）。

## 核心交互（手测签字）

- 换场景后视口 **fit** 合理（有边距）。
- 点实体选中；点空白清空；Delete/Backspace 删除选中（非输入框聚焦时）。
- 拖拽节点后刷新页面，位置 **按场景持久化**。
- **Shift / Meta / Ctrl + 点实体**：建组多选（与 RF 一致）。
- 工具栏 **两步连线**：蓝条提示、点目标完成、Esc / 空白取消。

## 视觉与覆盖层（手测签字）

- **虚线 / 草稿关系**：虚线在画布上可见（SVG 叠层）；实线关系仍为 WebGL。
- 点虚线关系可选中关系（叠层命中）。
- **分组框** hover / 点击与 RF 语义一致。
- **问题锚点** 可点并选中 issue。

## MiniMap（小图，节点+边+包含边 ≤ 110）（手测签字）

- 小场景左下角出现 **MiniMap**，视口矩形随平移/缩放变化。
- **单击** MiniMap：缩放到点击附近区域。
- **双击** MiniMap：恢复全图 fit（与 `fitSigmaCameraToGraph` 一致）。

## 子实体展开（手测签字）

- 展开含子实体的父节点：子节点自父位置 **飞出** 动画（约 320ms）。
- 折叠后布局合理（与 RF 行为对照）。

## 大图与性能（可选，手测签字）

- `syntheticDisplayGraph` large 或真实大场景：平移/缩放可接受；虚线边数量大时叠层仍可用。

---

*发现回归请在 PR 中链到 `docs/proposals/CANVAS_WEBGL_MIGRATION_PLAN.md`。*
*手测完成后将对应 `- [ ]` 改为 `- [x]` 并注明日期/签名人（或 PR 链接）。*

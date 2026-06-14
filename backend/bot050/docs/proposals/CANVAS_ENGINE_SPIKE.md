# Canvas 引擎 Phase 0 Spike 结论（进行中）

本文件跟踪 `docs/proposals/CANVAS_WEBGL_MIGRATION_PLAN.md` **Phase 0** 的技术验证。在合并结论前请保持「假设」语气；定稿后更新迁移计划主文档的引擎选择。

## 如何跑只读 spike

前置：`cd frontend && npm run dev`（仅 **`import.meta.env.DEV`** 下 `canvasSpike` 生效）。

主应用画布引擎由 **`VITE_CANVAS_ENGINE`**（`xyflow` | `sigma`；未设置时默认 **`sigma`**）控制；`sigma` 时主区域为 **`SigmaPolicyGraphView`**（真实场景图，与 RF 同源布局种子），**不影响** 上述 `?canvasSpike=` 纯 synthetic benchmark。

### Sigma（WebGL）

- `http://localhost:5174/?canvasSpike=sigma`
- 预设：`preset=small`（默认）| `medium` | `large`
  例：`http://localhost:5174/?canvasSpike=sigma&preset=large`

### Cytoscape.js（Canvas）

- `http://localhost:5174/?canvasSpike=cytoscape`
- 同上：`preset=medium` 等。

两引擎使用 **同一套** `buildSyntheticDisplayGraphFromPreset` 与 **同一圆布局**（`displayGraphCircularXY`），便于对比。

界面顶部的 **rAF/s** 仅为主线程 `requestAnimationFrame` 计数（粗参考）；正式数据请用 Chrome **Performance** 记录 pan/zoom 时段的 **Frames** / **GPU**。

## 基准规模（与迁移计划一致）

| Preset  | 节点 | 边（关系） |
|---------|------|------------|
| small   | 50   | 80         |
| medium  | 200  | 300        |
| large   | 500  | 800        |

数据由 `buildSyntheticDisplayGraphFromPreset` 生成，形状与 `DisplayGraph` 一致（无 containment / 折叠），再分别经 `displayGraphToSigmaGraph`（graphology）与 `displayGraphToCytoscapeElements`（Cytoscape）渲染。

## 引擎对比表（手填）

在 **同一机器、同一浏览器、同一 preset** 下各测一轮 pan/zoom（可录 Performance）。

| 预设 | Sigma 主观流畅度 | Cytoscape 主观流畅度 | 备注（标签/边、掉帧点） |
|------|------------------|----------------------|-------------------------|
| small | | | |
| medium | | | |
| large | | | large：Sigma 省略节点文字；Cytoscape 开启 `hideEdgesOnViewport` / `textureOnViewport` |

## 实现备注（维护）

| 引擎 | 入口组件 | 依赖 |
|------|-----------|------|
| Sigma | `SigmaReadonlySpike.tsx` | `sigma`, `graphology`, `@react-sigma/core` |
| Cytoscape | `CytoscapeReadonlySpike.tsx` | `cytoscape` |
| 共用 | `circularLayoutFromDisplayGraph.ts`, `spikePresetUrl.ts` | — |

## 结论（待定）

- **推荐引擎**：（Sigma / Cytoscape / 其它）—
- **标签策略**：large 预设当前省略节点 label 以模拟 LOD。
- **边样式**：当前为单色细边；与 `edgeVisualFor` 的对齐在 Phase 2 细化。

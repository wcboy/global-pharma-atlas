# BOT050 离线 Scene 快照查看器复用设计

日期：2026-05-10

## 背景

当前 `format=html` 的 Scene 导出由后端 `scene_html_exporter.py` 拼接完整 HTML、CSS、SVG 与交互脚本。这个版本便于快速交付，但在 400+ 节点、500+ 关系、70+ 归属分组的场景下会出现三类问题：

1. 节点和关系标签重叠，专家无法稳定阅读。
2. 归属 hull 全量显示时会遮挡主体图谱，实际等同失效。
3. 离线导出和 BOT003 前端主图谱形成两套图谱实现，后续布局、交互、性能优化会重复维护。

短期修复已经保留后端自包含 HTML，但加入低噪声渲染策略。长期修复应改为复用前端 Sigma/WebGL 图谱内核，后端只负责嵌入快照 JSON 和静态 bundle。

## 目标

- 导出版默认用于外部专家阅读，而不是内部编辑。
- 保留离线可打开、无 API、无保存/删除/同步副作用。
- 复用 BOT003 前端已有图谱投影、布局、视觉、详情展示逻辑。
- 大图优先降低噪声：节点、边、归属均按层级渐进显示。
- 确保节点拖动、悬停、选中、搜索、索引跳转、右侧详情在离线版本中可用。

## 非目标

- 不在离线 HTML 中提供编辑、保存位置、删除、建边、导入、Agent draft、文件上传等能力。
- 不直接复用在线 Zustand store 和 API client。
- 不把当前后端手写 SVG 继续扩展成第二套完整图谱引擎。

## 可复用模块

- `web/src/bot050/store/selectors.ts`：`selectDisplayGraph` 可作为在线与离线共享的显示口径，前提是离线 payload 能转换成最小只读 `PolicyGraphState`。
- `web/src/bot050/canvas/graphRenderModel.ts`：继续作为渲染模型合同。
- `web/src/bot050/canvas/layout.ts`：复用 `clusteredLayout` 与 `forceDirectedLayoutFromRandomSeed`；离线路径禁止默认读写 `localStorage`。
- `web/src/bot050/canvas/graphElements.ts`、`visuals.ts`、`highlight.ts`、`issueVisuals.ts`：复用图元、颜色、问题锚点和高亮规则。
- `web/src/bot050/canvas/seedToSigmaGraph.ts`、`SigmaMiniMap.tsx`、`sigmaCameraFit.ts`：复用 Sigma/WebGL 图结构、缩略图和相机适配。
- `SelectionInfo`、`IssuePreview`、`IssueSolutionsPanel` 中纯展示片段：抽成只读 props 组件，供离线右侧详情面板复用。

## 必须隔离模块

- `PolicyGraphPanel.tsx`、`Layout`、`Canvas`：它们会创建 API client、加载在线 scenes，不应进入离线 HTML。
- `policyGraphStore.ts`：包含 load/create/update/delete、optimistic edit、revision tick 和 agent draft 副作用，不应直接复用。
- `SigmaPolicyGraphView.tsx`：当前通过 store hook 取 render model，离线需要拆成纯 viewport 和在线 wrapper。
- `useSigmaGraphInteractions.ts`：在线拖拽会保存位置，键盘会删除，点击还承担建边流程；离线只能保留只读交互子集。
- `PropertyEditor.tsx`、`CanvasToolbar.tsx`、`IssuesPanel.tsx`、`FileList`、`NarrativeList`：含编辑、API 拉取、下载或删除入口，不进入离线 bundle。

## 目标架构

### 1. 离线 payload 合同

新增 `web/src/bot050/offline/sceneSnapshotPayload.ts`：

- 定义 `SceneSnapshotPayload`，覆盖 scene、entities、relations、groups、issues、solutions、sources、rendering。
- 保持字段贴近后端导出 JSON，避免前后端重复命名转换。
- 提供 `snapshotPayloadToReadonlyGraphState(payload)`，把快照转为最小只读 `PolicyGraphState`。

后端继续由 `/api/scenes/{scene_id}/export?format=html` 负责生成 HTML，但只嵌入：

- `<script id="snapshot-data" type="application/json">...</script>`
- Vite 构建出的离线 IIFE JS
- Vite 构建出的离线 CSS

### 2. 纯图谱视口

新增 `web/src/bot050/canvas/SigmaGraphViewport.tsx`：

- props: `model`、`selection`、`highlight`、`callbacks`、`readonly`、`lod`。
- 内部持有稳定 graphology 实例。
- 选中和悬停通过 Sigma reducer 或局部 attribute update 实现，避免每次 selection 变化整图重建。
- 在线版 `SigmaPolicyGraphView` 只负责从 store 取数据并传入 viewport。
- 离线版 `OfflineSceneSnapshotApp` 用本地 React state 包装 viewport。

### 3. 只读详情面板

新增 `web/src/bot050/offline/ReadonlyDetailPanel.tsx`：

- 接收 `selection` 与 snapshot lookup maps。
- 展示实体、关系、归属、问题、解决方案、来源文件。
- 不渲染输入框、保存按钮、删除按钮、在线导出按钮。
- 和在线右侧面板共享纯展示子组件，编辑组件留在线上。

### 4. 离线入口

新增 `web/src/bot050/offline/OfflineSceneSnapshotApp.tsx`：

- 启动时从 `#snapshot-data` 读取 JSON。
- 初始化只读 graph state、render model 和本地 selection。
- 提供专家索引：归属、问题/方案、来源材料。
- 保留拖动节点、相机适配、搜索定位、悬停详情、选中详情。
- 不注册任何 fetch、WebSocket、SSE、保存位置、删除、上传逻辑。

## 大图策略

- 默认使用 Sigma/WebGL，不走 React Flow。达到大图阈值时禁用 MiniMap。
- 节点 LOD：
  - 大图首屏只显示 WebGL 点和少量必要标签。
  - hover、selected、搜索命中、当前归属成员才显示 HTML 卡片或完整标签。
- 边 LOD：
  - 默认隐藏边标签。
  - hover 或 selected 关系才显示标签和更强高亮。
  - 500+ edges 下不渲染全量 SVG overlay，只给 hover/selected/draft 边使用 overlay。
- 归属 LOD：
  - 默认不画全量 hull。
  - 通过归属索引或 hover 只显示 1-3 个归属范围。
  - 选中归属后淡化非成员节点与非相关关系。
- 布局：
  - 首屏使用 clustered layout 快速可读。
  - 提供 network-density/force 作为异步重排。
  - 400+ 节点的力导向布局应放 Web Worker 或后端预计算，主线程负责渲染和交互。

## 分阶段计划

### L1：抽只读合同与详情展示

- 新增 payload 类型与转换器。
- 抽 `ReadonlyDetailPanel` 和可共享的展示子组件。
- 给转换器和详情面板补单元测试。

### L2：拆 Sigma 纯 viewport

- 从 `SigmaPolicyGraphView` 拆出 `SigmaGraphViewport`。
- 把在线交互 hook 拆成 readonly 与 editable 两层。
- 保持在线 BOT003 前端行为不变，新增在线回归测试。

### L3：离线 React bundle

- 新增 Vite offline entry。
- 后端 HTML 导出改为嵌入 snapshot JSON + offline bundle。
- 增加导出 smoke：确认 HTML 无 `fetch(`、无 `XMLHttpRequest`、无 API URL，且能初始化图谱。

### L4：大图性能验收

- 用当前 D3/Policy Graph 场景作为基准，至少覆盖 400+ nodes、500+ edges、70+ groups。
- 验收指标：
  - 首屏可见节点不重叠到不可读。
  - 归属默认不遮挡图谱，索引选中后能显示正确成员范围。
  - hover/selected 详情低延迟响应。
  - 导出文件可离线打开，不依赖本机服务。

## 验收标准

- 专家打开导出 HTML 后，默认看到低噪声图谱总览，而不是满屏标签和重叠框。
- 点击归属索引能显示对应成员范围，并高亮成员节点/相关关系。
- 点击或悬停节点/关系能显示与 BOT003 右侧详情一致的说明、标签、来源、问题关联。
- 导出 HTML 中不存在在线编辑/API 副作用。
- 在线 BOT003 图谱原有编辑功能不回退。

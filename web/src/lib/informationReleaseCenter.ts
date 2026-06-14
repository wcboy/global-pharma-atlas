/**
 * Information Release Center（信息发布中心）— 右上角铃铛面板
 *
 * **数据源**：运行时从 `public/information-release-center.json` 拉取（与构建一同部署，
 * 也可由反向代理替换为同路径的静态文件）。类型见 `InformationReleaseItem`。
 *
 * **维护**：用户可见发布说明时，向该 JSON 的 `items` 追加一条（见 `web/AGENTS.md`）。
 *
 * @see web/AGENTS.md
 * @see web/index.html（machine meta）
 */
export const INFORMATION_RELEASE_DOC_VERSION = '2026-05-03' as const;

/** 与 `public/information-release-center.json` 文件名一致（位于站点根路径）。 */
export const INFORMATION_RELEASE_CENTER_FILENAME = 'information-release-center.json' as const;

/** 供 Agent / 文档引用：仓库内源文件路径（相对仓库根）。 */
export const INFORMATION_RELEASE_CENTER_REPO_PATH =
  'web/public/information-release-center.json' as const;

export type InformationReleaseItem = {
  id: number;
  type: 'system' | 'user';
  title: string;
  message: string;
  time: string;
  read: boolean;
};

export type InformationReleaseFeedFile = {
  /** 可选，便于人工或流水线标注批次 */
  feedVersion?: string;
  items: unknown[];
};

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === 'object' && x !== null && !Array.isArray(x);
}

function coerceId(raw: unknown): number | null {
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
  if (typeof raw === 'string' && raw.trim() !== '') {
    const n = Number(raw);
    if (Number.isFinite(n)) return n;
  }
  return null;
}

function parseItem(raw: unknown): InformationReleaseItem | null {
  if (!isRecord(raw)) return null;
  const id = coerceId(raw.id);
  const title = raw.title;
  const message = raw.message;
  const time = raw.time;
  const type = raw.type;
  const read = raw.read;
  if (id === null || typeof title !== 'string' || typeof message !== 'string' || typeof time !== 'string') {
    return null;
  }
  if (type !== 'system' && type !== 'user') return null;
  if (typeof read !== 'boolean') return null;
  return { id, type, title, message, time, read };
}

/** 解析整包 JSON（不发起网络）。 */
export function parseInformationReleaseFeed(json: unknown): InformationReleaseItem[] {
  if (!isRecord(json)) return [];
  const items = json.items;
  if (!Array.isArray(items)) return [];
  const out: InformationReleaseItem[] = [];
  for (const el of items) {
    const one = parseItem(el);
    if (one) out.push(one);
  }
  return out;
}

/** 构建后对浏览器可用的 JSON URL（尊重 Vite `base`）。 */
export function informationReleaseFeedUrl(): string {
  const base = import.meta.env.BASE_URL || '/';
  return `${base}${INFORMATION_RELEASE_CENTER_FILENAME}`;
}

export type InformationReleaseFetchResult = {
  items: InformationReleaseItem[];
  /** `false`：HTTP 非 2xx、JSON 无法解析、或 `fetch` 抛错；此时 `items` 为空。 */
  ok: boolean;
};

/**
 * 拉取并校验信息发布列表。HTTP/网络失败时 `ok: false`；成功但无有效条目时 `ok: true` 且 `items` 可能为空。
 */
export async function fetchInformationReleaseItems(
  signal?: AbortSignal,
): Promise<InformationReleaseFetchResult> {
  try {
    const res = await fetch(informationReleaseFeedUrl(), { signal });
    if (!res.ok) return { items: [], ok: false };
    let body: unknown;
    try {
      body = await res.json();
    } catch {
      return { items: [], ok: false };
    }
    return { items: parseInformationReleaseFeed(body), ok: true };
  } catch {
    return { items: [], ok: false };
  }
}

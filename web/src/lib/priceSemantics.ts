/**
 * BOT003 — Country price column semantics (BOT001 washed → BOT002/BOT003 pipeline).
 *
 * Purpose: cross-country comparability tags for agents/automation. Not shown in the UI.
 * Source of truth for human docs: backend/bot001/etl/price_policy_fact_*.py
 *
 * @see web/index.html (HTML comment pointer)
 * @see web/AGENTS.md
 */
export const PRICE_SEMANTICS_DOC_VERSION = '2026-05-02-zh-unified' as const;

/**
 * 统一四类中文口径（仅 `挂网价` 用于中国挂网列；中国其它价列不在此表收录）。
 * 横向比较时须：同口径 + 同列计量单位（按包装 / 计价单位等）再合并。
 */
export type PriceKind = '支付基准' | '出厂价' | '零售价' | '挂网价';

export type ColumnSemantic = {
  column: string;
  priceKind: PriceKind;
  /** 列在源数据中的业务说明（不等同于 priceKind 定义） */
  labelZH: string;
};

/**
 * 各国主价格列 → 统一中文口径。
 * 中国仅收录挂网价（`CN_listing_price`）；红标/黄标/CQ 等不进入本表。
 */
export const PRICE_COLUMN_TAXONOMY: Readonly<Record<string, readonly ColumnSemantic[]>> = {
  TW: [
    {
      column: 'TW_Reimbursement_Price',
      priceKind: '支付基准',
      labelZH: '全民健保药价表支付价',
    },
  ],
  JP: [
    {
      column: 'JP_Price',
      priceKind: '支付基准',
      labelZH: '药价基准（官方报销定价表）',
    },
  ],
  UK: [
    {
      column: 'UK_price_gbp',
      priceKind: '支付基准',
      labelZH: 'NHS Drug Tariff 计价约定',
    },
  ],
  DE: [
    {
      column: 'DE_fixed_amount',
      priceKind: '支付基准',
      labelZH: 'Festbetrag 公保固定报销参照额',
    },
    {
      column: 'DE_pharmacy_sales_price',
      priceKind: '零售价',
      labelZH: 'Festbeträge 表中药房销售侧参考价',
    },
  ],
  CA_BC: [
    {
      column: 'CA_BC_Max_Price',
      priceKind: '支付基准',
      labelZH: 'BC PharmaCare 计划上限/最高可报类',
    },
    {
      column: 'CA_BC_LCA_Price',
      priceKind: '支付基准',
      labelZH: 'LCA 参考价',
    },
    {
      column: 'CA_BC_RDP_Price',
      priceKind: '支付基准',
      labelZH: 'RDP 参考价',
    },
  ],
  US: [
    {
      column: 'US_payment_limit',
      priceKind: '支付基准',
      labelZH: 'Medicare Part B 支付上限（ASP/NOC）',
    },
  ],
  US_NADAC: [
    {
      column: 'US_nadac_per_unit',
      priceKind: '支付基准',
      labelZH: 'NADAC 药房平均采购单价（联邦参照口径，非 Part B）',
    },
  ],
  FR: [
    {
      column: 'FR_Reimbursement_Base',
      priceKind: '支付基准',
      labelZH: '社保报销基数（Base de remboursement）',
    },
    {
      column: 'FR_Reimbursed_Amount',
      priceKind: '支付基准',
      labelZH: '报销金额合计（统计量，非单价）',
    },
    {
      column: 'FR_Reimbursed_Box_Count',
      priceKind: '支付基准',
      labelZH: '报销盒数（统计量）',
    },
  ],
  IT: [
    {
      column: 'IT_Public_Price',
      priceKind: '零售价',
      labelZH: '对公众公开价（零售价口径）',
    },
    {
      column: 'IT_Ex_Factory_Price',
      priceKind: '出厂价',
      labelZH: '出厂价 ex-factory',
    },
    {
      column: 'IT_Max_Transfer_Price',
      priceKind: '支付基准',
      labelZH: '最高转让/批发限价（公定上限，归入支付侧参照）',
    },
  ],
  AU: [
    {
      column: 'AU_Price_ExManuf_CEMP',
      priceKind: '出厂价',
      labelZH: 'PBS 出厂 / CEMP 路径',
    },
    {
      column: 'AU_Price_To_Pharmacist',
      priceKind: '支付基准',
      labelZH: '对药师供货价（PBS 定价栈）',
    },
    {
      column: 'AU_Price_Pharmacist',
      priceKind: '支付基准',
      labelZH: '药师环节价（PBS 定价栈）',
    },
    {
      column: 'AU_Price_DPMQ',
      priceKind: '支付基准',
      labelZH: 'DPMQ（PBS 定价栈）',
    },
  ],
  CN: [
    {
      column: 'CN_listing_price',
      priceKind: '挂网价',
      labelZH: '挂网价（省际采购挂网限价语境）',
    },
  ],
  KR: [
    {
      column: 'KR_Weighted_Average_Price',
      priceKind: '支付基准',
      labelZH: '主成分加权平均价（公定统计参照，成分级）',
    },
  ],
  TR: [
    {
      column: 'drug_price_try',
      priceKind: '零售价',
      labelZH: '门户标价（需核对站点定义）',
    },
    {
      column: 'public_price_try',
      priceKind: '零售价',
      labelZH: '门户公价',
    },
    {
      column: 'public_reimbursed_amount_try',
      priceKind: '支付基准',
      labelZH: '门户公付报销额字段',
    },
  ],
} as const;

/** 各口径下横向比较时的注意点（中文） */
export const COMPARABLE_GROUP_HINTS: Readonly<Record<PriceKind, string>> = {
  支付基准:
    '公保/健保/Medicare Part B、Festbetrag、省级计划价、报销基数、KR 成分加权、PBS 渠道价、NADAC 等均为「支付侧或公共参照」；跨国仅作同构近似，须统一计量单位。',
  出厂价: '仅比对明确标注出厂/Ex-manufacturer 的列（如 IT ex-factory、AU CEMP 路径）。',
  零售价: '终端或公开零售价口径；勿与支付基准直接混比。',
  挂网价: '仅适用于中国挂网价列；不与 NHI 支付价、NHS Tariff 等直接等同。',
};

/** 四类口径全选（跨国比较筛选默认值）。 */
export const PRICE_KINDS_ALL: readonly PriceKind[] = ['支付基准', '出厂价', '零售价', '挂网价'];

/** 某国家在 taxonomy 中出现的口径集合（去重）。 */
export function countryPriceKinds(country: string): readonly PriceKind[] {
  const rows = PRICE_COLUMN_TAXONOMY[country];
  if (!rows?.length) return [];
  return [...new Set(rows.map((r) => r.priceKind))];
}

/**
 * 是否应在当前「价格类型」多选下展示该国（至少命中一种选中口径）。
 * 未在 taxonomy 中的国家代码：为兼容新数据，视为始终展示。
 */
export function countryMatchesPriceKindFilter(
  country: string,
  selectedKinds: readonly PriceKind[],
): boolean {
  if (selectedKinds.length === 0) return false;
  const kinds = countryPriceKinds(country);
  if (kinds.length === 0) return true;
  return kinds.some((k) => selectedKinds.includes(k));
}

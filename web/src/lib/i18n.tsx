import { useState, useEffect, type ReactNode } from 'react';

import { LocaleContext, type Locale } from '@/lib/localeContext';

export type { Locale } from '@/lib/localeContext';

// ── String maps ─────────────────────────────────────────────────

const strings: Record<Locale, Record<string, string>> = {
  en: {
    // Shell / Brand
    'app.title': 'Jiang Group Database',
    'app.subtitle': 'Last Updated At 26.04.06 04:00',
    'sidebar.tooltip.home': 'Home',
    'sidebar.tooltip.drug': 'Drug Search',
    'sidebar.tooltip.chart': 'Charts',
    'sidebar.tooltip.settings': 'Settings',
    'sidebar.tooltip.locale': 'Switch to Chinese',
    'sidebar.comparator': 'Cross-Country',
    'sidebar.classcompare': 'Class Compare',

    // Sidebar Navigation
    'nav.pricing': 'Price Database',
    'nav.policyGraph': 'Policy Graph',
    'nav.agents': 'Agentic Experts',

    // Sidebar Footer
    'nav.settings': 'Settings',
    'nav.support': 'Support',

    // Top Nav
    'topnav.archive': 'Archive',
    'pricedb.tab.browse': 'Browse',
    'pricedb.tab.explorer': 'Price Data Explorer',
    'pricedb.tab.classcompare': 'Class Compare',
    'pricedb.tab.comparator': 'Cross-Country',
    'topnav.notifications': 'Information Release Center',
    'topnav.updates': 'Updates',
    'topnav.viewAll': 'View All Messages',
    'topnav.feedEmpty': 'No release entries in the feed.',
    'topnav.feedLoadError':
      'Could not load the release feed (information-release-center.json). Check that the file is deployed and reachable.',

    // Language toggle
    'lang.toggle': '中文',
    'lang.current': 'EN',

    // Omnibar
    'omnibar.placeholder': 'Search drug name, ATC code, or brand...',
    'omnibar.searching': 'Searching...',
    'omnibar.noResults': 'No results found',
    'omnibar.chainMatch': 'Matched via',

    // Meta
    'meta.drugInfo': 'Drug Information',
    'meta.countries': 'Countries',
    'meta.atcCode': 'ATC Code',
    'meta.ddd': 'DDD',
    'meta.manufacturer': 'Manufacturer',
    'meta.loading': 'Loading drug metadata...',

    // Browse — year coverage (Fact_Pricing)
    'coverage.title': 'Market Year Coverage',
    'coverage.subtitle': 'Warehouse Fact_Pricing · span by country',
    'coverage.empty': 'Select a drug to view data',
    'coverage.noRows': 'No country-level pricing rows for this drug.',
    'coverage.records': 'rows',
    'coverage.footer': 'Coverage from loaded drug metadata',

    // Premium Ratio
    'premium.title': 'Originator vs Generic Premium',
    'premium.originator': 'Originator',
    'premium.generic': 'Generic',
    'premium.noData': 'No premium ratio data available',

    // Country Widget
    'country.selectCountry': 'Select a country to view details',
    'country.noData': 'No data available for this country',
    'country.records': 'records',

    // Timeline
    'timeline.title': 'Absolute Price Timeline',
    'timeline.subtitle': 'Historical median price curve',
    'timeline.noData': 'No absolute price timeline available for',
    'timeline.allTime': 'All-Time',
    'timeline.medianPrice': 'Median Price',

    // Class Compare
    'classcompare.title': 'Drug Class Comparison',
    'classcompare.subtitle': 'ATC prefix search → multi-drug × multi-country',
    'classcompare.searchPlaceholder': 'ATC code prefix, e.g. L04AB, A10BJ, J01CA...',
    'classcompare.drugs': 'drugs',
    'classcompare.selectAll': 'Select All',
    'classcompare.clear': 'Clear',
    'classcompare.noResults': 'No drugs found for ATC prefix',
    'classcompare.unitPrice': 'Local currency median unit price (Unit_Price_Raw)',
    'classcompare.noData': 'No comparison data',
    'classcompare.matrixTitle': 'Price Matrix Detail',
    'classcompare.country': 'Country',
    'classcompare.emptyTitle': 'Drug Class Comparison',
    'classcompare.emptyDesc': 'Enter an ATC code prefix (min 3 chars) to find drugs in the same therapeutic class.',

    // Comparator
    'comparator.title': 'Cross-Country Comparator',
    'comparator.subtitle': 'FX / PPP Cross-Country Comparison',
    'comparator.searchPlaceholder': 'Search drug (INN / ATC / brand)...',
    'comparator.expandFilters': 'Expand Filters',
    'comparator.collapseFilters': 'Collapse Filters',
    'comparator.countries': 'Countries',
    'comparator.fxMode': 'FX Mode',
    'comparator.optimizations': 'Optimizations',
    'comparator.selectDrug': 'Select a drug to view pricing details',
    'comparator.loadingTable': 'Loading table...',
    'comparator.noData': 'No data',
    'comparator.pricingTable': 'Pricing Detail Table',
    'comparator.rows': 'rows',
    'comparator.chartTitle': 'Cross-Country Price Timeline',
    'comparator.derivativeTitle': 'Price Rate of Change (Derivative)',
    'comparator.loadingChart': 'Loading chart...',
    'comparator.selectDrugChart': 'Search and select a drug to see the chart',
    'comparator.show': 'Show',
    'comparator.hide': 'Hide',
    'comparator.priceKindFilter': 'Price type (countries)',
    'comparator.priceKindHint':
      'Only countries whose data includes at least one selected type are listed. Default: all types.',
    'comparator.pk.payment': 'Payer benchmark',
    'comparator.pk.ex_factory': 'Ex-factory',
    'comparator.pk.retail': 'Retail',
    'comparator.pk.listing': 'CN listing',

    // Common
    'common.loading': 'Loading...',
    'common.error': 'Error',
    'common.noData': 'No data available',
    'common.year': 'Year',
  },
  zh: {
    // Shell / Brand
    'app.title': '江滨课题组数据库',
    'app.subtitle': '最近更新于 26.04.06 04:00',
    'sidebar.tooltip.home': '首页',
    'sidebar.tooltip.drug': '药品搜索',
    'sidebar.tooltip.chart': '图表',
    'sidebar.tooltip.settings': '设置',
    'sidebar.tooltip.locale': '切换为英文',
    'sidebar.comparator': '跨国比较',
    'sidebar.classcompare': '类别对比',

    // Sidebar Navigation
    'nav.pricing': '价格数据库',
    'nav.policyGraph': '政策图谱',
    'nav.agents': '智能体专家',

    // Sidebar Footer
    'nav.settings': '设置',
    'nav.support': '支持',

    // Top Nav
    'topnav.archive': '归档',
    'pricedb.tab.browse': '浏览',
    'pricedb.tab.explorer': '价格数据浏览器',
    'pricedb.tab.classcompare': '类别对比',
    'pricedb.tab.comparator': '跨国比较',
    'topnav.notifications': '信息发布中心',
    'topnav.updates': '更新',
    'topnav.viewAll': '查看所有消息',
    'topnav.feedEmpty': '暂无更新记录。',
    'topnav.feedLoadError':
      '无法加载更新记录（information-release-center.json）。请确认该文件已随站点部署且路径可访问。',

    // Language toggle
    'lang.toggle': 'EN',
    'lang.current': '中',

    // Omnibar
    'omnibar.placeholder': '搜索药品名称、ATC 代码或商品名…',
    'omnibar.searching': '搜索中…',
    'omnibar.noResults': '未找到结果',
    'omnibar.chainMatch': '匹配来源',

    // Meta
    'meta.drugInfo': '药品信息',
    'meta.countries': '国家/地区',
    'meta.atcCode': 'ATC 代码',
    'meta.ddd': '限定日剂量',
    'meta.manufacturer': '生产厂商',
    'meta.loading': '正在加载药品信息…',

    // Browse — year coverage
    'coverage.title': '各国数据覆盖年份',
    'coverage.subtitle': '仓库 Fact_Pricing · 按国家最小–最大年份',
    'coverage.empty': '请先选择药品',
    'coverage.noRows': '该药品暂无国家级定价记录。',
    'coverage.records': '条',
    'coverage.footer': '来自已加载药品元数据',

    // Premium Ratio
    'premium.title': '原研药 vs 仿制药溢价',
    'premium.originator': '原研药',
    'premium.generic': '仿制药',
    'premium.noData': '暂无溢价比数据',

    // Country Widget
    'country.selectCountry': '选择国家查看详情',
    'country.noData': '该国家暂无可用数据',
    'country.records': '条记录',

    // Timeline
    'timeline.title': '绝对价格时间线',
    'timeline.subtitle': '历史中位价走势',
    'timeline.noData': '暂无绝对价格时间线',
    'timeline.allTime': '累计变动',
    'timeline.medianPrice': '中位价',

    // Class Compare
    'classcompare.title': '药物类别对比',
    'classcompare.subtitle': 'ATC 前缀搜索 → 多药品 × 多国家',
    'classcompare.searchPlaceholder': 'ATC 代码前缀，如 L04AB、A10BJ、J01CA…',
    'classcompare.drugs': '个药品',
    'classcompare.selectAll': '全选',
    'classcompare.clear': '清空',
    'classcompare.noResults': '未找到 ATC 前缀对应的药品',
    'classcompare.unitPrice': '本地货币中位单价（Unit_Price_Raw）',
    'classcompare.noData': '无对比数据',
    'classcompare.matrixTitle': '价格矩阵明细',
    'classcompare.country': '国家',
    'classcompare.emptyTitle': '药物类别对比分析',
    'classcompare.emptyDesc': '输入 ATC 代码前缀（至少 3 位），选择同类药品进行跨国价格比较。',

    // Comparator
    'comparator.title': '跨国价格比较器',
    'comparator.subtitle': 'FX / PPP 跨国比较',
    'comparator.searchPlaceholder': '搜索药品（INN / ATC / 商品名）…',
    'comparator.expandFilters': '展开筛选',
    'comparator.collapseFilters': '收起筛选',
    'comparator.countries': '国家',
    'comparator.fxMode': '汇率模式',
    'comparator.optimizations': '优化选项',
    'comparator.selectDrug': '选择药品后查看定价明细',
    'comparator.loadingTable': '加载表格…',
    'comparator.noData': '无数据',
    'comparator.pricingTable': '定价明细表',
    'comparator.rows': '条',
    'comparator.chartTitle': '跨国价格时序',
    'comparator.derivativeTitle': '价格变化速率（求导）',
    'comparator.loadingChart': '加载图表…',
    'comparator.selectDrugChart': '请先搜索并选择药品',
    'comparator.show': '展开',
    'comparator.hide': '隐藏',
    'comparator.priceKindFilter': '价格类型（筛选国家）',
    'comparator.priceKindHint': '仅列出数据中至少含一种所选口径的国家；默认全选。',
    'comparator.pk.payment': '支付基准',
    'comparator.pk.ex_factory': '出厂价',
    'comparator.pk.retail': '零售价',
    'comparator.pk.listing': '挂网价',

    // Common
    'common.loading': '加载中…',
    'common.error': '错误',
    'common.noData': '暂无数据',
    'common.year': '年度',
  },
};

// ── Context ─────────────────────────────────────────────────────

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocale] = useState<Locale>(() => {
    const saved = localStorage.getItem('pharma-locale') as Locale | null;
    return saved === 'zh' ? 'zh' : 'en';
  });

  const handleSetLocale = (l: Locale) => {
    setLocale(l);
    localStorage.setItem('pharma-locale', l);
  };

  // Sync html[lang] for :lang(zh) CSS selectors
  useEffect(() => {
    document.documentElement.lang = locale === 'zh' ? 'zh' : 'en';
  }, [locale]);

  const t = (key: string): string => {
    return strings[locale]?.[key] ?? strings.en[key] ?? key;
  };

  return (
    <LocaleContext.Provider value={{ locale, setLocale: handleSetLocale, t }}>
      {children}
    </LocaleContext.Provider>
  );
}

# Plan: E4 Analyst Enhancement — 分析师深度赋能

## Context

**Problem Statement**: E4 (Analyst) 是 IEVBP Expert Council 的核心分析角色，负责将 E3 构建的数据库转化为学术级实证分析成果。当前实现存在以下不足：

1. **截面分析维度有限**: 缺少 Top N 排名分析、竞争集中度分析、价格分布分析等关键截面分析
2. **ITS 分层不足**: 仅支持国产/进口二分，未细分进口品牌来源地（欧美/日韩）
3. **交叉分析不够丰富**: 缺少多维交叉透视（如省份×医院级别×品牌类型）
4. **报告生成缺失**: 无自动生成学术级分析报告的能力
5. **产出规范化不足**: 缺少统一的产出存储结构和命名规范

**Current State**:
- E4 定义存在于 `.agents/skills/prospec/experts/IEVBP/council/E4_analyst.md`
- 核心实现: `projects/ievbp-dental-implant/src/e4_analyst/`
  - `breakdown.py` - BreakdownAnalyzer (维度拆解)
  - `its_prep.py` - ItsPrep (ITS 时序准备)
  - `cli.py` - 命令行入口
- 已实现: 7 张分析表 + ITS 时序准备

**User Requirements**:
1. **截面数据分析**:
   - Top 10 医疗机构排名（按省份）
   - Top 10 生产企业排名（销售额/订单量）
   - Top 10 产品排名
   - "其他"归类处理

2. **竞争集中度分析**:
   - CR4/CR8/CR10 集中度指标
   - HHI 指数
   - 市场份额分布

3. **ITS 分层增强**:
   - 国产品牌 ITS
   - 进口品牌 ITS（细分：欧美/日韩）
   - 按医院级别分层 ITS

4. **价格分析**:
   - 价格分布（分位数、箱线图数据）
   - 价格差异分析（国产 vs 进口，三级 vs 二级）

5. **交叉分析矩阵**:
   - 省份 × 医院级别 × 品牌类型
   - 时间 × 维度变化趋势

6. **自动报告生成**:
   - 学术级分析报告
   - 数据-结论一致性验证

**Why This Matters**: E4 的分析产出是整个 IEVBP 管线的核心交付物。增强 E4 将实现：
- 更丰富的截面分析支持政策评估
- 更精细的 ITS 分层揭示政策异质性效应
- 自动化报告生成提升效率
- 规范化产出便于复用和审计

---

## Implementation Plan

### Phase 1: Top N 排名分析引擎

**Goal**: 实现灵活的 Top N 排名分析，支持多维度、多指标排名。

#### 1.1 创建 TopNAnalyzer 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/topn_analyzer.py`

```python
"""
E4 Analyst: Top N Ranking Analyzer
===================================
Performs Top N ranking analysis across multiple dimensions:
  - Top N 医疗机构 (by 采购金额/订单量)
  - Top N 生产企业 (by 销售额/订单量)
  - Top N 产品 (by 销售额/订单量)
  - Top N 配送企业

Features:
  - "其他"归类: 将 Top N 之外的记录合并为"其他"
  - 多指标排序: 支持按金额、订单量、加权平均价格排序
  - 分组 Top N: 支持按省份等维度分组后取 Top N
"""

class TopNAnalyzer:
    """
    Top N 排名分析器。
    
    Usage:
        analyzer = TopNAnalyzer(db_path="data/analysis/procurement.db")
        
        # Top 10 生产企业（按销售额）
        top_mfr = analyzer.top_n(
            dimension="生产企业名称",
            metric="采购金额（万元）",
            aggfunc="sum",
            top_n=10,
            group_by_other=True,  # 合并为"其他"
        )
        
        # 按省份分组的 Top 5 医疗机构
        top_inst_by_prov = analyzer.top_n_grouped(
            dimension="医药机构名称",
            metric="采购金额（万元）",
            group_by="数据来源省份",
            top_n=5,
        )
    """
    
    def top_n(
        self,
        dimension: str,
        metric: str,
        aggfunc: str = "sum",
        top_n: int = 10,
        group_by_other: bool = True,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        计算 Top N 排名。
        
        Args:
            dimension: 排名维度列名（如"生产企业名称"）
            metric: 排名指标列名（如"采购金额（万元）"）
            aggfunc: 聚合函数 ("sum", "mean", "count")
            top_n: 取前 N 名
            group_by_other: 是否将 N 名之外合并为"其他"
            filters: 过滤条件
            
        Returns:
            DataFrame with columns: [dimension, metric_agg, rank, pct]
        """
        pass
    
    def top_n_grouped(
        self,
        dimension: str,
        metric: str,
        group_by: str,
        aggfunc: str = "sum",
        top_n: int = 10,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        分组 Top N 排名。
        
        例如：每个省份的 Top 5 医疗机构
        
        Returns:
            DataFrame with columns: [group_by, dimension, metric_agg, rank]
        """
        pass
    
    def top_n_multi_metric(
        self,
        dimension: str,
        metrics: list[dict],
        top_n: int = 10,
        primary_metric: str = None,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        多指标 Top N 排名。
        
        Args:
            metrics: [{"col": "采购金额（万元）", "agg": "sum", "alias": "总金额"},
                      {"col": "订单数量", "agg": "sum", "alias": "总订单量"},
                      {"col": "采购价（元）", "agg": "weighted_mean", "alias": "加权均价"}]
        
        Returns:
            DataFrame with multiple metric columns
        """
        pass
```

#### 1.2 输出规范

| 分析名称 | 文件名 | 内容 |
|---------|--------|------|
| Top 10 医疗机构（金额） | `top10_institutions_by_amount.csv` | 排名、机构名、金额、占比 |
| Top 10 医疗机构（订单量） | `top10_institutions_by_qty.csv` | 排名、机构名、订单量、占比 |
| Top 10 生产企业（销售额） | `top10_manufacturers_by_sales.csv` | 排名、企业名、销售额、占比 |
| Top 10 生产企业（订单量） | `top10_manufacturers_by_qty.csv` | 排名、企业名、订单量、占比 |
| Top 10 产品（销售额） | `top10_products_by_sales.csv` | 排名、产品名、销售额、占比 |
| 分省份 Top 5 医疗机构 | `top5_institutions_by_province.csv` | 省份、排名、机构名、金额 |

---

### Phase 2: 竞争集中度分析引擎

**Goal**: 实现市场集中度指标计算，评估市场竞争格局。

#### 2.1 创建 ConcentrationAnalyzer 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/concentration_analyzer.py`

```python
"""
E4 Analyst: Market Concentration Analyzer
==========================================
Calculates market concentration metrics:
  - CR4, CR8, CR10 (Concentration Ratio)
  - HHI (Herfindahl-Hirschman Index)
  - Market share distribution
  - Gini coefficient

These metrics help assess:
  - Market competition intensity
  - Policy impact on market structure
  - Supplier concentration changes pre/post intervention
"""

class ConcentrationAnalyzer:
    """
    市场集中度分析器。
    
    Usage:
        analyzer = ConcentrationAnalyzer(db_path="data/analysis/procurement.db")
        
        # 生产企业集中度（按销售额）
        conc = analyzer.market_concentration(
            dimension="生产企业名称",
            metric="采购金额（万元）",
            filters=None,
        )
        # Returns: {"CR4": 0.45, "CR8": 0.68, "CR10": 0.75, "HHI": 0.12, ...}
        
        # 干预前后集中度对比
        pre_post = analyzer.concentration_pre_post(
            dimension="生产企业名称",
            metric="采购金额（万元）",
            intervention_date="2023-04-20",
        )
    """
    
    def market_concentration(
        self,
        dimension: str,
        metric: str,
        filters: Optional[dict] = None,
    ) -> dict:
        """
        计算市场集中度指标。
        
        Returns:
            {
                "CR4": float,      # Top 4 市场份额之和
                "CR8": float,      # Top 8 市场份额之和
                "CR10": float,     # Top 10 市场份额之和
                "HHI": float,      # Herfindahl-Hirschman Index
                "gini": float,     # Gini coefficient
                "n_entities": int, # 市场主体数量
                "top_shares": [...], # Top 10 份额列表
            }
        """
        pass
    
    def concentration_pre_post(
        self,
        dimension: str,
        metric: str,
        intervention_date: str,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        干预前后集中度对比。
        
        Returns:
            DataFrame with columns:
            [period, CR4, CR8, CR10, HHI, n_entities]
        """
        pass
    
    def concentration_by_dimension(
        self,
        dimension: str,
        metric: str,
        group_by: str,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        分维度集中度分析。
        
        例如：各省份的市场集中度
        
        Returns:
            DataFrame with columns:
            [group_by, CR4, CR8, CR10, HHI, n_entities]
        """
        pass
    
    @staticmethod
    def interpret_hhi(hhi: float) -> str:
        """
        HHI 指数解读。
        
        - HHI < 0.01: 高度竞争
        - 0.01 ≤ HHI < 0.15: 不集中
        - 0.15 ≤ HHI < 0.25: 中度集中
        - HHI ≥ 0.25: 高度集中
        """
        pass
    
    @staticmethod
    def interpret_cr(cr: float) -> str:
        """
        CR 指标解读。
        
        - CR4 < 0.40: 竞争型市场
        - 0.40 ≤ CR4 < 0.60: 寡占 IV 型
        - 0.60 ≤ CR4 < 0.75: 寡占 III 型
        - 0.75 ≤ CR4 < 0.90: 寡占 II 型
        - CR4 ≥ 0.90: 寡占 I 型
        """
        pass
```

#### 2.2 输出规范

| 分析名称 | 文件名 | 内容 |
|---------|--------|------|
| 生产企业集中度 | `concentration_manufacturers.csv` | CR4/CR8/CR10/HHI/Gini |
| 分省份集中度 | `concentration_by_province.csv` | 省份、CR4、CR8、HHI |
| 干预前后集中度变化 | `concentration_pre_post.csv` | 时期、CR4、CR8、HHI |
| 品牌类型集中度 | `concentration_by_brand_type.csv` | 国产/进口集中度对比 |

---

### Phase 3: 进口品牌来源地细分

**Goal**: 将进口品牌细分为欧美/日韩/其他，支持更精细的 ITS 分析。

#### 3.1 创建 BrandOriginClassifier 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/brand_origin.py`

```python
"""
E4 Analyst: Brand Origin Classifier
====================================
Classifies import brands by origin region:
  - 欧美 (Europe/America)
  - 日韩 (Japan/Korea)
  - 其他进口 (Other imports)
  - 国产 (Domestic)
  - 未知 (Unknown)

Classification sources:
  1. 生产企业名称 regex rules (优先)
  2. 注册证备案号 prefix rules
  3. LLM search fallback (via Lemon API)

This enables fine-grained ITS analysis:
  - 国产 vs 进口(欧美) vs 进口(日韩) ITS
  - Price comparison across origins
"""

class BrandOriginClassifier:
    """
    品牌来源地分类器。
    
    Regex Rules (优先):
      - 名称含 "士卓曼" → 瑞士 → 欧美
      - 名称含 "诺贝尔" → 瑞典 → 欧美
      - 名称含 "奥齿泰" → 韩国 → 日韩
      - 名称含 "登腾" → 韩国 → 日韩
      - 名称含 "杰美" → 美国 → 欧美
      ...
    
    Usage:
        classifier = BrandOriginClassifier()
        df["brand_origin"] = df["生产企业名称"].apply(classifier.classify)
    """
    
    # 来源地映射规则
    ORIGIN_RULES = {
        # 欧美品牌
        "欧美": [
            # 瑞士
            (r"士卓曼|straumann", "瑞士"),
            (r"诺华|novartis", "瑞士"),
            # 瑞典
            (r"诺贝尔|nobel", "瑞典"),
            (r"阿斯利康|astrazeneca", "瑞典/英国"),
            # 美国
            (r"强生|johnson|j&j", "美国"),
            (r"美敦力|medtronic", "美国"),
            (r"杰美|zimmer", "美国"),
            (r"丹纳赫|danaher", "美国"),
            # 德国
            (r"西门子|siemens", "德国"),
            (r"拜耳|bayer", "德国"),
            (r"贝朗|braun", "德国"),
            # 法国
            (r"赛诺菲|sanofi", "法国"),
            # 英国
            (r"葛兰素|gsk", "英国"),
            # 荷兰
            (r"飞利浦|philips", "荷兰"),
        ],
        # 日韩品牌
        "日韩": [
            # 日本
            (r"武田|takeda", "日本"),
            (r"安斯泰来|astellas", "日本"),
            (r"奥林巴斯|olympus", "日本"),
            (r"泰尔茂|terumo", "日本"),
            # 韩国
            (r"奥齿泰|osstem", "韩国"),
            (r"登腾|dentium", "韩国"),
            (r"美格真|megagen", "韩国"),
            (r"纽百特|neobiotech", "韩国"),
        ],
    }
    
    def classify(self, manufacturer_name: str, reg_no: str = None) -> str:
        """
        分类品牌来源地。
        
        Returns:
            "国产" | "欧美" | "日韩" | "其他进口" | "未知"
        """
        pass
    
    def classify_dataframe(
        self,
        df: pd.DataFrame,
        manufacturer_col: str = "生产企业名称",
        reg_no_col: str = "注册证备案号",
    ) -> pd.Series:
        """
        批量分类。
        """
        pass
```

#### 3.2 更新 BreakdownAnalyzer

```python
# 在 breakdown.py 中添加
def breakdown_by_brand_origin(self, filters: Optional[dict] = None) -> pd.DataFrame:
    """
    按品牌来源地拆解（国产/欧美/日韩/其他进口/未知）。
    """
    df = self._get_df(filters)
    classifier = BrandOriginClassifier()
    df["brand_origin"] = classifier.classify_dataframe(
        df, "生产企业名称", "注册证备案号"
    )
    return self.weighted_avg_price(group_by=["brand_origin"], filters=filters)
```

---

### Phase 4: 价格分布与差异分析

**Goal**: 实现价格分布分析和多维度价格差异分析。

#### 4.1 创建 PriceAnalyzer 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/price_analyzer.py`

```python
"""
E4 Analyst: Price Distribution & Variance Analyzer
====================================================
Analyzes price distribution and variance across dimensions:
  - Price percentiles (P10, P25, P50, P75, P90)
  - Price variance by dimension
  - Price difference analysis (statistical tests)
  - Box plot data export
"""

class PriceAnalyzer:
    """
    价格分析器。
    
    Usage:
        analyzer = PriceAnalyzer(db_path="data/analysis/procurement.db")
        
        # 价格分布统计
        dist = analyzer.price_distribution(
            price_col="采购价（元）",
            weight_col="订单数量",
            group_by=None,
        )
        
        # 分组价格分布
        dist_by_brand = analyzer.price_distribution(
            price_col="采购价（元）",
            weight_col="订单数量",
            group_by="brand_type",
        )
        
        # 价格差异检验（国产 vs 进口）
        test_result = analyzer.price_difference_test(
            price_col="采购价（元）",
            weight_col="订单数量",
            group_col="brand_type",
            group1="国产",
            group2="进口",
            test="mann-whitney",  # 或 "t-test", "ks"
        )
    """
    
    def price_distribution(
        self,
        price_col: str = "采购价（元）",
        weight_col: str = "订单数量",
        group_by: Optional[str] = None,
        percentiles: list = [10, 25, 50, 75, 90],
    ) -> pd.DataFrame:
        """
        计算价格分布统计。
        
        Returns:
            DataFrame with columns:
            [group_by (if any), count, mean, std, min, max,
             p10, p25, p50, p75, p90, iqr, skewness, kurtosis]
        """
        pass
    
    def price_variance_analysis(
        self,
        price_col: str = "采购价（元）",
        weight_col: str = "订单数量",
        dimensions: list[str] = None,
    ) -> pd.DataFrame:
        """
        多维度价格方差分析。
        
        例如：分析不同医院级别、不同品牌类型的价格差异
        
        Returns:
            DataFrame with variance decomposition
        """
        pass
    
    def price_difference_test(
        self,
        price_col: str,
        weight_col: str,
        group_col: str,
        group1: str,
        group2: str,
        test: str = "mann-whitney",
    ) -> dict:
        """
        两组价格差异统计检验。
        
        Returns:
            {
                "test": "mann-whitney",
                "statistic": float,
                "p_value": float,
                "significant": bool,
                "group1_median": float,
                "group2_median": float,
                "difference_pct": float,
            }
        """
        pass
    
    def boxplot_data(
        self,
        price_col: str = "采购价（元）",
        weight_col: str = "订单数量",
        group_by: str,
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        导出箱线图数据。
        
        Returns:
            DataFrame suitable for seaborn boxplot
        """
        pass
```

---

### Phase 5: 交叉分析矩阵引擎

**Goal**: 实现多维交叉分析，生成透视矩阵。

#### 5.1 创建 CrossAnalysisEngine 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/cross_analysis.py`

```python
"""
E4 Analyst: Cross-Analysis Matrix Engine
=========================================
Generates multi-dimensional cross-analysis matrices:
  - 省份 × 医院级别 × 品牌类型
  - 时间 × 维度变化趋势
  - Pivot tables with multiple metrics
"""

class CrossAnalysisEngine:
    """
    交叉分析引擎。
    
    Usage:
        engine = CrossAnalysisEngine(db_path="data/analysis/procurement.db")
        
        # 省份 × 医院级别 交叉表
        cross = engine.cross_table(
            row_dim="数据来源省份",
            col_dim="inst_hospital_level",
            metric="采购金额（万元）",
            aggfunc="sum",
        )
        
        # 多维交叉分析
        multi = engine.multi_dim_cross(
            dimensions=["数据来源省份", "brand_type", "inst_hospital_level"],
            metrics=["采购金额（万元）", "订单数量"],
        )
        
        # 时间 × 维度变化
        trend = engine.dimension_trend(
            time_dim="采购日期",
            granularity="month",
            cross_dim="brand_type",
            metric="加权平均价格_元",
        )
    """
    
    def cross_table(
        self,
        row_dim: str,
        col_dim: str,
        metric: str,
        aggfunc: str = "sum",
        filters: Optional[dict] = None,
        add_totals: bool = True,
    ) -> pd.DataFrame:
        """
        生成二维交叉表。
        
        Returns:
            Pivot table with row/column totals
        """
        pass
    
    def multi_dim_cross(
        self,
        dimensions: list[str],
        metrics: list[dict],
        filters: Optional[dict] = None,
    ) -> pd.DataFrame:
        """
        多维交叉分析。
        
        Args:
            dimensions: ["数据来源省份", "brand_type", "inst_hospital_level"]
            metrics: [{"col": "采购金额（万元）", "agg": "sum", "alias": "总金额"},
                      {"col": "采购价（元）", "agg": "weighted_mean", "alias": "加权均价"}]
        
        Returns:
            DataFrame with hierarchical index
        """
        pass
    
    def dimension_trend(
        self,
        time_dim: str,
        granularity: str,
        cross_dim: str,
        metric: str,
        aggfunc: str = "sum",
        intervention_date: str = None,
    ) -> pd.DataFrame:
        """
        时间 × 维度变化趋势。
        
        Returns:
            DataFrame with time as index, cross_dim values as columns
        """
        pass
    
    def pre_post_comparison(
        self,
        intervention_date: str,
        dimensions: list[str],
        metrics: list[dict],
    ) -> dict:
        """
        干预前后对比分析。
        
        Returns:
            {
                "pre": DataFrame,
                "post": DataFrame,
                "change": DataFrame,  # 变化量
                "change_pct": DataFrame,  # 变化百分比
            }
        """
        pass
```

---

### Phase 6: ITS 分层建模增强

**Goal**: 实现多层级 ITS 分析，支持国产/进口细分。

#### 6.1 创建 ITSModeler 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/its_modeler.py`

```python
"""
E4 Analyst: ITS Modeling Engine
================================
Performs Interrupted Time Series analysis with:
  - Stratified ITS (by brand origin, hospital level, province)
  - Diagnostic tests (autocorrelation, heteroskedasticity, normality)
  - Newey-West HAC standard errors
  - Counterfactual prediction
  - Visualization export
"""

class ITSModeler:
    """
    ITS 建模引擎。
    
    Usage:
        modeler = ITSModeler(db_path="data/analysis/procurement.db")
        
        # 总体 ITS
        result = modeler.run_its(
            intervention_date="2023-04-20",
            granularity="month",
        )
        
        # 分层 ITS
        results = modeler.run_stratified_its(
            intervention_date="2023-04-20",
            stratify_by="brand_origin",
            strata=["国产", "欧美", "日韩"],
        )
        
        # 诊断检验
        diagnostics = modeler.diagnose(result)
        
        # 可视化
        fig = modeler.plot_its(result, show_counterfactual=True)
    """
    
    def run_its(
        self,
        intervention_date: str,
        granularity: str = "month",
        filters: Optional[dict] = None,
        use_newey_west: bool = True,
    ) -> dict:
        """
        执行 ITS 回归。
        
        Model:
            Y_t = β₀ + β₁·T + β₂·X_t + β₃·(T - T₀)·X_t + ε_t
        
        Returns:
            {
                "coefficients": {"beta_0": ..., "beta_1": ..., "beta_2": ..., "beta_3": ...},
                "std_errors": {...},
                "p_values": {...},
                "confidence_intervals": {...},
                "r_squared": float,
                "diagnostics": {...},
                "predictions": DataFrame,  # actual, fitted, counterfactual
            }
        """
        pass
    
    def run_stratified_its(
        self,
        intervention_date: str,
        stratify_by: str,
        strata: list[str],
        granularity: str = "month",
    ) -> dict:
        """
        分层 ITS 分析。
        
        Returns:
            {
                stratum_1: {"result": ..., "comparison": ...},
                stratum_2: {...},
                ...
                "summary": DataFrame,  # 各层 β₂, β₃ 对比表
            }
        """
        pass
    
    def diagnose(self, its_result: dict) -> dict:
        """
        诊断检验。
        
        Tests:
          - Durbin-Watson (autocorrelation)
          - Breusch-Pagan (heteroskedasticity)
          - Shapiro-Wilk (normality)
          - CUSUM (structural change)
        
        Returns:
            {
                "durbin_watson": {"statistic": float, "interpretation": str},
                "breusch_pagan": {"statistic": float, "p_value": float, "pass": bool},
                "shapiro_wilk": {"statistic": float, "p_value": float, "pass": bool},
                "cusum": {"statistic": float, "pass": bool},
                "recommendation": str,  # 建议使用的标准误类型
            }
        """
        pass
    
    def plot_its(
        self,
        its_result: dict,
        show_counterfactual: bool = True,
        show_ci: bool = True,
        output_path: str = None,
        dpi: int = 300,
    ) -> "matplotlib.figure.Figure":
        """
        绘制 ITS 图。
        
        Features:
          - 实际值连线
          - 拟合值连线
          - 反事实虚线
          - 干预点垂直虚线
          - 95% CI 阴影区域
        """
        pass
    
    def export_results(
        self,
        its_result: dict,
        output_dir: str,
    ) -> dict:
        """
        导出 ITS 结果。
        
        Files:
          - regression_results.csv
          - model_diagnostics.md
          - its_plot.png
          - predictions.csv
        """
        pass
```

---

### Phase 7: 自动报告生成器

**Goal**: 自动生成学术级分析报告。

#### 7.1 创建 ReportGenerator 模块

**File**: `projects/ievbp-dental-implant/src/e4_analyst/report_generator.py`

```python
"""
E4 Analyst: Academic Report Generator
======================================
Auto-generates academic-quality analysis report with:
  - 10 standard sections
  - Data-conclusion consistency check
  - APA 7th formatting
  - Figure/table numbering
  - Reference management
"""

class ReportGenerator:
    """
    分析报告生成器。
    
    Usage:
        generator = ReportGenerator(
            db_path="data/analysis/procurement.db",
            breakdown_dir="data/analysis/e4_breakdown",
            its_results_dir="data/analysis/its_results",
        )
        
        report = generator.generate(
            intervention_date="2023-04-20",
            policy_name="口腔种植体集中带量采购",
            output_path="data/analysis/final_report.md",
        )
    """
    
    SECTIONS = [
        "摘要",
        "引言",
        "文献综述",
        "研究方法",
        "数据描述",
        "实证结果",
        "讨论",
        "局限性与未来研究",
        "结论",
        "参考文献",
    ]
    
    def generate(
        self,
        intervention_date: str,
        policy_name: str,
        output_path: str,
        include_figures: bool = True,
    ) -> str:
        """
        生成完整报告。
        
        Returns:
            Path to generated report
        """
        pass
    
    def _section_summary(self) -> str:
        """摘要 (200-300 字)"""
        pass
    
    def _section_introduction(self, policy_name: str) -> str:
        """引言 (政策背景 + 研究问题 + 意义)"""
        pass
    
    def _section_literature_review(self) -> str:
        """文献综述 (ITS 方法论 + VBP 政策文献)"""
        pass
    
    def _section_methodology(self, intervention_date: str) -> str:
        """研究方法 (ITS 模型 + 加权价格定义 + 变量定义 + 数据来源)"""
        pass
    
    def _section_data_description(self) -> str:
        """数据描述 (描述性统计 + 各维度拆解结果)"""
        pass
    
    def _section_results(self) -> str:
        """实证结果 (总体 ITS + 分层 ITS + 诊断检验)"""
        pass
    
    def _section_discussion(self) -> str:
        """讨论 (政策含义 + 国产/进口差异解读 + 医院级别差异)"""
        pass
    
    def _section_limitations(self) -> str:
        """局限性与未来研究"""
        pass
    
    def _section_conclusion(self) -> str:
        """结论"""
        pass
    
    def _section_references(self) -> str:
        """参考文献 (APA 7th)"""
        pass
    
    def validate_consistency(self) -> dict:
        """
        验证数据-结论一致性。
        
        Checks:
          - β₂ 符号与结论一致
          - 显著性与表述一致
          - 价格数字使用加权平均
          - 图表编号连续
        
        Returns:
            {"passed": bool, "issues": [...]}
        """
        pass
```

---

### Phase 8: CLI 增强

**Goal**: 增强 E4 的 CLI 命令，支持所有新分析功能。

#### 8.1 更新 CLI 命令

**File**: `projects/ievbp-dental-implant/src/e4_analyst/cli.py`

```python
"""
E4 Analyst CLI

Usage:
    # 概览
    python -m e4_analyst summary
    
    # 维度拆解
    python -m e4_analyst breakdown --all -o data/analysis/e4_breakdown/
    python -m e4_analyst breakdown --dim brand,level
    
    # Top N 排名
    python -m e4_analyst topn --dimension manufacturer --metric amount --top 10
    python -m e4_analyst topn --dimension institution --metric qty --top 20 --group-by province
    
    # 集中度分析
    python -m e4_analyst concentration --dimension manufacturer --metric amount
    python -m e4_analyst concentration --dimension manufacturer --pre-post
    
    # 价格分析
    python -m e4_analyst price --distribution --group-by brand_type
    python -m e4_analyst price --test --group-col brand_type --group1 国产 --group2 进口
    
    # 交叉分析
    python -m e4_analyst cross --row province --col level --metric amount
    python -m e4_analyst cross --multi province,brand,level
    
    # ITS 分析
    python -m e4_analyst its --granularity month -o data/analysis/its_input.csv
    python -m e4_analyst its-run --intervention 2023-04-20 --stratify brand_origin
    python -m e4_analyst its-diagnose --result-file its_result.json
    
    # 报告生成
    python -m e4_analyst report --intervention 2023-04-20 --policy "口腔种植体集采"
    
    # 全量分析（一键生成所有分析）
    python -m e4_analyst run-all --intervention 2023-04-20 -o data/analysis/e4_full/
"""
```

---

## Files to Create/Modify

### New Files

| File | Purpose |
|------|---------|
| `src/e4_analyst/topn_analyzer.py` | Top N 排名分析引擎 |
| `src/e4_analyst/concentration_analyzer.py` | 市场集中度分析引擎 |
| `src/e4_analyst/brand_origin.py` | 品牌来源地分类器 |
| `src/e4_analyst/price_analyzer.py` | 价格分布与差异分析 |
| `src/e4_analyst/cross_analysis.py` | 交叉分析矩阵引擎 |
| `src/e4_analyst/its_modeler.py` | ITS 建模引擎 |
| `src/e4_analyst/report_generator.py` | 自动报告生成器 |
| `src/e4_analyst/config.py` | E4 配置文件 |

### Modified Files

| File | Changes |
|------|---------|
| `council/E4_analyst.md` | 更新角色定义，添加新分析维度章节 |
| `src/e4_analyst/breakdown.py` | 集成品牌来源地分类 |
| `src/e4_analyst/its_prep.py` | 支持分层时序生成 |
| `src/e4_analyst/cli.py` | 添加新 CLI 命令 |

---

## Output Directory Structure

```
data/analysis/
├── e4_breakdown/                    # 维度拆解（现有）
│   ├── e4_breakdown_all.xlsx
│   ├── 01_市区维度.csv
│   └── ...
├── e4_topn/                         # Top N 排名（新增）
│   ├── top10_manufacturers_by_sales.csv
│   ├── top10_institutions_by_amount.csv
│   └── top5_institutions_by_province.csv
├── e4_concentration/                # 集中度分析（新增）
│   ├── concentration_manufacturers.csv
│   ├── concentration_by_province.csv
│   └── concentration_pre_post.csv
├── e4_price/                        # 价格分析（新增）
│   ├── price_distribution_by_brand.csv
│   ├── price_test_domestic_vs_import.csv
│   └── boxplot_data_by_level.csv
├── e4_cross/                        # 交叉分析（新增）
│   ├── cross_province_level.csv
│   ├── cross_province_brand_level.csv
│   └── pre_post_comparison.csv
├── e4_its/                          # ITS 分析（新增）
│   ├── its_input_total.csv
│   ├── its_input_by_brand_origin.csv
│   ├── its_result_total.json
│   ├── its_result_domestic.json
│   ├── its_result_europe_america.json
│   ├── its_result_japan_korea.json
│   ├── its_plot_total.png
│   ├── its_plot_stratified.png
│   └── model_diagnostics.md
├── final_report.md                  # 最终报告
└── database_usage_guide.md          # 数据库使用说明（E3 生成）
```

---

## Verification Plan

### Unit Tests

```bash
# 测试 Top N 分析
pytest tests/test_topn_analyzer.py -v

# 测试集中度分析
pytest tests/test_concentration_analyzer.py -v

# 测试品牌来源地分类
pytest tests/test_brand_origin.py -v

# 测试价格分析
pytest tests/test_price_analyzer.py -v

# 测试交叉分析
pytest tests/test_cross_analysis.py -v

# 测试 ITS 建模
pytest tests/test_its_modeler.py -v

# 测试报告生成
pytest tests/test_report_generator.py -v
```

### Integration Tests

```bash
# 全量分析测试
cd "$BOT100_HOME/projects/ievbp-dental-implant" && PYTHONPATH=./src python3 -m e4_analyst run-all --intervention 2023-04-20 -o data/analysis/e4_full/
```

### End-to-End Verification

1. 运行 `run-all` 命令
2. 验证所有输出目录存在
3. 验证 ITS 结果包含 β₂ 显著性检验
4. 验证报告数据-结论一致性
5. 验证图表 DPI ≥ 300

---

## Dependencies

- 现有依赖: pandas, numpy, openpyxl, sqlite3
- 新增依赖: scipy (统计检验), statsmodels (回归), matplotlib (可视化)

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| 品牌来源地规则不全 | 提供 LLM fallback，定期更新规则 |
| ITS 假设不满足 | 自动诊断 + Newey-West 稳健标准误 |
| 报告生成模板僵化 | 提供可配置模板 |
| 产出文件过多 | 提供汇总 Excel |

## Implementation Priority

1. **Phase 1-2 (Top N + 集中度)** - 核心截面分析，最高优先级
2. **Phase 3 (品牌来源地)** - ITS 分层基础，高优先级
3. **Phase 6 (ITS 建模)** - 核心分析能力，高优先级
4. **Phase 7 (报告生成)** - 交付物规范化，高优先级
5. **Phase 4-5 (价格 + 交叉)** - 补充分析，中优先级
6. **Phase 8 (CLI)** - 用户体验优化，中优先级

## Success Criteria

1. ✅ Top N 排名分析支持多维度、多指标
2. ✅ 集中度分析输出 CR4/CR8/CR10/HHI
3. ✅ 品牌来源地分类准确率 ≥ 90%
4. ✅ ITS 支持国产/欧美/日韩分层
5. ✅ 报告自动生成且数据-结论一致
6. ✅ 所有图表 DPI ≥ 300

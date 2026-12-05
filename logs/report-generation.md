# HTML 报告生成记录

日期：2026-12-05

## 调用方式

在 Notebook 第 8 小题执行 `scripts/report_q8.py`。生成函数读取以下实际运行结果：

- `qualified_panel_q4`：5028 个合格企业年度；
- `distribution_q5`：营业收入与利润率分布统计；
- `report_margin_table_q8`：2022 年服务业两种利润率算法；
- `report_sample_table_q8`：2020→2021 年全样本与平衡样本比较；
- `q7_report_change_detail`：报告版本变化案例；
- `outputs/` 中的本地统计图。

## 报告要求

独立 HTML 必须完整回答：

1. 营业收入与利润率的分布特征；
2. 算术平均与汇总比率利润率的差异；
3. 样本范围如何改变平均营业收入变化；
4. 两个截止日下可观察记录的差异和研究边界。

报告必须包含两张对比简表及相关统计图，不得以 Notebook 导出的网页代替。

## 实际输出

- `report/index.html`
- `report/assets/revenue_histogram.png`
- `report/assets/revenue_boxplot.png`
- `report/assets/profit_margin_histogram.png`
- `report/assets/profit_margin_boxplot.png`
- `report/assets/annual_revenue_change_20261205_v1.png`

## 核验

- 四个问题均有独立章节；
- 两张简表存在；
- 5 张图片均通过相对路径加载；
- KPI 和表格关键数值与 Notebook 变量一致；
- 金额统一显示 4 位小数；年份和企业数显示整数，比例显示为两位百分数；
- 两张比较表均采用“指标在纵轴、年份在横轴”的布局，覆盖 2019—2024 年；
- 原数据没有 2025 年报告记录，报告不构造 2025 年值；
- 平衡样本按相邻年度对分别匹配，不要求企业在六年内连续存续；
- 直方图基于 2019—2024 年六年合并样本；利润率使用 60 个等距分箱，营业收入使用 60 个对数间隔分箱并单独注明零值；箱形图以年份为横轴、指标为纵轴；
- 箱线图使用 Q1—Q3 箱体和 1.5×IQR 箱须，离群点隐藏并在图下按年份计数；菱形表示均值；
- 案例报告编号由输出工作簿自动写入，并校验早期截止日使用版本 1、基准截止日使用替代后的版本 2；
- 报告未使用外部网页资源。

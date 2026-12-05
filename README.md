# 第一题：企业经营分析

本项目使用课程提供的 2019—2024 年合成企业数据，完成七表清洗、企业年度表构建、经营指标核对、样本比较和资料截止日回放，并制作独立中文 HTML 分析报告。

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `第一题-企业经营分析.ipynb` | 正式作答 Notebook，逐步写入代码、输出和文字解释 |
| `data/` | 七份课程原表，仅本地保存，不进入 Git 或提交包 |
| `scripts/` | 可复用数据处理函数和辅助脚本 |
| `notes/` | 执行计划、任务说明书和迭代经验 |
| `logs/` | AI 交互、规则理解、运行检查与修改记录 |
| `outputs/` | 最终合格企业年度表、统计汇总表、指定案例表和统计图 |
| `report/` | 独立中文 HTML 分析报告及其本地资源 |
| `templates/` | 课程模板，仅本地保存 |

## 数据与运行入口

七份原表应放在项目根目录的 `data/`：

- `financial_batch_1.csv`
- `financial_batch_2.xlsx`
- `entity_crosswalk.csv`
- `enterprise_registry.csv`
- `enterprise_profile_history.xlsx`
- `key_enterprise_history.xlsx`
- `financial_indicators.csv`

从本项目根目录启动 Jupyter，打开 `第一题-企业经营分析.ipynb`，按小题顺序执行。Notebook 使用相对路径 `data/`，不得直接修改原表。

## 环境

- Python 3.14.7
- pandas 3.1.2
- numpy 2.5.5
- openpyxl 3.1.5
- matplotlib 3.11.2
- nbformat 5.11.1
- nbclient 0.11.0
- ipykernel 7.4.0

完整依赖版本见 `requirements.txt`。

## 已完成范围

- 第 1 小题：建立项目结构、`CODEBUDDY.md`、执行计划、过程记录和本地 Git 仓库。
- 第 2 小题：完成七表逐表清洗、诊断和文字说明。
- 第 3 小题：完成企业年度表构建、版本选择和五表连接检查。
- 第 4 小题：完成经营指标计算、资产负债率核对、两种 ROE 重算和合格表保存。
- 第 5 小题：完成存续与报告覆盖、匹配缺失统计、分布分析和两份报告抽查。
- 第 6 小题：完成行业利润率算法、相邻年份样本范围和重点企业分组比较。
- 第 7 小题：完成两个历史截止日的完整面板回放与跨时点比较。
- 第 8 小题：完成四个问题总结、两张报告简表、独立 HTML 报告和数值资源核验。

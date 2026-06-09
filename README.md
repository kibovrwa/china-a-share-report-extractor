# 上市公司经营数据结构化工具

本项目是一个面向中国大陆 A 股市场、本地运行的上市公司年报、季报 PDF 经营数据提取工具。它可以把非标准披露的分产品收入、成本、毛利率、产销量、库存量和产能等信息，批量转换成可分析的 CSV 表格。

English: A local-first extraction tool for Chinese mainland A-share annual and quarterly PDF reports.

适合用于：

- 中国大陆 A 股上市公司年报、季报 PDF 批量抽取
- 分产品经营数据整理
- 周期行业产销、产能数据跟踪
- 年报 PDF 非标准表格结构化
- AkShare 三大财报采集

核心特点：

- 本地运行，PDF 不需要上传到第三方服务器
- 支持 MiniMax / Kimi 大模型辅助抽取
- 支持断点续跑，适合大批量 PDF
- 输出中文汇总表、指标明细、候选表报告和人工修正模板
- 提供 Streamlit 网页界面，非技术用户也能操作

快速启动：

```bash
python3 -m pip install -r requirements.txt
python3 -m streamlit run app.py
```

Windows：

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

---

## 使用说明

这个工具在本机运行，用于两类任务：

1. 从上市公司年报/季报 PDF 中抽取分产品经营数据  
   例如营业收入、营业成本、毛利率、销售量、生产量、库存量、产能。

2. 通过 AkShare 采集 A 股三大财务报表  
   包括资产负债表、利润表、现金流量表，可选择年报、一季报、半年报、三季报。

推荐普通用户使用网页工具，不需要记命令。

---

## 1. 安装

进入项目目录：

```bash
cd /Users/3body/Documents/huoran
```

安装依赖：

```bash
python3 -m pip install -r requirements.txt
```

Windows 用户使用：

```powershell
cd 你的项目路径\huoran
python -m pip install -r requirements.txt
```

---

## 2. 启动网页工具

Mac：

```bash
cd /Users/3body/Documents/huoran
python3 -m streamlit run app.py
```

Windows：

```powershell
cd 你的项目路径\huoran
python -m streamlit run app.py
```

启动后浏览器打开：

```text
http://localhost:8501
```

如果网页没有自动打开，可以手动复制上面的地址到浏览器。

---

## 3. 网页功能说明

网页顶部有两个功能页：

```text
PDF 分产品经营数据
A股三大财报采集
```

### PDF 分产品经营数据

用于处理年报/季报 PDF，抽取分产品口径下的经营数据。

适合抽取：

- 营业收入
- 营业成本
- 毛利率
- 营业收入同比增减
- 营业成本同比增减
- 销售量
- 生产量
- 库存量
- 产能

### A股三大财报采集

用于通过 AkShare 采集结构化三大财报。

适合采集：

- 资产负债表
- 利润表
- 现金流量表

注意：这个功能采集的是结构化财务报表，不是年报 PDF 附注、管理层讨论或经营数据。

---

## 4. PDF 分产品经营数据操作流程

### 第一步：选择 PDF

有两种方式：

1. 填写文件夹路径  
   适合批量处理很多 PDF。

2. 上传 PDF 文件  
   适合少量文件测试，直接选择或拖入 PDF。

建议批量 PDF 放在：

```text
reports/2025_annual/
```

示例：

```text
reports/
  2025_annual/
    001201_东瑞股份_2025年报.pdf
    000725_京东方_2025年报.pdf
```

Windows 路径示例：

```text
C:\Users\你的用户名\Documents\huoran\reports\2025_annual
```

### 第二步：设置报告信息

选择或填写：

```text
报告年度：例如 2025
报告类型：年报 / 一季报 / 半年报 / 三季报
任务名称/批次名称：例如 2025年报_化工样本_第一批
```

任务名称用于区分不同批次的输出文件夹。

例如任务名称填写：

```text
2025年报_化工样本_第一批
```

结果会放到类似下面的目录：

```text
data/product_metrics/2025年报_化工样本_第一批/
```

建议同一批任务中断续跑时，不要修改任务名称，否则会生成新的输出目录。

### 第三步：选择提取模式

有三种模式：

```text
快速
MiniMax增强 / Kimi增强
高精度
```

正式批量生产推荐用：

```text
高精度
```

高精度模式会先用本地规则定位和抽取，再让大模型复核疑似目标表。  
这样速度会慢一些、会消耗 token，但完整性和稳定性更好。

只有做速度测试、调试文件夹、或者想先快速看一眼结果时，才建议使用“快速”。

模式说明：

- 快速：不调用大模型，只适合初筛或速度测试
- MiniMax增强 / Kimi增强：规则先抽，规则没有抽出的目标表再调用大模型
- 高精度：目标表会交给大模型复核，完整性最好，适合正式生产

每份 PDF 最多调用大模型表数建议：

```text
常规年报：8-12
复杂年报：12-20
只做测试：2-4
```

工具只会发送疑似目标表格文本，不会把整份 PDF 发给大模型。

### 第四步：点击开始提取

点击：

```text
开始提取 PDF 数据
```

运行时会显示：

```text
当前 PDF
候选表
大模型调用次数
已抽指标数
已续跑跳过数量
最近事件
```

### 中断后怎么续跑

PDF 抽取默认开启断点续跑。

每完成一份 PDF，工具会在输出目录下写入一个检查点：

```text
data/product_metrics/任务名称/_checkpoints/
```

如果处理 2000 份 PDF 时中途断电、网络中断、电脑休眠、网页关闭，已经完成的 PDF 不会丢。

重新启动网页工具后：

1. 选择同一批 PDF
2. 使用同一个任务名称，或同一个输出文件夹
3. 保持“断点续跑”开启
4. 再次点击“开始提取 PDF 数据”

工具会自动跳过已经完成的 PDF，只继续处理没完成的 PDF。

注意：

- 正在处理中的那一份 PDF 如果中断，通常会从头重跑这一份
- 已经完成并写入 `_checkpoints` 的 PDF 会跳过
- 运行过程中，汇总 CSV 会按设置的间隔刷新，默认每 10 份刷新一次
- 最终完成时会重新生成完整的汇总表、明细表和复核表

如果你想完全重跑所有 PDF，可以关闭网页里的“断点续跑”，或者命令行加：

```bash
--no-resume
```

---

## 5. PDF 抽取结果怎么看

结果默认输出到：

```text
data/product_metrics/任务名称/
```

重点看这三个文件：

```text
analysis_summary_cn.csv
metric_details_cn.csv
review.csv
candidate_report_cn.csv
manual_correction_template.csv
```

### analysis_summary_cn.csv

中文汇总表，推荐优先看这个。

一行代表：

```text
公司 + 产品/项目 + 来源表类型
```

主要字段：

- 股票代码
- 公司名称
- 报告年度
- 报告类型
- 来源表类型
- 产品/项目原文名称
- 产品标准名称
- 营业收入
- 营业成本
- 毛利率
- 销售量
- 生产量
- 库存量
- 产能
- PDF页码

### metric_details_cn.csv

中文指标明细表。

一行代表一个具体指标，例如：

```text
东瑞股份 / 生猪 / 营业收入 / 2,056,236,544.28 / 元
东瑞股份 / 养殖行业 / 销售量 / 147.74 / 万头
```

适合追踪每一个数字到底是什么字段。

### review.csv

复核候选表。

这里放的是：

```text
看起来像目标表，但当前规则没有抽出的候选表
```

如果怀疑有漏抽，先看这个文件。

### candidate_report_cn.csv

候选表处理报告。

一行代表工具发现的一张候选表，适合批量质检：

- 这张表是不是目标候选
- 是否调用大模型
- 规则抽出了多少指标
- 大模型抽出了多少指标
- 最终是否进入结果
- 如果没有进入结果，原因是什么

正式批量跑几百、几千份时，建议重点看这个文件。  
它能帮助判断是 PDF 没披露、表格没识别到、规则没覆盖，还是模型失败。

### manual_correction_template.csv

人工修正模板。

如果产品标准名不符合你的分析口径，可以修改这个文件：

```text
enabled：改成 true
corrected_product_standard_name：填你想要的标准名称
```

下次使用同一个输出文件夹续跑或重新导出时，工具会自动应用这些修正。

如果你想维护一份长期通用修正规则，也可以在项目根目录新建：

```text
manual_corrections.csv
```

字段格式和 `manual_correction_template.csv` 保持一致。

---

## 6. 关于合并口径

默认策略是：

```text
原始披露口径优先，不强行合并
```

例如：

```text
显示器件业务
TFT-LCD
AMOLED
```

会分别保留，不会强行合成一行。

结果里用：

```text
来源表类型
```

区分数据来自：

```text
分产品收入成本表
产销量/产能表
```

这样后续可以自行判断是否合并。

---

## 7. 大模型配置

快速模式不需要配置大模型。

如果要使用增强或高精度模式，可以在网页的：

```text
PDF 分产品经营数据 -> 高级设置
```

里选择：

```text
MiniMax
Kimi
```

然后填写对应 API Key，点击：

```text
保存大模型配置
```

API Key 会保存在本机：

```text
.env
```

不会写入结果表。

默认模型：

```text
MiniMax：MiniMax-M2.7-highspeed
Kimi：kimi-k2.6
```

也可以手工创建配置文件：

```bash
cp .env.example .env
```

然后编辑 `.env`。

---

## 8. 产品名和公司名维护

有两个长期维护表。

### product_taxonomy.csv

产品名归一化词表。

例如：

```text
半导体显示器件 -> 显示面板
生猪 -> 生猪养殖
饲料加工行业 -> 饲料加工
```

遇到新的产品叫法，可以继续补充。

### company_mapping.csv

公司代码和公司名补全表。

例如：

```text
600507 -> 方大特钢
000100 -> TCL科技
000725 -> 京东方A
```

如果 PDF 文件名不规范，程序会用这个表补齐公司信息。

---

## 9. 页码说明

结果里的字段叫：

```text
PDF页码
```

它表示 PDF 文件的物理页序号，从第 1 页开始数。

注意：  
PDF页码不一定等于年报页面底部印刷页码，因为封面、目录等页面也会占 PDF 页。

---

## 10. A股三大财报采集操作流程

打开网页中的：

```text
A股三大财报采集
```

设置：

```text
会计年度
报告期：年报 / 一季报 / 半年报 / 三季报
输出文件夹
并发数
断点续跑
```

建议先填小样本股票代码测试：

```text
600519 000001
```

确认没问题后，再清空小样本代码，跑全 A 股。

输出文件示例：

```text
2025_annual_balance.csv
2025_annual_income.csv
2025_annual_cashflow.csv
```

一季报示例：

```text
2025_q1_balance.csv
2025_q1_income.csv
2025_q1_cashflow.csv
```

---

## 11. 命令行用法

网页工具适合普通使用。  
如果需要命令行，也可以直接运行。

### PDF 分产品抽取

```bash
python3 run_extract.py \
--pdf-dir reports/2025_annual \
--year 2025 \
--report-type annual \
--precision fast \
--out-dir data/product_metrics/2025_annual \
--quiet
```

### 检查大模型连接

```bash
python3 run_extract.py --check-llm --year 2025 --report-type annual
```

### A股三大财报采集

年报：

```bash
python3 collect_a_share_2025_financials.py \
--year 2025 \
--period annual \
--workers 4 \
--resume
```

一季报：

```bash
python3 collect_a_share_2025_financials.py \
--year 2025 \
--period q1 \
--workers 4 \
--resume
```

报告期参数：

```text
annual  年报
q1      一季报
half    半年报
q3      三季报
```

---

## 12. 迁移给别人使用

把整个项目文件夹发给对方即可，但不要包含你的：

```text
.env
```

因为里面可能有 API Key。

对方需要保留这些文件：

```text
app.py
run_extract.py
collect_a_share_2025_financials.py
product_extractor/
requirements.txt
.env.example
product_taxonomy.csv
company_mapping.csv
README.md
```

对方安装依赖后运行：

```bash
python3 -m streamlit run app.py
```

Windows 使用：

```powershell
python -m streamlit run app.py
```

---

## 13. 常见问题

### localhost:8501 打不开

通常是网页工具还没启动。

先运行：

```bash
python3 -m streamlit run app.py
```

再打开：

```text
http://localhost:8501
```

### 终端里直接输入 CSV 路径报 permission denied

不要直接执行 CSV 文件。

打开文件用：

```bash
open data/product_metrics/2025_annual/analysis_summary_cn.csv
```

Windows 可以在文件夹中双击打开 CSV。

### 快速模式为什么 MiniMax 调用次数是 0

这是正常的。

快速模式完全本地处理，不调用大模型。

### 什么时候用增强或高精度模式

正式生产建议直接使用高精度模式。  
如果只是想节省 token，可以先用增强模式；增强模式会优先使用本地规则，只把规则没有抽出的目标候选表交给大模型。

快速模式只建议用于速度测试或初筛。

### AkShare 采集很慢

全 A 股三张表请求量很大，属于正常情况。

建议：

```text
先跑小样本
开启断点续跑
并发数设置 2-4
失败后重新运行
```

### NotOpenSSLWarning 是否影响使用

通常不影响。  
它是系统 Python SSL 库版本提示，不是程序错误。

---

## 14. 数据边界

PDF 分产品工具抽取的是年报/季报 PDF 中的分产品经营表格和相关经营指标。

AkShare 功能采集的是结构化三大财务报表。

两者不是同一类数据：

```text
PDF 分产品经营数据：产品、收入、成本、销量、产量、库存量、产能
AkShare 三大财报：资产负债表、利润表、现金流量表
```

建议根据用途分别使用。

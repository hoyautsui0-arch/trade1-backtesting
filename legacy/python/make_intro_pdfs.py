from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
CN_FONT = Path(r"C:\Windows\Fonts\simhei.ttf")
EN_FONT = Path(r"C:\Windows\Fonts\arial.ttf")
EN_BOLD = Path(r"C:\Windows\Fonts\arialbd.ttf")


class IntroPDF(FPDF):
  def __init__(self, lang: str):
    super().__init__(format="A4")
    self.lang = lang
    self.set_auto_page_break(auto=True, margin=18)
    if lang == "zh":
      self.add_font("Body", "", str(CN_FONT))
      self.add_font("Body", "B", str(CN_FONT))
    else:
      self.add_font("Body", "", str(EN_FONT))
      self.add_font("Body", "B", str(EN_BOLD))

  def header(self) -> None:
    self.set_font("Body", "B", 10)
    self.set_text_color(90, 90, 90)
    title = (
      "Trade 1 项目介绍"
      if self.lang == "zh"
      else "Trade 1 Project Introduction"
    )
    self.cell(0, 8, title, align="R")
    self.ln(4)
    self.set_draw_color(200, 200, 200)
    self.line(10, self.get_y(), 200, self.get_y())
    self.ln(6)

  def footer(self) -> None:
    self.set_y(-15)
    self.set_font("Body", "", 9)
    self.set_text_color(120, 120, 120)
    self.cell(0, 8, f"{self.page_no()}", align="C")

  def h1(self, text: str) -> None:
    self.set_font("Body", "B", 18)
    self.set_text_color(20, 40, 70)
    self.multi_cell(0, 10, text)
    self.ln(2)

  def h2(self, text: str) -> None:
    self.ln(2)
    self.set_font("Body", "B", 13)
    self.set_text_color(30, 60, 100)
    self.multi_cell(0, 8, text)
    self.ln(1)

  def p(self, text: str) -> None:
    self.set_font("Body", "", 11)
    self.set_text_color(30, 30, 30)
    self.multi_cell(0, 6.5, text)
    self.ln(1.5)

  def bullet(self, items: list[str]) -> None:
    self.set_font("Body", "", 11)
    self.set_text_color(30, 30, 30)
    for item in items:
      x = self.l_margin
      self.set_x(x)
      self.multi_cell(0, 6.5, f"- {item}")
      self.ln(0.5)
    self.ln(1)


def build_zh(path: Path) -> None:
  pdf = IntroPDF("zh")
  pdf.add_page()
  pdf.h1("区块链锚定的多策略回测框架")
  pdf.p(
    "一句话说明：我们在电脑上用历史行情做投资策略回测，"
    "再把关键材料的“指纹”（哈希）登记到区块链上。"
    "这样别人可以核对：结果有没有被偷偷改过，以及同一套材料能不能重新算出同样的结果。"
  )

  pdf.h2("1. 这个项目要解决什么问题？")
  pdf.p(
    "量化回测通常发生在链下：数据很大，计算也复杂。"
    "如果只把最终收益数字发给别人，很难证明过程没有被篡改。"
  )
  pdf.p(
    "本项目的做法是：大数据和计算仍留在链下；"
    "区块链只保存实验编号和几份关键文件的哈希指纹。"
    "就像给实验报告盖一个不可轻易伪造的邮戳。"
  )

  pdf.h2("2. 我们做了什么？")
  pdf.bullet(
    [
      "用 BTC、ETH 近一年日线，跑三种简单策略：均线交叉、动量、均值回归；并与等资金组合、买入持有对比。",
      "把数据、代码、参数、成交日志、绩效打包成标准实验包，并计算 SHA-256。",
      "用 Solidity 智能合约 ExperimentRegistry 在本地链登记这些哈希。",
      "提供验证工具：材料被改、缺文件时能发现；另做一次“重跑复现”检查。",
      "提供 HTML 看板和 Streamlit 页面，方便展示结果与验收状态。",
    ]
  )

  pdf.h2("3. 系统怎么运转？（通俗版）")
  pdf.p(
    "行情 CSV → 回测引擎 → 标准实验包 → 计算哈希 → 智能合约登记 → "
    "验证是否一致 / 是否被改 → 图表与看板展示。"
  )
  pdf.p(
    "注意：区块链上不存放完整行情或净值曲线，只存指纹和必要元数据，"
    "这样既便宜，又能保留可核对性。"
  )

  pdf.h2("4. 回测规则（尽量说人话）")
  pdf.bullet(
    [
      "当天收盘后产生买卖信号，第二天收盘再成交，避免“用今天的收盘价假装当天就成交”。",
      "第一天先持有现金。",
      "买卖按换手收取 0.1% 手续费。",
      "组合策略：三个子策略各拿相同初始资金，再把净值平均，得到 equal_mix。",
    ]
  )

  pdf.h2("5. 目前验收结果（本地）")
  pdf.bullet(
    [
      "哈希与链上记录一致：通过",
      "篡改检测（改日志/参数/数据、缺文件）：通过",
      "冻结数据后重新跑一遍，结果一致：通过",
      "公开测试网 Sepolia：脚本已准备好；未配置密钥时会跳过，不影响本地演示",
    ]
  )

  pdf.h2("6. 怎么演示？")
  pdf.p("终端 1：npx hardhat node")
  pdf.p("终端 2：powershell -ExecutionPolicy Bypass -File python\\demo_acceptance.ps1")
  pdf.p("然后打开 python/output/index.html，或运行 Streamlit 页面。")

  pdf.h2("7. 重要边界（避免误解）")
  pdf.bullet(
    [
      "哈希一致只说明“和登记版本相同”，不等于策略一定赚钱，也不等于数据来源绝对真实。",
      "可复现重跑与哈希检查是两件不同的事，需要分开看。",
      "本项目不做真钱交易、高频、衍生品或生产级去中心化交易所。",
    ]
  )

  pdf.h2("8. 主要文件")
  pdf.bullet(
    [
      "python/：回测、打包、验证、展示",
      "contracts/ExperimentRegistry.sol：登记合约",
      "python/COURSE_REPORT.md：更详细的课程报告草稿",
      "python/SUBMISSION_CHECKLIST.md：提交前检查清单",
    ]
  )

  pdf.ln(4)
  pdf.p("成员（项目书）：ZHENG Yaoxian、CHEN Yulang、TSUI Ho Yau")
  pdf.p("文档生成用途：向非技术读者快速介绍本仓库已实现内容。")

  OUT.mkdir(parents=True, exist_ok=True)
  pdf.output(str(path))


def build_en(path: Path) -> None:
  pdf = IntroPDF("en")
  pdf.add_page()
  pdf.h1("Blockchain-Anchored Multi-Strategy Backtesting")
  pdf.p(
    "In one sentence: we backtest simple trading strategies on historical prices on a normal computer, "
    "then register cryptographic fingerprints (hashes) of the key experiment files on a blockchain. "
    "Others can later check whether the package was tampered with, and whether the same inputs reproduce the same outputs."
  )

  pdf.h2("1. What problem are we solving?")
  pdf.p(
    "Quantitative backtests usually happen off-chain because datasets are large and computation is heavy. "
    "If someone only shares a final return number, it is hard to prove the process was not edited afterward."
  )
  pdf.p(
    "Our approach keeps big data and computation off-chain. "
    "The blockchain stores only an experiment id and hashes of key artifacts—like a tamper-evident stamp for the experiment package."
  )

  pdf.h2("2. What did we build?")
  pdf.bullet(
    [
      "BTC/ETH daily backtests for moving-average crossover, momentum, and mean-reversion, plus an equal-capital mix and buy-and-hold.",
      "A standard experiment package with data, code, params, trade logs, metrics, dependency versions, and a SHA-256 manifest.",
      "A Solidity contract, ExperimentRegistry, that records those hashes on a local Hardhat chain.",
      "Verification tools for hash checks, tamper localization, missing-file errors, and a separate re-run reproducibility check.",
      "An HTML dashboard and a Streamlit viewer for demos.",
    ]
  )

  pdf.h2("3. How does the system work?")
  pdf.p(
    "Price CSV -> backtest engine -> experiment package -> hashes -> smart-contract registration -> "
    "verify consistency / detect tampering -> charts and dashboards."
  )
  pdf.p(
    "The chain does not store full price histories or equity curves—only fingerprints and lightweight metadata."
  )

  pdf.h2("4. Backtest rules in plain language")
  pdf.bullet(
    [
      "Signals are computed at today's close and traded at the next day's close (no same-day fill).",
      "Day one starts in cash.",
      "A 0.1% fee is charged on turnover.",
      "The portfolio mix gives equal initial capital to three strategy sub-accounts, then averages their equity curves.",
    ]
  )

  pdf.h2("5. Current acceptance status (local)")
  pdf.bullet(
    [
      "On-chain hashes match the local package: pass",
      "Tamper detection (logs / params / data / missing file): pass",
      "Frozen-data re-execution matches saved metrics and equity: pass",
      "Sepolia public-testnet anchoring: scripts ready; skipped when credentials are absent",
    ]
  )

  pdf.h2("6. How to demo")
  pdf.p("Terminal 1: npx hardhat node")
  pdf.p("Terminal 2: powershell -ExecutionPolicy Bypass -File python\\demo_acceptance.ps1")
  pdf.p("Then open python/output/index.html, or launch the Streamlit app.")

  pdf.h2("7. Important boundaries")
  pdf.bullet(
    [
      "Hash equality proves match to the registered version—not that the strategy is profitable or that the data source is absolute truth.",
      "Reproducibility and hash consistency are separate checks and should be reported separately.",
      "No real-money trading, HFT, derivatives, or production DEX execution.",
    ]
  )

  pdf.h2("8. Key paths")
  pdf.bullet(
    [
      "python/: backtest, packaging, verification, UI",
      "contracts/ExperimentRegistry.sol: registry contract",
      "python/COURSE_REPORT.md: longer course-report draft",
      "python/SUBMISSION_CHECKLIST.md: submission checklist",
    ]
  )

  pdf.ln(4)
  pdf.p("Members (from project brief): ZHENG Yaoxian, CHEN Yulang, TSUI Ho Yau")
  pdf.p("Purpose of this PDF: a plain-language overview of what this repository already implements.")

  OUT.mkdir(parents=True, exist_ok=True)
  pdf.output(str(path))


if __name__ == "__main__":
  zh = OUT / "Trade1_Project_Intro_ZH.pdf"
  en = OUT / "Trade1_Project_Intro_EN.pdf"
  build_zh(zh)
  build_en(en)
  print(zh)
  print(en)

from __future__ import annotations

import html
import json
from pathlib import Path

from backtest import ROOT
from fetch_prices import load_meta
from package_experiment import EXPERIMENTS

OUTPUT = ROOT / "output"


def _badge(ok: bool, yes: str, no: str) -> str:
  color = "#1b7f4e" if ok else "#b42318"
  text = yes if ok else no
  return (
    f'<span style="background:{color};color:#fff;padding:4px 10px;'
    f'border-radius:999px;font-size:13px;margin-right:8px">{html.escape(text)}</span>'
  )


def write_dashboard(summary: dict) -> Path:
  OUTPUT.mkdir(parents=True, exist_ok=True)
  hashes_path = EXPERIMENTS / "hashes.json"
  hashes = json.loads(hashes_path.read_text(encoding="utf-8")) if hashes_path.exists() else {}
  meta = summary.get("data") or load_meta()
  sepolia = summary.get("sepolia", "local Hardhat only")
  if isinstance(sepolia, dict):
    sepolia_text = sepolia.get("status", "")
    if sepolia.get("registerTx"):
      sepolia_text += f" tx={sepolia['registerTx']}"
  else:
    sepolia_text = str(sepolia)
  exp_id = html.escape(str(summary.get("experimentId") or hashes.get("experimentId", "")))
  tamper_detail = html.escape(str(summary.get("tamperDetail", "")))
  rows = "".join(
    f"<tr><th>{html.escape(k)}</th><td><code>{html.escape(str(v))}</code></td></tr>"
    for k, v in hashes.items()
  )
  page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>Trade 1 experiment dashboard</title>
  <style>
    body {{ font-family: "Segoe UI", sans-serif; margin: 32px; color: #1a1a1a; background: #f6f7f9; }}
    main {{ max-width: 1100px; margin: 0 auto; background: #fff; padding: 28px 32px; border-radius: 12px; box-shadow: 0 8px 24px rgba(0,0,0,.06); }}
    h1 {{ margin-top: 0; }}
    img {{ width: 100%; border: 1px solid #e5e7eb; border-radius: 8px; }}
    table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
    th, td {{ border-bottom: 1px solid #eee; padding: 8px 6px; text-align: left; vertical-align: top; }}
    th {{ width: 160px; color: #555; }}
    code {{ word-break: break-all; }}
    .muted {{ color: #666; }}
  </style>
</head>
<body>
<main>
  <h1>Trade 1 · 回测锚定看板</h1>
  <p class="muted">链下计算，链上只存哈希。用于展示策略结果、可复现性和篡改检测。</p>
  <p>
    {_badge(bool(summary.get("cleanMatch")), "实验包与链上一致", "链上比对失败")}
    {_badge(bool(summary.get("tamperDetected")), "日志篡改可检出", "未能检出篡改")}
    {_badge(bool(summary.get("reproducible")), "冻结数据可复现重跑", "复现不一致")}
    {_badge(bool(summary.get("tamperMatrixOk", True)), "篡改矩阵通过", "篡改矩阵失败")}
  </p>
  <h2>数据窗口</h2>
  <p>来源 <strong>{html.escape(str(meta.get("source", "")))}</strong>，
     {html.escape(str(meta.get("start", "")))} → {html.escape(str(meta.get("end", "")))}，
     {html.escape(str(meta.get("n_rows", "")))} 日。</p>
  <h2>策略净值 / 回撤</h2>
  <p><img src="equity.png" alt="equity and drawdown" /></p>
  <h2>绩效表</h2>
  <p><img src="performance_table.png" alt="performance table" /></p>
  <h2>链上锚定</h2>
  <table>
    <tr><th>Experiment</th><td><code>{exp_id}</code></td></tr>
    <tr><th>Registry</th><td><code>{html.escape(str(summary.get("registry", "")))}</code></td></tr>
    <tr><th>Tx</th><td><code>{html.escape(str(summary.get("registerTx", "")))}</code></td></tr>
    <tr><th>Sepolia</th><td><code>{html.escape(sepolia_text)}</code></td></tr>
    <tr><th>Tamper detail</th><td><code>{tamper_detail}</code></td></tr>
    {rows}
  </table>
  <p class="muted">标准实验包目录：python/experiments/{exp_id}/ （含 data、code、params.json、trades.csv、metrics.json、equity_curve.csv、manifest.json）</p>
</main>
</body>
</html>
"""
  path = OUTPUT / "index.html"
  path.write_text(page, encoding="utf-8")
  return path

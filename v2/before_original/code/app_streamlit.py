from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
EXPERIMENTS = ROOT / "experiments"
OUTPUT = ROOT / "output"

st.set_page_config(page_title="Trade 1 Experiment Viewer", layout="wide")
st.title("Trade 1 · 实验查看与验证状态")
st.caption("读取本地实验包与验收证据；登记在命令行完成，本页以查询与本地校验为主。")


def list_experiments() -> list[str]:
  if not EXPERIMENTS.exists():
    return []
  return sorted(
    p.name for p in EXPERIMENTS.iterdir() if p.is_dir() and (p / "params.json").exists()
  )


def load_json(path: Path) -> dict | list:
  if not path.exists():
    return {}
  return json.loads(path.read_text(encoding="utf-8"))


exps = list_experiments()
if not exps:
  st.warning("还没有实验包。先运行：python run_prototype.py")
  st.stop()

choice = st.selectbox("选择实验", exps)
exp_dir = EXPERIMENTS / choice
summary = load_json(EXPERIMENTS / "prototype_summary.json")
evidence = load_json(EXPERIMENTS / "acceptance_evidence.json")

c1, c2, c3, c4 = st.columns(4)
c1.metric("实验编号", choice)
c2.metric("链上比对", "通过" if summary.get("cleanMatch") else "未知/失败")
c3.metric("篡改检测", "可检出" if summary.get("tamperDetected") else "未知")
c4.metric("可复现", "通过" if summary.get("reproducible") else "未知/失败")

st.subheader("验收证据")
if evidence:
  e1, e2, e3 = st.columns(3)
  e1.write("哈希一致：" + ("OK" if evidence.get("hash_consistency", {}).get("ok") else "FAIL"))
  e2.write("篡改检测：" + ("OK" if evidence.get("tamper_detection", {}).get("ok") else "FAIL"))
  e3.write("可复现重跑：" + ("OK" if evidence.get("re_execution", {}).get("ok") else "FAIL"))
  matrix = evidence.get("tamper_matrix") or {}
  if matrix:
    st.write("篡改矩阵：" + ("OK" if matrix.get("ok") else "FAIL"))
    st.json(matrix.get("cases", []))
else:
  st.info("尚无 acceptance_evidence.json，请先跑 run_prototype.py")

st.subheader("本地校验（不连链）")
col_a, col_b = st.columns(2)
with col_a:
  if st.button("检查 manifest"):
    from verify import manifest_checks

    st.json(manifest_checks(choice))
with col_b:
  if st.button("重跑 reproduce"):
    from reproduce import reproduce

    st.json(reproduce(choice))

params = load_json(exp_dir / "params.json")
metrics = pd.read_json(exp_dir / "metrics.json")
equity = pd.read_csv(exp_dir / "equity_curve.csv", parse_dates=["date"], index_col="date")
manifest = load_json(exp_dir / "manifest.json")
onchain = load_json(exp_dir / "onchain_hashes.json")
deps = load_json(exp_dir / "deps.json")

st.subheader("净值曲线")
st.line_chart(equity)

st.subheader("绩效")
st.dataframe(metrics, use_container_width=True)

st.subheader("参数与数据窗口")
st.json(params)

if deps:
  st.subheader("依赖版本 (deps.json)")
  st.json(deps)

st.subheader("链上凭证 / 哈希")
st.write(
  {
    "registry": summary.get("registry"),
    "registerTx": summary.get("registerTx"),
    "sepolia": summary.get("sepolia"),
    **(onchain if isinstance(onchain, dict) else {}),
  }
)

st.subheader("manifest 文件清单")
st.json(manifest.get("files", {}) if isinstance(manifest, dict) else {})

equity_png = OUTPUT / "equity.png"
if equity_png.exists():
  st.subheader("展示图")
  st.image(str(equity_png))

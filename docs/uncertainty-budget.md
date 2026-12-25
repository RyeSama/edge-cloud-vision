# 不确定度预算门限与端云三组消融

这是 v0.7.0 的研究/工程接口，目标不是再加一个分类阈值，而是把云端调用条件改成**测量不确定度是否超出预算**。

## 1. 判定对象

一次 trial 包含：

- 端侧测量值 `edge_value_mm`，标准不确定度 `edge_u_mm`（k=1）；
- 语义置信度 `confidence`（只作为可选辅助门，不是本方法的唯一判据）；
- 金标准 `true_mm`（只用于离线评价）；
- 云端复核后的第二次测量 `cloud_value_mm` / `cloud_u_mm`；
- 端侧与云端延迟 `edge_latency_ms` / `cloud_latency_ms`。

预算定义为：

```text
U_expanded = k * edge_u_mm
budget_ok = U_expanded <= budget_limit_mm
```

默认 `k=2`，`budget_limit_mm` 由实验者按零件公差和测量系统能力预先声明，例如 `0.10 mm`。它不是从数据里“调”出来的门限，而是测量系统的验收要求。

## 2. 判定规则

`BudgetGate` 的顺序：

1. 点估计在公差外 → `reject`；
2. `k * edge_u_mm > budget_limit_mm` → `cloud_review`（不确定度超预算）；
3. 如果设置了 `confidence_floor` 且置信度低于它 → `cloud_review`（可选）；
4. `value ± k*u` 跨越公差边界 → `cloud_review`（保护带重叠）；
5. 其余 → `accept`。

与 v0.4 的区别：v0.4 问“分类置信度够不够高”；本方法问“这次毫米测量的不确定度是否满足预算”。LLM 不负责编造毫米值；云端复核必须是第二次测量或更高分辨率的重测，LLM 最多处理语义歧义。

## 3. 三组消融

`scripts/run_uncertainty_budget.py` 对同一批 trial 跑三组：

| 方法 | 何时调用云端 | 说明 |
|---|---|---|
| `fixed_confidence` | `confidence < 0.90` | 当前常见的置信度门限基线 |
| `uncertainty_budget` | `k*u > budget` 或保护带重叠 | 本文方法 |
| `cloud_only` | 总是 | 成本/延迟上界参照 |

指标：

- `MAE`、`RMSE`：最终采用值（端侧值或云端重测值）相对 `true_mm` 的误差；
- `cloud_call_rate`：云端调用比例；
- `mean_latency_ms`、`p95_latency_ms`：端侧延迟 + 调用云端时的云端延迟；
- `within_tolerance_rate`：最终值落在公差内的比例。

## 4. 真实数据 CSV

```csv
trial_id,condition,true_mm,edge_value_mm,edge_u_mm,confidence,cloud_value_mm,cloud_u_mm,edge_latency_ms,cloud_latency_ms
```

表头模板在 `docs/examples/uncertainty-budget-template.csv`。复制到 `data/budget-test.csv` 后填入真实记录；`data/` 不提交 Git。

要求：

- `true_mm` 来自卡尺/量块/三坐标等外部基准，不是模型自己的预测；
- `cloud_value_mm` 来自第二次独立测量（例如更高分辨率重拍/重测），不是 LLM 生成的数字；
- 标定集和测试集按零件或场景切分，不能同一张图同时出现；
- 每个条件至少 20–30 次重复；`trial_id` 唯一；
- 记录相机、镜头、标定日期、光照、距离、曝光、操作员。

运行：

```bash
python scripts/run_uncertainty_budget.py \
  --input data/budget-test.csv \
  --target-mm 50 --lower-mm 49.9 --upper-mm 50.1 \
  --budget-mm 0.10 --k 2 --confidence-threshold 0.90 \
  --out research/results/budget-ablation
```

输出 `ablation.json` 和 `ablation.md`。

## 5. 当前证据边界

- 仓库目前没有真实卡尺/量块测量 CSV，因此没有可对外声称的真实 MAE/RMSE。
- `tests/test_budget_gate.py` 只用小型合成 trial 验证规则、调用率和指标计算，不是精度证据。
- 真实工业图像/芯片检测数据接入时，语义标签与毫米真值必须分别记录；不能把公开缺陷分类数据集当作毫米测量真值。
- 这是一套可复现实验接口，不是安全 PLC，也不是出厂精度声明。

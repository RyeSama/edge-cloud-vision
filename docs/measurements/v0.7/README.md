# v0.7.0 不确定度预算门限：真实数据状态

当前状态：**方法与实验接口已实现，真实毫米测量数据尚未采集**。

- 规则实现在 `src/ecvision/acceptance/budget.py`；
- 三组消融脚本：`scripts/run_uncertainty_budget.py`；
- 数据协议：`docs/uncertainty-budget.md`；
- 小型合成测试只验证判定与计算，不产生精度结论。

## 需要补的真实实验

1. 固定 USB 相机、锁定曝光/对焦；
2. 打印棋盘格并固定在刚性板，标定内参；
3. 用卡尺/量块/三坐标量取 3–5 个标准尺寸作为 `true_mm`；
4. 同一零件做端侧重测与云端高分辨率重测，记录 `edge_value_mm`、`edge_u_mm`、`cloud_value_mm`、`cloud_u_mm`；
5. 记录每次的端侧/云端延迟和条件；
6. 将 CSV 交给 `scripts/run_uncertainty_budget.py`，把结果写到本目录。

在真实 CSV 生成前，不填写 MAE/RMSE，也不把合成值写成实验结论。

# 模型维护与适配手册

本手册回答一个问题：**数据变了、字段变了、人换了（包括换 AI 助手），模型这套
东西怎么改、怎么验收**。与《扩展接入指南》（extension-and-realtime-guide.md，
管新工序/新模板）配套，本篇专管"模型资产"本身。

---

## 一、模型资产长什么样（契约）

每个模型 = 两个文件，放在 `ml/models/`，随 Git 流转：

```
{工序key}_{时域}s_v{日期}-{当日序号}.joblib   # 模型本体（sklearn 管线）
{工序key}_{时域}s_v{日期}-{当日序号}.json     # 元数据（人和 AI 都读这个）
例：drying_60s_v20260726-2.joblib / .json
```

元数据字段逐个说明（改动模型的人必须先读懂它）：

| 字段 | 含义 |
|---|---|
| `algo` | 当选算法（ridge / hgbdt），由留一批次交叉验证胜出者决定 |
| `target` | 预测目标测点列名 |
| `target_type: delta` | 模型预测的是"t+h 相对当前的增量"，不是绝对值；推理时用 `当前值 + 增量` 还原 |
| `feature_style: level-invariant` | 特征全部水平不变式化（差分/异常量），消除批次间稳态差 |
| `features` | 训练期特征清单（列名列表）——**推理时按此清单对齐输入** |
| `train_batches` / `train_rows` | 训练用了哪些批次、多少样本，可追溯 |
| `cv_mae_best` / `cv_mae_persistence` / `cv_skill_pct` | 留一批次交叉验证成绩；技能分>0 表示打赢基线 |
| `version` | 版本号；`load_latest` 按文件名排序取最新 |

加载与推理的唯一入口：`ml/closed_loop/model_store.py`
（`load_latest(工序key, 时域秒)` + `StoredModel.predict_aligned(特征表)`）。

---

## 二、为什么大多数字段变化"不用改任何代码"（自适配机制）

推理时 `predict_aligned` 按 `features` 清单**按列名对齐**输入：

- 新数据**缺少**训练期的某列 → 该列按缺失填充（HGBDT 原生支持缺失；Ridge
  管线内置中位数填充器），模型继续可用，仅损失该特征的信息量；
- 新数据**多出**训练期没有的列 → 自动忽略；
- 训练时特征池来自"数据里实际存在的列"自动构造（滞后/滑窗/异常量），
  **重训一次，新字段自动进入特征池**，无需登记。

结论：字段增删改的标准处置 = **什么代码都不改，攒 2 个以上新格式批次后在
页面点一次"训练模型"**，交叉验证技能分为正即可发布。

---

## 三、四种常见变化的处置手册（附给 AI 的提示词）

### 1) 新增测点字段
不改代码。重训后新字段自动纳入。验收：新版本 `cv_skill_pct` 不低于旧版。

### 2) 测点改名（如"筒壁温度"改为"滚筒壁温"）
效果等价于"旧列缺失 + 新列新增"，旧模型仍能跑但少一个特征。处置：重训。
> 给 AI：数采侧把列 `<旧名>` 改为 `<新名>`，无需改代码；请用归档中含新列名的
> 批次（≥2 个）调用 `POST /api/forecast/train?processKey=<key>` 重训，并对比
> 新旧版本元数据的 cv_skill_pct，新版不劣于旧版即保留，否则删除新版文件回退。

### 3) 目标测点变更 / 换预测目标（如从含水率换成温度）
唯一需要改配置的场景：改 `ml/closed_loop/real_data.py` 中该工序 `ProcessSpec`
的 `target`（及 `target_range`、`alert_band`，单位随新目标量），Java 侧
`BusinessProcessRegistry` 的 `targetMetricName` 同步改成一致，然后重训。
> 给 AI：把工序 `<key>` 的预测目标改为列 `<新目标列名>`，物理范围 `(<低>,<高>)`，
> 预警容差 `<±值>`：同步修改 PROCESS_SPECS 与 BusinessProcessRegistry 两处，
> 重启后用页面导入 ≥2 个批次并训练，确认 cv_skill_pct > 0 再发布。

### 4) 精度下降排查（技能分变差/失准点变多）
按顺序查：① 数据——清洗统计里料头/料尾/超范围占比是否异常、采样间隔是否
仍为 10 秒；② 字段——对比新数据列名与模型元数据 `features`，缺了多少关键列；
③ 重训——纳入近期批次重训看是否恢复；④ 擂台——`python3 -m ml.model_tournament
<key>` 看是否该换算法。每一步的证据都在元数据与 `ml/reports/` 里。

---

## 四、训练、验收、发布、回退（铁律）

- **训练入口**：页面"训练模型"按钮 = `POST /api/forecast/train?processKey=<key>`
  = `python -m ml.train_process <数据目录> <key>`，三者同一实现；
- **验收标准**：留一批次交叉验证技能分（cv_skill_pct）> 0 才有资格发布；
  与基线打平或更差的模型不上线——宁可没有模型，不可有假模型；
- **发布到工厂**：`bash scripts/package_predict_service.sh` 打包，或只把
  `ml/models/` 新文件发给工厂覆盖同名目录（预测服务每次请求自动加载最新版，
  无需重启）；
- **回退**：删除新版本的 .joblib/.json 两个文件即回到上一版（加载器取最新）；
  Git 里永远有全部历史版本。

---

## 五、换 AI 接手时，把这段话发给它

> 这个仓库的模型体系说明在 `docs/model-maintenance-guide.md`（模型契约与
> 适配），`docs/extension-and-realtime-guide.md`（新工序/新模板/擂台/实时），
> `docs/factory-deployment-guide.md`（工厂部署）。改动前先读这三份；一切
> 模型改动以"留一批次交叉验证技能分 > 0"为发布门槛，结果如实报告，禁止
> 为了上线而放宽验收。

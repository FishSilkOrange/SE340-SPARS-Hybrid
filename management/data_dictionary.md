# 实验数据字典（预设）

| 字段 | 含义与单位 |
|---|---|
| run_id, pair_id, scene, seed, strategy | 独立运行编号、配对编号、布局、随机种子、AABB 或 Hybrid |
| build_hash, avd, api, abi, vcpu, gpu_backend | APK SHA-256、设备、API、指令集、虚拟 CPU 数、实测图形后端 |
| mode, worker_count, frame_id | 诊断、校验、重放或计时，工作线程数，帧序号 |
| tasks, batched_tasks | 合批后总任务数、含多条绘制命令的任务数 |
| aabb_checks, aabb_conflict_pairs | 总框比较次数、同帧按任务 ID 对去重的冲突数 |
| member_checks, avoidable_pairs | 成员框比较次数、同帧可确定成员全分离的去重冲突数 |
| early_commits, wait_us, check_us | 越过更早未提交任务的任务数、每帧收集阻塞等待和检查时间（微秒） |
| cpu_frame_ms | EndToEndDuration 区间毫秒，截止于 Vulkan 提交，排除 GPU 完成等待和显示 |
| pixel_errors, missing_tasks, duplicate_tasks | 逐像素差异数，漏交、重复提交任务数 |
| status, exclusion_reason | 正常或失败及可核对的技术原因。记录排除样本并保留原始证据 |

统计以独立运行轮次配对。冲突数为零时可解除比例写 N/A。开销和等待可能重叠，禁止将不同线程的总时间直接相加代表帧耗时。

## Phase 3 诊断字段

- `hits` 统计原版 AABB 命中次数，允许重复。 `conflicts` 每帧按任务对去重。 `pending` 要求该对至少一次命中时前驱尚未收集，前驱可能已经执行完成。
- `candidates` 为实际冲突对中成员框符合资格且扩张后全分离的对数。 `pending_candidates` 进一步要求存在首个冲突前驱尚未收集的命中。
- `releasable` 按后继任务去重，要求至少一次真实阻塞时点在二级补查中可通过该扫描的全部前驱。 `pending_releasable` 加上上述首个冲突前驱条件。已收集前驱仍按上游收集窗口的原行为计入判定。
- `early` 是原版实际由收集窗口提前返回的任务数，与理论计数可能重合。 `present = 0` 为 Vulkan 成功。

## Phase 4 双策略运行字段

| 字段 | 统计口径 |
|---|---|
| `tasks, submitted` | 合批任务数、实际记录的 vkCmdDrawIndexed 次数。后者按资源所携带的任务 ID 核对，不能据此判断 GPU 完成时间。 |
| `missing, duplicates, invalid, present` | 本帧未记录的预期 ID 数、重复出现的额外次数、越界 ID 次数、Vulkan 呈现返回值。通过要求均为 0。 |
| `checks, hits, conflicts, pending` | 总框比较次数、命中次数、按帧和有向任务对去重的命中数、其中至少一次命中时前驱尚未收集的对数。Hybrid 解开一对后会继续检查后续前驱，命中集合可能与基线不同。 |
| `eligible, member_checks, max_product` | 进入二级检查的次数、实际成员对比较次数、进入二级检查的最大成员数乘积。前两项包括重复扫描，区别于 Phase 3 对去重冲突的旁路复核。 |
| `releases, released, pending_released` | 成员全分离的放行次数、帧内去重后的放行对数、其中至少一次放行时前驱尚未收集的对数。 |
| `early, released_early, pending_released_early` | 实际在队首之前被收集的任务数、其中本次成功扫描至少解除一对冲突的任务数、其中至少解除一对尚未收集前驱冲突的任务数。每个任务只记一次。 |
| `released_early_frames, pending_released_early_frames` | 一轮中对应任务数非零的帧数。 |

尚未收集包含工作线程已经完成绘制准备但收集线程尚未取走的情形。汇总按轮求和，`max_product` 取最大值。解除一对冲突后可能仍被另一前驱阻挡，故冲突对数、提前收集任务数、涉及帧数分别报告。

## Phase 5 正确性日志

同一场景有两次按合批后原序录入的 Serial 参考和两种实际策略。每次从独立进程重新编号，任务的身份由运行、帧代号和任务 ID 共同确定。第 1 至 6 帧均有帧级记录，只有第 6 帧附详细事件。

| 事件或字段 | 含义 |
|---|---|
| `surface, start` | 应用在内屏上的位置、显示范围和渲染尺寸，附场景、策略、工作线程、窗口、种子、目标帧、余量。几何坐标以渲染表面左上角为原点。 |
| `geometry` | 受控场景的合批后 ID、类型、总框与成员框。矩形依次为左上角 x、y、宽、高。文字保留近似总框，成员列表为空。 |
| `gate` | 受控场景允许前驱开始绘制的时刻。Serial 在后继发布资源后解除等待，AABB 和 Hybrid 在首次检查该后继后解除等待。 |
| `submit` | 按命令实际录入顺序记录任务 ID、帧代号、工作线程、绘制开始、绘制结束、发布前、录入后四个时间戳、任务类型和总框。按 offset 连接各段。 |
| `test` | 按检查发生顺序记录前驱 ID、后继 ID、总框是否相交、前驱是否尚未收集、是否解除、检查时刻。重复扫描分别保留。 |
| `stale, done.idle` | 资源帧代号和当前帧不符的录入次数，以及目标帧呈现后 Vulkan 队列等待返回值。两项都要求为 0。生产端发现错帧则记录错误并停止。 |

时间戳单位为纳秒，使用同一帧收集队列重置末尾的单调时钟值作零点。只解释事件先后。像素比较以位置为单位，任一 RGBA 通道不同即计一个差异像素，跨组比较均以第一次原序参考为基准。额外用两个几何不同的输入检查比较程序的灵敏度，单独记录。

## Phase 6 配对计时字段

- `mode` 为 AA 或 AB，分别表示 AABB/AABB 和 AABB/Hybrid。 `order` 为 AA、AB 或 BA，后两者标记哪种策略先运行。 `position` 为配对内的启动次序。 `pair_id` 和 `run_id` 分别确定配对和进程运行。
- 每条原始帧记录为相对测量起点的起始纳秒数、CPU 区间纳秒数、提前收集任务数、经二级放行后提前收集任务数。预热和实测时长使用同一单调时钟。
- `cpu_frame_median_ms` 和 `cpu_frame_p95_ms` 为各轮的帧耗时统计。AB 差值取 AABB 减 Hybrid，与运行位置无关。AA 有符号差取第一轮减第二轮，绝对值作为波动参照。

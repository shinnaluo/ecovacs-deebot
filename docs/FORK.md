# 维护模型：上游是基础，本仓库是补丁层

这份文档回答三个问题：为什么要把上游代码搬进仓库、搬进来之后怎么改、上游更新了怎么办。

## 为什么不能"只换库"

`deebot_client` 是 HA 官方 `ecovacs` 集成的依赖。想让官方集成用上我们改过的库，有两条路，只有一条能用：

| 做法 | 结果 |
| --- | --- |
| 运行时把 `deebot_client` 换成我们的副本（`sys.modules` 影子） | **不可靠**。HA 把所有集成（YAML 与 config entry）放在同一个 setup 阶段，按 `dependencies` 拓扑排序后并发启动；自定义组件无法保证排在 `ecovacs` 之前被 import。慢一步，官方集成就已经绑定了旧库的对象 |
| 自己拥有消费库的那一层（自带实体） | 唯一干净的做法：没有 import 顺序魔法，也不受 `manifest requirements` 版本冲突影响 |

所以"吸收并入"的准确含义是：**本仓库同时拥有协议层（vendored `deebot_client`）和消费层（自己的 HA 集成）**，官方 `ecovacs` 集成不再是依赖，而是需要被替换掉的旧路径。

## 目录结构

```text
vendor/deebot_client/       # 上游源码，生成物，禁止手改（165 个文件）
vendor/LICENSE.txt          # 上游 GPL-3.0 许可证，随代码一起分发
vendor/UPSTREAM.json        # 锁：上游 tag / commit + 每个文件的 sha256
overlay/deebot_client/      # 我们新增或替换的文件（当前：hardware/a6hvwf.py）
scripts/sync_vendor.py      # 生成与校验
```

`overlay` 里放**文件**，不是 `.patch`：这样不需要 `patch` 命令（Windows 默认没有），上游改行号也不会让补丁失效。代价是如果上游也改同一个文件，覆盖会静默胜出——所以每次同步都要看 `git diff vendor/`。

## 日常维护

**上游发新版时（建议每个上游 release 跟一次）：**

```bash
python scripts/sync_vendor.py --tag 18.9.0   # 下载 + 应用 overlay + 重写锁
git diff vendor/                             # 看上游实际改了什么
git diff overlay/                            # 只看我们该重新核对的地方
python -m pytest -q                          # 本地测试
```

`git diff vendor/` 里如果出现我们 overlay 覆盖的同一个文件（目前只有 `hardware/` 目录），
重点看两处：机型是否已被上游收录（收录了就删掉 overlay 里对应的文件，这正是本项目的终局）、
能力字段是否改了名（改了就要同步改 overlay）。

**我们自己加东西时：**

1. 新机型：往 `overlay/deebot_client/hardware/<class>.py` 加文件，内容可以是 `from .<donor> import get_device_info`（同协议机型），也可以是整车复制后改能力。
2. 改协议行为（上游没实现的新指令/新字段）：改 `overlay/` 里同名文件，覆盖上游实现。
3. 跑 `python scripts/sync_vendor.py --check`，再跑测试。

**CI 会拦住三件事**（`.github/workflows/validate.yml` 的 `Vendor` job）：

- 有人手改了 `vendor/` 里的文件（哈希不符）
- overlay 里的文件没有真正落到树里
- 版本升级了但锁没更新

## 许可

上游 `client.py` 是 GPL-3.0，本仓库也是 GPL-3.0，vendored 副本保留原许可证与版权声明（`vendor/LICENSE.txt`）。
若第二阶段移植 HA 核心 `ecovacs` 集成的实体层（Apache-2.0），会在文件头与 `NOTICE` 中保留来源与许可，
Apache-2.0 与 GPL-3.0 兼容，但必须保留声明。

## 第二阶段：接管实体层（尚未开工）

现状（v1.x）仍依赖官方 `ecovacs` 集成提供实体，只在运行时注入机型。要真正"一体"，需要把消费层也搬进来：

| 项 | 内容 |
| --- | --- |
| 平台 | `vacuum`（最大，18 KB）、`sensor`(15 KB)、`select`、`switch`、`number`、`button`、`binary_sensor`、`image`、`lawn_mower`、`event` |
| 支撑 | `__init__.py`、`config_flow`（登录 + 2FA）、`controller`、`coordinator`、`entity`、`util`、`diagnostics`、`services`、`strings.json`(12.5 KB, 需翻译) |
| 总量 | 22 个文件，约 127 KB，来源 HA core `homeassistant/components/ecovacs`（Apache-2.0） |
| 改名 | domain `ecovacs_deebot`；所有 `from deebot_client` → `from .vendor.deebot_client` |
| 依赖 | 需在 manifest 显式声明库里原本的运行时依赖（`aiohttp`、`paho-mqtt` 等），因为不再由 PyPI 包带进来 |
| 代价 | **实体 ID 会重建**：新 domain 下实体是新的，旧 `vacuum.xxx` 会变成 `_2`。迁移步骤：删掉官方 Ecovacs 集成 → 清理遗留实体注册表条目 → 把新实体改回原 entity_id（自动化引用即可继续工作） |

这一阶段的好处是能力可以真正超出"借档位"：X11 PRO OMNI 独有的基站动作、耗材项，可以直接写进
`overlay/deebot_client/hardware/a6hvwf.py`，不用再迁就 X9 的定义。

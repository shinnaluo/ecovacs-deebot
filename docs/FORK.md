# 维护模型：薄补丁 + 上游快照

这份文档回答三个问题：为什么不能整库接管、仓库里的 `vendor/` 到底干什么用、上游更新了怎么办。

## 三条路，只有一条能走

`deebot_client` 是 HA 官方 `ecovacs` 集成的依赖，改它的行为有三种做法：

| 做法 | 结果 |
| --- | --- |
| 运行时影子替换 `sys.modules['deebot_client']` | **不可靠**。HA 把所有集成（YAML 与 config entry）放在同一个 setup 阶段，按 `dependencies` 拓扑排序后并发启动；自定义组件无法保证排在 `ecovacs` 之前 import |
| 自带整份 `deebot_client` + 自带实体层 | **做不到**，见下一节：库里有编译型原生扩展 |
| 写进库的注册表缓存（本项目 v1.x 做法） | **可用且最省**。库的 `get_static_device_info()` 先查进程内 `_DEVICES` 缓存再查文件系统，写一条就够；上游收录后自动让位 |

## 为什么整库接管做不到

这是实测结论，不是推测：

- 上游 sdist（`client.py-18.8.0.tar.gz`）里 **没有任何 `.so` / `.pyd`**，`deebot_client/rs/` 目录只有三个 `.pyi` 类型存根：`crypto.pyi`、`map.pyi`、`util.pyi`。
- 真身是 `Cargo.toml` 里的 `crate-type = ["cdylib"]`，`src/lib.rs` 用 pyo3 注册 `rs` 模块（`crypto` / `map` / `util` 三个子模块）。地图那部分有 60 KB Rust：`map/mod.rs`(20 KB)、`points.rs`(14 KB)、`map_info.rs`(13 KB)、`background_image.rs`(8 KB)、`style.rs`(8 KB)，依赖 `image`/`png`/`svg`/`zstd`/`liblzma`；`crypto.rs` 依赖 `rsa`/`aes-gcm`/`p256`。
- 这些模块在 **import 期**就被引用，不是可选加速：`authentication.py: from .rs.crypto import PublicKey`、`device.py: from .rs.map import PositionType`、`map.py: from .rs.map import MapData as MapDataRs`。
- 库内部大量使用**绝对**自引用（`from deebot_client.events import ...`），所以副本必须占据顶层包名 `deebot_client` 才能跑，而顶层包名又被官方那一个占用——名字和原生扩展两条都堵死。

要真接管，等价于：fork 上游 + 用 maturin 在 CI 里为每个平台编 abi3 wheel + 以同名包发到 PyPI（`deebot-client` 已被上游占用）。这不是 HACS 集成该承担的负担，也会把"支持一个新型号"变成"维护一份跨平台二进制"。所以这条路关闭。

## 因此仓库里有两层，但职责不同

```text
custom_components/deebot_model_support/   # 消费层：官方 ecovacs 集成 + 我们的运行时注入
overlay/deebot_client/hardware/a6hvwf.py  # 我们的补丁：新机型的等价实现（软链接语义）
vendor/deebot_client/                     # 上游快照：参照系，不分发、不参与运行
vendor/UPSTREAM.json                      # 锁：tag / commit / 每文件 sha256 / overlay 清单
scripts/sync_vendor.py                    # 快照生成与校验（CI 的 Vendor job）
scripts/upstream_diff.py                  # 快照 vs 新 tag 的差异报告（人工按需跑）
```

`vendor/` 的用途是三个具体问题，而不是"准备替换库"：

1. **写补丁时有据可查**：`a6hvwf` 借 `ilt3k8` 的能力表，到底借了哪些字段，直接翻快照，不用装一份库再猜。
2. **上游一动就知道动了什么**：`upstream_diff.py` 只报我们真正消费的目录（`hardware/`、`commands/`、`events/`、`messages/`、`message.py`、`device.py`、`authentication.py`、`map.py`）。
3. **盯两件会让我们失效的事**：上游是否已收录 `a6hvwf`（收录了就删补丁），以及 `hardware/__init__.py` 是否还暴露 `_DEVICES` / `_NOT_FOUND` / `get_static_device_info` 这套私有接缝。

`overlay` 里放**文件**而不是 `.patch`：Windows 默认没有 `patch` 命令，且上游改行号不会让补丁失效。代价是同一文件被上游改动时会静默覆盖，所以每次同步都要看 `git diff vendor/`。

## 日常维护

**上游发新版：**

```bash
python scripts/upstream_diff.py                # 先看差异，不动仓库文件
python scripts/sync_vendor.py --tag 18.9.0     # 下载 + 套 overlay + 重写锁
python -m pytest -q                            # 本地测试
```

`upstream_diff.py` 的三种"模型检查"结论对应三种动作：

- `upstream NOW ships it -> drop the patch`：上游已收录，删掉 `overlay/` 对应文件与注册表项，本项目回到"零补丁"状态（这正是终局）
- `still missing upstream, keep patching`：补丁仍需要，核对上游是否改了能力字段名
- `never upstream, borrowed donor only`：纯借用机型，只作档位表用

**自动盯梢**：`.github/workflows/upstream-watch.yml` 每周一跑一次 `upstream_diff.py --json --exit-code`，
只有当"我们补丁的机型被上游收录 / 私有接缝变了 / 我们消费的文件有改动 / 出现新机型模块"时才开 issue，
同一个 tag 不重复开。平时不看也不会有噪音。

**自己加东西：**

1. 新机型：`overlay/deebot_client/hardware/<class>.py` 写 `from .<donor> import get_device_info`，或在 `deebot_classes.json` 里指一个 profile（后者不用改代码）。
2. 上游没实现的新指令/字段：改 `overlay/` 同名文件覆盖上游实现，并在 `custom_components` 里显式注入。
3. `python scripts/sync_vendor.py --check` 再跑测试。

**CI 拦三件事**（`.github/workflows/validate.yml` 的 `Vendor` job，不联网）：

- 有人手改了 `vendor/` 的文件（哈希不符）
- overlay 文件没有真正落到树里
- 升了版本但锁没更新

## 许可

上游 `client.py` 是 GPL-3.0，本仓库同为 GPL-3.0，快照保留原许可证（`vendor/LICENSE.txt`）。`vendor/` 只是参照副本、不随集成分发，若将来随 HACS 发布源码副本，GPL 义务照样成立，届时不要移除许可证与版权头。

## 这条路的天花板

补丁层的边界是：**只借已有能力表，不能凭空造协议**。X11 PRO OMNI 若出现上游完全没实现的新指令（例如新的基站动作），注入解决不了，必须在上游 `commands/` 层加实现——那就是给上游提 PR 的活，材料已经备在 `upstream/PR.md`。这也是为什么不追求"整库接管"：真正的价值在把机型定义推回上游，而不是在本仓库里养一份库。

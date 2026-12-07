# Deebot X11 Pro Support · 科沃斯 X11 Pro 机型支持

让 Home Assistant 的官方 **Ecovacs** 集成识别 **DEEBOT X11 PRO OMNI**（设备 class `a6hvwf`），
而不用改动 `site-packages`、也不用 fork 整个官方集成。

- 只做一件事：把 `a6hvwf` 这个 class 注册进 [`deebot-client`](https://github.com/DeebotUniverse/client.py) 的能力表。
- 实体、服务、地图卡片仍然全部由官方 Ecovacs 集成提供，行为与原生支持完全一致。
- 能力档位（用哪个已支持机型的能力定义）可在 UI 里切换，不用改代码。

> 上游 `deebot-client` 尚未收录 `a6hvwf`（仓库内搜索无结果）。等上游收录后，删掉本集成即可，实体不会丢。

---

## 为什么需要它

较新版本的 Ecovacs 集成已不再为未知 class 兜底：`deebot-client` 里查不到就直接跳过设备，只留一行日志：

```text
Device "DEEBOT X11 PRO OMNI" not supported. Please add support for it to
https://github.com/DeebotUniverse/client.py: {'class': 'a6hvwf', ...}
```

注意日志里的 class 是 **`a6hvwf`**，不是 `a6hwf`（少一个字母会让问题看起来像"配了没用"）。

`deebot-client` 的解析顺序（18.x，`deebot_client/hardware/__init__.py`）是：

```python
async def get_static_device_info(class_):
    if device := _DEVICES.get(class_):   # ① 内存注册表
        return device
    if class_ in _NOT_FOUND:             # ② 负缓存，命中即返回 None
        return None
    module = importlib.import_module(f"{__package__}.{class_}")  # ③ 文件系统
    ...
```

① 在 ③ 之前。**所以只要在进程内往 `_DEVICES` 塞一条记录就够了**，不需要真的往包里写文件。
本集成做的就是这件事，同时把 `_NOT_FOUND` 里的负缓存清掉（否则"之前探测过 = 不支持"会被记住）。

## 旧的临时方案有什么问题

| 旧做法 | 后果 |
| --- | --- |
| 把 `a6hvwf.py` 复制进 `site-packages/deebot_client/hardware/` | 容器重建 / HA 升级 / 镜像更新后文件消失，设备又变"不支持"；某些安装目录不可写 |
| `a6hvwf.py` 里遍历所有 hardware 模块、拿第一个能跑的直接当自己 | 可能落到割草机、老 XML 机型或能力残缺的模块上，实体缺项、状态乱跳，且失败原因不可见 |
| 修 `sys.modules` / 改 import 缓存 | 一旦缓存过的负结果没清，注入"看起来成功"但设备仍不出现 |

本项目把这三点都换成了可解释、可回滚的实现（见下文"实现要点"）。

## 安装

### HACS（推荐）

1. HACS → 右上角 ⋮ → **Custom repositories**，添加本仓库地址，类型选 **Integration**。
2. 在 HACS 里安装 **Deebot X11 Pro Support**，重启 Home Assistant。

### 手动

把 `custom_components/deebot_x11pro` 整个目录放到 Home Assistant 的 `config/custom_components/` 下，重启。

### 使用

1. 先加官方 **Ecovacs** 集成并登录（这一步会把 `deebot-client` 装进来）。
2. 添加 **Deebot X11 Pro Support**，档位保持"自动"即可。
3. 集成会自动重载 Ecovacs；`a6hvwf` 的 vacuum 及其传感器、按钮、地图实体就会出现。

升级 HA 后如果设备又不见了，先看本集成的诊断信息（见下），再决定是否换档位。

## 能力档位（donor profile）

`a6hvwf` 本身没有独立的协议文档，做法与上游一致：**映射到一个已支持的相近机型**（upstream 用软链接，这里用数据表）。

| 档位 | 对应机型 | 模块 | 说明 |
| --- | --- | --- | --- |
| `x9_pro_omni` | DEEBOT X9 PRO OMNI | `ilt3k8` | **默认/自动首选**，新一代 Omni，耗材与基站能力最全 |
| `t90_pro_omni` | DEEBOT T90 PRO OMNI | `twunby` | |
| `x8_pro_omni` | DEEBOT X8 PRO OMNI | `n0vyif` | |
| `x8_omni` | DEEBOT X8 OMNI | `co3fyu` | |
| `x5_pro_omni` | DEEBOT X5 PRO OMNI | `mxse7w` | |
| `x2_omni` | DEEBOT X2 OMNI | `e6ofmn` | 较老，耗材/基站项较少 |

规则：

- `auto` = 按上表从上到下，取**当前安装的 deebot-client 里真实存在**的第一个模块，不会因为模块改名而崩。
- 选具体档位时，如果该模块不存在，配置流直接报错，不会静默降级。
- 换档位：集成卡片 → 配置 → 选项 → 选新档位 → 保存（自动重载 Ecovacs）。

## 实现要点

1. **注册表注入，不写文件**：`deebot_client.hardware._DEVICES["a6hvwf"] = <donor 的 StaticDeviceInfo>`，并 `discard` 掉 `_NOT_FOUND`。
2. **失败可降级**：若未来版本把私有缓存改名，退回 `sys.modules` 别名（社区补丁的通用做法），日志给出 warning，而不是让集成炸掉。
3. **启动顺序不敏感**：`async_setup` 先做一次尽力注册；`async_setup_entry` 再按配置注册一次，然后只重载**已加载**的 Ecovacs entry（失败中的 entry 交给 HA 自己的重试，避免互相打架）。
4. **不 fork 官方集成**：本集成不含任何 `ecovacs` 组件代码，HA 升级时不需要重新同步一遍 20 多个文件。
5. **可诊断**：`diagnostics.py` 输出 deebot-client 版本、可用档位、实际注册结果与机制，不含账号或设备标识。

## 诊断

设置 → 设备与服务 → Deebot X11 Pro Support → ⋮ → **下载诊断信息**，关键字段：

```json
{
  "deebot_client_version": "18.8.0",
  "available_profiles": [{"key": "x9_pro_omni", "module": "ilt3k8", "...": "..."}],
  "registered": {
    "a6hvwf": {"profile": "x9_pro_omni", "donor_module": "ilt3k8", "mechanism": "registry"}
  }
}
```

`registered` 为空 → 注册没发生过（多半是 deebot-client 还没装上，或本集成未加载）；
`mechanism` 是 `module-alias` → 说明 deebot-client 改了私有缓存，建议开 issue。

## 同类项目与可借鉴点

调研结论：这个需求在社区里反复出现，但**没有人做"注册表注入 + 档位数据化"这一层**。

| 项目 | 做法 | 可借鉴 | 局限 |
| --- | --- | --- | --- |
| [DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)（GPL-3.0，133★，仍在日更） | 每个机型一个 `hardware/<class>.py`；同构机型用**软链接**，如 PR #1917 的 `tquqs3.py → fd60kt.py` | 机型支持的正确入口；软链接约定就是"档位"的原始形态 | 需要发 PR、等合并、等 HA 升级 deebot-client |
| HA 核心 `ecovacs` 集成 | 只消费库；查不到 class 就跳过 | 实体层完全复用，不必重写 | 无用户侧扩展点（2024.12 起连兜底都删了） |
| [keyzerphotos/ha-ecovacs-gen3-patch](https://github.com/keyzerphotos/ha-ecovacs-gen3-patch)（T50 Gen3 `tquqs3`） | **整包 fork** 核心组件，在 `__init__.py` 顶部 `sys.modules.setdefault` 别名 | 同为"用户侧补丁"，验证了别名可行；不写文件 | 升级 HA 要重新同步全部组件文件；只有单一机型、无档位、无诊断 |
| [Ligio/hacc-ozmo](https://github.com/Ligio/hacc-ozmo)（64★） | 自带协议实现的老 OZMO 组件 | 独立组件也能长期存活 | 与官方集成互斥，等于放弃上游维护 |
| [openHAB ecovacs binding](https://next.openhab.org/addons/bindings/ecovacs/) | `custom_device_descs.json`：`deviceClass` → `deviceClassLink` 的**纯数据映射**，用户自填即可少一行日志报错 | **本项目的档位设计直接来自这里** | 仅限 openHAB |
| [DeebotUniverse/bumper](https://github.com/DeebotUniverse/bumper) | 自建 Ecovacs 中控服务器 | 想彻底摆脱云时可作长期方向 | 部署成本高，不影响机型识别 |

直接吸收的三点：

1. **软链接/映射 > 复制代码**（client.py issue #612、PR #1917）——所以档位是数据，不是文件。
2. **数据驱动而非代码驱动**（openHAB `deviceClassLink`）——所以换档位不需要改 Python。
3. **补丁要能自己消失**（Gen3 patch 的 README 明确写了何时删除）——所以本项目附带 `upstream/`，上游收录后本仓库即可归档。

## 回归上游

`upstream/` 里是可直接提 PR 的材料：

- `a6hvwf.py`：等价实现（`from .ilt3k8 import get_device_info`）；
- `make_symlink.py`：在 client.py 检出目录里生成上游约定的一行软链接；
- `README.md`：提 PR 的步骤与校验清单。

一旦上游合并 `a6hvwf` 并发布，卸载本集成即可，**实体 ID 与历史数据都保留**。

## 已知限制

- 能力是**近似映射**：档位决定"有哪些实体、支持哪些指令"。X11 Pro 的独有能力（如新一代基站动作）在 donor 未实现前不会出现。
- 耗材项（尘袋/清洁液/滤芯等）按 donor 的清单显示，可能与实物不完全一致。
- 本集成不解析协议、不伪造设备；它只是让官方链路认识这个 class。
- 需要 `deebot-client` 已安装（即官方 Ecovacs 至少添加过一次）。

## 版本兼容

| 项目 | 要求 |
| --- | --- |
| Home Assistant | ≥ 2024.12（用到 `OptionsFlowWithReload` 等 API） |
| deebot-client | 18.x（`_DEVICES` / `_NOT_FOUND` 私有缓存；其它版本会降级为模块别名） |
| Python | ≥ 3.12 |

## 许可与声明

GPL-3.0-or-later。与科沃斯（ECOVACS）无隶属关系，非官方项目；使用风险自负。
能力定义与命令实现来自 [DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)（GPL-3.0），本项目未复制其源码，仅在运行时调用。

---

## English

Home Assistant integration that registers the missing device class `a6hvwf`
(DEEBOT X11 PRO OMNI) inside `deebot-client`, so the official **Ecovacs**
integration can create its entities.

- No files copied into `site-packages`, no fork of the core `ecovacs` component.
- Registers the class in `deebot_client.hardware._DEVICES` (consulted before the
  filesystem) and clears the `_NOT_FOUND` negative cache.
- The capability donor ("profile") is data: `auto` picks the newest donor module
  that is actually installed (X9 PRO OMNI → T90 PRO OMNI → X8 PRO OMNI → …),
  and it can be changed from the UI via the options flow.
- Diagnostics dump shows deebot-client version, available profiles, and how the
  class was registered (`registry` or `module-alias`).

Install via HACS as a custom **Integration** repository, add Ecovacs first, then
add this integration. Remove it once upstream ships `a6hvwf`.

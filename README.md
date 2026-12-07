# Ecovacs Deebot · 科沃斯未知机型支持

[![Hassfest](https://github.com/shinnaluo/ecovacs-deebot/actions/workflows/validate.yml/badge.svg)](https://github.com/shinnaluo/ecovacs-deebot/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/shinnaluo/ecovacs-deebot?sort=semver)](https://github.com/shinnaluo/ecovacs-deebot/releases)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)

让 Home Assistant 的官方 **Ecovacs** 集成认识 `deebot-client` 里还没有的机型，
不用改 `site-packages`、不用 fork 官方集成、也不用一个机型发一个包。

> 集成显示名 `Ecovacs Deebot`，domain 仍是 `deebot_model_support`（HA 的 domain 只能是
> 小写字母/数字/下划线，且一旦发布就不该再改），仓库 `shinnaluo/ecovacs-deebot`。
> 更早叫过 `deebot-x11pro`、`deebot-model-support`，GitHub 会自动跳转；实体 ID 与历史数据不受影响。

- 一个 device class = 一条配置，可以并存多台不同机型，改 class 不用删除重建；
- 机型与能力的映射是**数据**（UI 或一个 JSON 文件），不是代码；
- 可选的"接管未知机型"开关，让新买的机器开箱即用，并在「修复」里把接管结果告诉你；
- 上游一旦支持你的机型，本集成**自动让位**，不会用自己的近似定义盖掉官方定义。

## 解决什么

官方链路是 HA 的 Ecovacs 集成 → `deebot-client`（协议与能力定义）。库按
`deebot_client/hardware/<class>.py` 找机型，查不到就直接跳过设备，只留一行日志：

```text
Device "DEEBOT X11 PRO OMNI" not supported. Please add support for it to
https://github.com/DeebotUniverse/client.py: {'class': 'a6hvwf', ...}
```

注意 `a6hvwf` 与 `a6hwf` 不是一个东西，少一个字母会让问题看起来像"配了没用"。

`deebot-client` 的解析顺序（18.x，`deebot_client/hardware/__init__.py`）：

```python
async def get_static_device_info(class_):
    if device := _DEVICES.get(class_):   # ① 内存注册表
        return device
    if class_ in _NOT_FOUND:             # ② 负缓存，命中即返回 None
        return None
    module = importlib.import_module(f"{__package__}.{class_}")  # ③ 文件系统
    ...
```

① 在 ③ 之前，所以只要在进程内让 ③ 拿到东西就行——本项目两个手段：
写 ① 的注册表（精确、可诊断），以及一个只作用于 `deebot_client.hardware.*` 的
meta path finder（泛用、无需预知 class）。

## 三种用法，按"泛用程度"排

| 用法 | 怎么用 | 适合 |
| --- | --- | --- |
| 单机型 | 添加集成，填 class + 能力档位 | 已知机型，例如 `a6hvwf` |
| 多机型 | 每个 class 各加一条（可设不同档位） | 家里有好几台库不认识的机器 |
| 声明式 | 写 `<config>/deebot_classes.json` | 多台、想版本化、想分享给别人 |
| 全自动 | 选项里打开「接管未知机型」 | 不想查日志，装上就想看到设备 |

前三种都是"精确注册"，动作可见、诊断可查。第四种是兜底，代价写在后文。

### 声明式：`deebot_classes.json`

放在 Home Assistant 配置目录（和 `configuration.yaml` 同级），改完重载集成即可，无需重启：

```json
{
  "_comment": "下划线开头的键会被忽略",
  "default": "auto",
  "a6hvwf": "x9_pro_omni",
  "ab12cd": "x2_omni"
}
```

- `default` 存在 ⇒ 自动开启接管未知机型，未列出的 class 用这个档位；
- 值必须是 `auto` 或下面档位表里的 key，写错只会在日志里报一行错，不会让 HA 起不来；
- 键大小写不敏感。

### 五个服务：不翻日志、不手写 JSON

**怎么知道 class**：官方 Ecovacs 每次启动都会给不认识的设备打一条 warning，
里面带着 class。不用自己去 grep，调用：

```yaml
action: deebot_model_support.scan_unknown_classes
```

返回体里是日志中所有不支持的设备（`device_class`、`name`、出现次数），
配置流程的主界面也会把检测到的前三个直接列出来。

**找到一个就能钉死一个**：不用编辑 `deebot_classes.json`，直接：

```yaml
action: deebot_model_support.pin_class
data:
  device_class: a6hvwf
  profile: x9_pro_omni   # 省略则为 auto
```

它会把这条写进 `deebot_classes.json`（保留你原有的注释键与其他条目，原子写入，
文件是坏的 JSON 时拒绝覆盖），然后注册、重载本集成并重载 Ecovacs，一步到位。

**放手也只用一步**：`deebot_model_support.unpin_class`（参数 `device_class`）会从 JSON 里删掉这条，
撤销运行时注册并重载，设备随即恢复"未支持"状态。如果这个 class 还挂在某条配置条目上，
服务会拒绝并提示先删条目，避免出现"文件删了但行为没变"的错觉。

**一次全收**：`deebot_model_support.adopt_detected`（参数 `profile`，默认 `auto`）
扫描日志里所有不支持的 class，逐个钉死；已经钉过的、官方库已自带的会跳过并在返回体里说明原因。
换新机、或者一次接了好几台陌生机型时，这一条就够了。

**出事了先自检**：`deebot_model_support.check_classes`（参数 `device_class` 可选，省略就查全部）
不看"注册成功"这种账面状态，而是**真按 deebot-client 的方式解析一遍**，逐个返回
`resolves` / `source`（`cache`、`module` 还是 `missing`）/ `profile` / `error`，外加库版本与接缝状态。
升级 HA 之后机器人突然不见、而日志里没有新报错时，跑这一条就知道是"缓存不再被读"还是"档位选错了"。

### 全自动：接管未知机型

在集成的「配置 → 选项」里打开。打开后安装一个 meta path finder：任何
`deebot_client.hardware.<未知 class>` 的导入，都会得到一个合成模块，其
`get_device_info()` 返回所选档位的能力定义。同时会清空 `_NOT_FOUND` 负缓存，
让之前"探测过 = 不支持"的机型重新参与解析。

**代价要说清楚**：能力是借来的，所以一台非扫地机的设备（比如割草机）也会拿到扫地机实体。
因此默认关闭；每次拦截除了打一条 warning，还会在「设置 → 系统 → 修复」里生成一条提示，
写清被接管的 class。你用前三种方式钉死这个 class 之后，提示会自动消失。

### 自动让位：上游支持了就不用管它

注册前先查 `deebot_client.hardware.<class>` 是否已经是真实文件：是则**什么都不改**，
`diagnostics` 里记为 `"mechanism": "native"`，同时在「修复」里提示"本集成可以删了"。
所以升级 `deebot-client` 之后不必急着卸载，本集成会停在原地不生效；确认实体一切正常再删它就行。
删掉之后实体 ID、统计历史、自动化引用都不受影响——它们属于 Ecovacs 集成，不属于本集成。

## 排错

先看「设置 → 系统 → 修复」，本集成的所有问题都会出现在那里；再看日志与诊断 JSON。

| 症状 | 原因 | 处理 |
| --- | --- | --- |
| 修复项「机型 xxx 已被自动接管」 | 接管未知机型开着，这个 class 没被钉死 | 在 `deebot_classes.json` 或集成里为它指定档位，提示自动消失 |
| 修复项「`deebot_classes.json` 里有无法识别的内容」 | 值不是 `auto` 也不是档位名 | 看提示里列出的条目，对照下面档位表改正 |
| 修复项「官方已支持机型 xxx」 | 升级后上游自己支持了 | 确认设备正常即可删除本集成 |
| 修复项「机型 xxx 的接管失效了」 | 注册了但库解析不到（多为升级后内部结构变了） | 先跑 `check_classes`：接缝项为 false 就等本集成更新，否则换档位 |
| 配了没用，设备还是不出现 | class 填错（`a6hwf` ≠ `a6hvwf`） | 对照日志里 `class: ...` 一字不差 |
| 配置时报「未找到 deebot-client」 | 还没加过官方 Ecovacs | 先添加 Ecovacs 并登录，再回来配这个 |
| 配置时报「所选档位不存在」 | deebot-client 版本较老 | 换 `auto`，或升级 HA |
| 改了档位没生效 | `_DEVICES` 里已缓存旧定义 | 保存选项会自动重载；手改 JSON 后重载本集成 |
| 诊断里 `mechanism` 是 `module-alias` | deebot-client 改了私有缓存名 | 开 issue，把诊断文件附上 |

## 原理：三层各管一段

```text
HA Ecovacs 集成（实体/服务/地图）
        │  查 class
        ▼
deebot-client  hardware/__init__.py
   _DEVICES ──①── 本项目：register(class, profile)        精确、写注册表
   _NOT_FOUND ─②─ 本项目：clear_negative_cache()          让旧结论失效
   import ─────③── 本项目：finder 合成模块                泛用、任意 class
        │
        ▼
   借用的能力定义（档位表里的某个机型）
```

隐藏细节的处理：finder 只认 `deebot_client.hardware.` 前缀且不带点的名字，真实文件永远优先
（内部用 `PathFinder.find_spec` 直接判断，不递归 meta_path）；`uninstall()` 之后行为恢复原样。

## 能力档位（donor profile）

`a6hvwf` 这类 class 没有公开协议文档，做法与上游一致：**映射到一个已支持的相近机型**
（upstream 用软链接，这里用数据表）。

| 档位 | 对应机型 | 模块 | 说明 |
| --- | --- | --- | --- |
| `x9_pro_omni` | DEEBOT X9 PRO OMNI | `ilt3k8` | **默认/自动首选**，耗材与基站能力最全 |
| `t90_pro_omni` | DEEBOT T90 PRO OMNI | `twunby` | |
| `x8_pro_omni` | DEEBOT X8 PRO OMNI | `n0vyif` | |
| `x8_omni` | DEEBOT X8 OMNI | `co3fyu` | |
| `x5_pro_omni` | DEEBOT X5 PRO OMNI | `mxse7w` | |
| `x2_omni` | DEEBOT X2 OMNI | `e6ofmn` | 较老，耗材/基站项较少 |

`auto` = 按上表从上到下，取**当前安装的 deebot-client 里真实存在**的第一个模块，
所以升级/降级 deebot-client 不会因为模块改名直接崩。选具体档位时若模块不存在，配置流直接报错。

## 安装

HACS → ⋮ → **Custom repositories** → `https://github.com/shinnaluo/ecovacs-deebot`，类型 **Integration** → 安装 → 重启 HA。

手动：把 `custom_components/deebot_model_support` 放到 `config/custom_components/` 下，重启。

## 使用

1. 先加官方 **Ecovacs** 集成并登录（这一步会把 `deebot-client` 装进来）。
2. 添加 **Ecovacs Deebot**，填 class（默认 `a6hvwf`），档位留 `auto`。
3. 集成自动重载 Ecovacs；对应的 vacuum、传感器、地图实体随之上线。
4. 要换档位/开接管：集成 → 配置 → 选项。**要换 class：集成 → ⋮ → 重新配置**（不删除条目，
   实体与历史数据都保留），保存后自动重载。

## 诊断与修复

设置 → 设备与服务 → **Ecovacs Deebot** → ⋮ → **下载诊断信息**：

```json
{
  "deebot_client": {
    "version": "18.8.0",
    "seam": {"installed": true, "devices_cache": true, "negative_cache": true, "resolver": true}
  },
  "available_profiles": [{"key": "x9_pro_omni", "module": "ilt3k8", "...": "..."}],
  "registered": {"a6hvwf": {"profile": "x9_pro_omni", "mechanism": "registry"}},
  "catch_all": {"enabled": false, "intercepted_classes": []},
  "class_map": {"file": "deebot_classes.json", "default": null, "classes": {}, "errors": []},
  "log_scan": {"file": "homeassistant.log", "detected": [{"device_class": "a6hvwf", "name": "X11 Pro Omni"}]}
}
```

`seam` 是给排错用的：`devices_cache` / `negative_cache` 为 `false` 说明上游改掉了那个私有接缝，
本集成会退到 `module-alias`，`mechanism` 会写明实际走了哪条路径。

`registered` 空 ⇒ 没注册成功（多半是 deebot-client 还没装上）；`mechanism` 是 `native`
⇒ 官方库已支持该 class，本集成没插手；`module-alias` ⇒ deebot-client 改了私有缓存，建议开 issue；
`class_map.errors` 会直接指出 JSON 哪一行写错。

## 同类项目与可借鉴点

| 项目 | 做法 | 借鉴 | 局限 |
| --- | --- | --- | --- |
| [DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)（GPL-3.0） | 每机型一个模块；同构机型用**软链接**（PR #1917：`tquqs3.py → fd60kt.py`） | 机型支持的正确入口 | 要等 PR 与版本发布 |
| HA 核心 `ecovacs` | 只消费库，查不到 class 就跳过 | 实体层完全复用 | 无用户侧扩展点 |
| [ha-ecovacs-gen3-patch](https://github.com/keyzerphotos/ha-ecovacs-gen3-patch) | **整包 fork** 核心组件 + `sys.modules` 别名 | 证明别名可行；README 写了何时删自己 | 每次升 HA 重新同步，单机型、无诊断 |
| [openHAB ecovacs binding](https://next.openhab.org/addons/bindings/ecovacs/) | `custom_device_descs.json`：`deviceClass → deviceClassLink` 纯数据映射 | **`deebot_classes.json` 与档位设计来自这里** | 仅限 openHAB |
| [DeebotUniverse/bumper](https://github.com/DeebotUniverse/bumper) | 自建中控服务器 | 彻底摆脱云的长期方向 | 部署成本高 |
| HA 生态惯例（官方集成普遍做法） | Repairs 修复项、`async_step_reconfigure`、`loggers`、`py.typed` | **v1.2 的虚假成功、无法改错、无类型提示都来自这里** | 无 |

吸收的五点：映射用数据不用复制代码；换档位/换 class 不该改 Python 或重建条目；出问题要出现在
「修复」而不是日志里；补丁要能自己消失（`native_module_exists`）；上游收录后卸载即可，数据全留。

## 回归上游

## 回归上游

`upstream/` 里是可直接提 PR 的材料：`a6hvwf.py`（等价实现）、`make_symlink.py`（生成上游约定的
一行软链接）、`PR.md`（标题、正文模板、自检清单，复制即用），以及 PR 步骤与验证清单。

## 维护方式：上游为基础

仓库里带一份上游 `deebot_client` 源码快照（`vendor/`，18.8.0，GPL-3.0，165 个文件），
我们的改动放在 `overlay/`，由 `scripts/sync_vendor.py` 生成并校验：

```bash
python scripts/upstream_diff.py              # 上游动了什么，我们要不要跟
python scripts/sync_vendor.py --tag 18.9.0   # 跟上游：下载 + 套 overlay + 重写锁
python scripts/sync_vendor.py --check        # CI 跑的就是这个
```

`vendor/` 是**参照系**，不参与运行、不随集成分发：运行时的机型注入仍写进官方库的注册表缓存。
为什么不直接接管整份库？上游 `deebot_client.rs` 是 pyo3 编译模块（地图渲染 60 KB Rust、
`crypto` 依赖 RSA/AES-GCM/P-256），sdist 里没有任何二进制，`rs/` 只有 `.pyi` 存根——
整库接管等于自己按平台编 wheel，详见 [docs/FORK.md](docs/FORK.md)。

上游合并发布后卸载本集成，**实体 ID 与历史数据都保留**。

## 已知限制

- 能力是**近似映射**：机型独有能力在 donor 未实现前不会出现；耗材清单按 donor 显示。
- 接管未知机型时无法区分设备类型，非扫地机会拿到扫地机实体（默认关闭的原因）。
- 同一个 class 的 `_DEVICES` 缓存一旦被写入，改档位需要重载本集成（会自动重载 Ecovacs）。
- 需要 `deebot-client` 已安装（官方 Ecovacs 至少添加过一次）。

## 兼容

| 项目 | 要求 |
| --- | --- |
| Home Assistant | ≥ 2024.12（用到 `OptionsFlowWithReload` 等 API） |
| deebot-client | 18.x（`_DEVICES` / `_NOT_FOUND` 私有缓存；其它版本降级为模块别名） |
| Python | ≥ 3.12 |

## 许可与声明

GPL-3.0-or-later。与科沃斯（ECOVACS）无隶属关系，非官方项目；使用风险自负。
能力定义与命令实现来自 [DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)（GPL-3.0），
本项目未复制其源码，仅在运行时调用。

---

## English

Home Assistant integration that teaches the official **Ecovacs** integration the
device classes `deebot-client` does not ship yet.

Four levels, from precise to automatic:

1. **one entry per class** with its own capability profile (`auto` picks the newest
   donor module actually installed);
2. **many classes** - several entries, different profiles each;
3. **declarative** - `<config>/deebot_classes.json`, e.g.
   `{"default": "auto", "a6hvwf": "x9_pro_omni"}`;
4. **catch-all** - an opt-in meta path finder that answers *any* unknown
   `deebot_client.hardware.<class>` import with the default profile. It also clears
   the library's negative cache, so classes probed earlier are retried. Capabilities
   are borrowed, so a non-vacuum device would get vacuum entities - that is why it is
   off by default and logs every intercepted class.

Registration is done in `deebot_client.hardware._DEVICES` (checked before the file
system), with a `sys.modules` alias fallback if a future release renames the caches.
No files are copied into `site-packages`, no fork of the core `ecovacs` component.

Once the installed `deebot-client` ships the class itself, registration is skipped
(`"mechanism": "native"`) so the official definition is never overwritten. The class
is then also changeable via **Reconfigure**, and an intercepted class shows up as a
repair instead of only a log line.

Install via HACS as a custom **Integration** repository
(`https://github.com/shinnaluo/ecovacs-deebot`), add Ecovacs first, then add this
integration. Remove it once upstream ships your class.

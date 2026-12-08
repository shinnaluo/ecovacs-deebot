# Ecovacs Deebot（Home Assistant 自定义集成）

一个**完整的**科沃斯扫地机集成，不是补丁。它把 Home Assistant 官方的 `ecovacs` 组件整体移植过来，
再在中间加一层“机型支持”：`deebot-client` 还没有能力表的机器人，借用一份相近机型的能力表来工作，
而不是被直接丢掉。

- 登录、设备发现、MQTT/XMPP 连接、实体、地图、耗材、服务，全部在本仓库里，可自行修改。
- `deebot-client` 是我们自己的依赖声明，不再依赖官方集成顺带装进来。
- 不往库里写私有缓存、不 monkeypatch，升级 `deebot-client` 不会让改动静默失效。
- 本机实测目标机型：**DEEBOT X11 PRO OMNI（class `a6hvwf`）**，开箱即用。

## 和官方集成的关系：二选一，不要同时启用

两者都登录同一个科沃斯账号、都会为同一台机器人建实体，同时启用会出现重复设备和重复的 MQTT 连接。
**装本集成前，请先删除官方的「Ecovacs」集成。**

从 2.3.0 起这件事不再靠自觉：添加时如果检测到内置 `ecovacs` 集成正用着同一个账号，
会直接中止并告诉你去删；如果两者同时在跑（比如迁移途中），会出一条警告级修复项。
两者都只**读取**对方的存在，不会去删或停用官方条目 —— 那条路是留着给你退回官方用的。

删了之后能保留什么：

| 项目 | 影响 |
| --- | --- |
| `entity_id`（如 `vacuum.deebot_x11_pro`） | 删除官方集成后再添加本集成，一般会重新拿到同样的 `entity_id` |
| 自动化 / 脚本 / 面板里的 `entity_id` 引用 | 通常不用改，前提是先把官方集成删干净再添加 |
| 长期统计、历史记录 | **会断**。它们绑在旧实体上，新实体是另一条记录 |
| 设备注册表里的设备条目 | 旧条目随官方集成删除而移除，新集成会重建 |

如果你的自动化重度依赖历史数据，先在「开发者工具 → 统计」里导出，或者接受断档。

## 安装

HACS → 集成 → 右上角 ⋮ → 自定义存储库 → 填入本仓库地址，类型选「集成」→ 下载 → 重启 Home Assistant →
设置 → 设备与服务 → 添加集成 → 搜索 **Ecovacs Deebot** → 输入科沃斯账号密码与国家/地区。

首次登录时科沃斯可能给账号发验证码，按提示填写即可（界面全中文，见 `translations/zh-Hans.json`）。

要求：Home Assistant 2026.12 或更新（组件基于该版本的核心代码移植）。

## X11 PRO 为什么直接能用

`deebot-client` 里没有 `a6hvwf` 的能力表，官方集成只会打一行 warning 然后跳过。本集成在控制器里多做一步：

```text
api.get_devices() → not_supported（库不认识）
                  ↓
        adopt()：这个 class 该借谁的能力表
                  ↓
        DeviceInfo(api=..., static=借来的能力表) → 正常初始化，出实体
```

借的是**已支持机型**的能力定义，按接近程度排序，`auto` 取当前安装的库中最新可用的那份：

| 档位 | 借用机型 | 模块 |
| --- | --- | --- |
| `x9_pro_omni` | DEEBOT X9 PRO OMNI | `ilt3k8` |
| `t90_pro_omni` | DEEBOT T90 PRO OMNI | `twunby` |
| `x8_pro_omni` | DEEBOT X8 PRO OMNI | `n0vyif` |
| `x8_omni` | DEEBOT X8 OMNI | `co3fyu` |
| `x5_pro_omni` | DEEBOT X5 PRO OMNI | `mxse7w` |
| `x2_omni` | DEEBOT X2 OMNI | `e6ofmn` |

借用的代价要说清楚：借来档位没有的功能，你的机器上就没有对应实体；借来档位有、而你机器没有的功能，
点了可能被机器人拒绝执行。每次借用都会在「设置 → 系统 → 修复」里留一条提示，写清是哪个 class、借了谁。

被主动跳过的机型（名字像割草机、不是 MQTT、档位模块缺失）也会留一条修复项，
带「修复」按钮：选个档位就写进 `deebot_classes.json` 并重载，不用重启、不用手改文件。

## 三层控制，从省事到精确

**1. 自动（默认）**：任何 `deebot-client` 不认识的机型都按默认档位借用。集成选项里可以关掉
「自动接管未知机型」——如果你有 GOAT 割草机这类非扫地机设备，建议关掉。另外 `GOAT` 命名的设备
不会被自动接管，避免把割草机当扫地机用。

**2. 文件（声明式）**：`<config>/deebot_classes.json`

```json
{
  "_comment": "以下划线开头的键会被忽略",
  "default": "auto",
  "a6hvwf": "x9_pro_omni",
  "ab12cd": "x2_omni"
}
```

键是设备 class（小写），值是档位名。`default` 对没列出的 class 生效。文件写坏时不会被覆盖，
错误会出现在「修复」里。

**3. 服务（一条命令）**

```yaml
# 看看日志里有哪些不认识的设备
action: ecovacs_deebot.scan_unknown_classes

# 钉死一个 class
action: ecovacs_deebot.pin_class
data:
  device_class: a6hvwf
  profile: x9_pro_omni

# 取消钉死
action: ecovacs_deebot.unpin_class
data:
  device_class: a6hvwf

# 升级后设备不见了，先跑这个
action: ecovacs_deebot.check_classes
```

`check_classes` 不看“注册成功”这种账面状态，而是按 `deebot-client` 的真实解析路径逐个探测，
返回每个 class 的 `profile` / `available` / `device_type` / `error`。

`scan_unknown_classes` 会读当日志、被轮转重存的旧日志，以及日志被挪到别处时实际的那个文件；
返回值里的 `logs` 说明读了哪几个，`already_adopted` 说明哪些机型其实已经在跑了。

## 换账号或换国家

条目右上角 →「重新配置」。改完原地更新同一条目并重载：实体 ID、历史记录、自动化都不用动。
密码留空表示沿用当前的；客户端设备 ID 会保留，不会重新要验证码。
国家/地区决定连哪个云端节点 —— 选了不属于账号的地区，设备列表就是空的。

## 弹窗排版：状态、时间和电量不重叠

真空吸尘器的 more-info 弹窗把状态用 36px 大字画一行，紧跟着「26分钟前」，电量又绝对定位
贴在同一行的右端。中文字形是满格方框，会顶到下面那行时间；弹窗窄一点时，电量也会压到时间上。

这是 Home Assistant 前端的排版问题，上游没改之前，本集成自带一个小补丁：

- 只作用于**真空吸尘器弹窗**（`more-info-vacuum`），其它弹窗和组件一律不碰；
- 内容是几行 CSS（状态行高 1.2 → 1.5；电量从绝对定位改回正常流，跟在时间后面）；
- 实现是 `frontend/ecovacs_deebot_ui.js`，启动时注册静态路径并作为前端模块加载，
  不改任何 Home Assistant 源码。没装前端包的环境（无头安装）会直接跳过。

唯一的副作用是电量从「贴最右」变成「跟在时间后面」。上游哪天修好了，把这个文件连同
`__init__.py` 里的 `_async_setup_dialog_patch` 一起删掉即可。

## 排错

先看「设置 → 系统 → 修复」，本集成的问题都会出现在那里；再看诊断文件（配置条目 → ⋮ → 下载诊断信息，
其中的 `model_support` 段落写明借用了谁、谁被跳过及原因）。

| 症状 | 原因 | 处理 |
| --- | --- | --- |
| 修复项「机型 xxx 正在借用其他机型的能力」 | 该 class 不在库里，借了别的档位 | 正常现象；想更精确就改 `deebot_classes.json` 或选项里的档位 |
| 修复项「机型 xxx 暂不支持」 | 被主动跳过（割草机、非 MQTT、档位模块缺失） | 确实是扫地机就点「修复」，选个档位接管；不想动文件也能用这个按钮 |
| 修复项「`deebot_classes.json` 里有无法识别的配置」 | 值不是合法档位名 | 按提示列出的条目改正 |
| 添加集成时报「无法连接」 | 账号密码或国家/地区不对，或科沃斯要求设备验证 | 重新添加，按提示填验证码 |
| 设备列表是空的 | 国家/地区选错（决定云端节点），或官方集成还占着这个账号 | 先点条目的「重新配置」改国家；若官方集成在跑就删掉它 |
| 有实体但状态不动 | MQTT 没连上 | 看日志里 `deebot_client` 的报错，诊断里确认连接状态 |

## 维护：怎么跟上游

本集成跟着 `home-assistant/core` 的 `ecovacs` 组件走。仓库里有两份东西：

- `vendor/ha_core_ecovacs/`：该组件的**原样快照**，永不修改，`UPSTREAM.json` 记录每个文件的 sha256；
- `custom_components/ecovacs_deebot/`：我们要发布的版本，只有 10 个文件是被改过的
  （domain、选项流、借用接线、诊断、打包、sensor 的哨兵兼容、vacuum 的房间属性缓存），
  其余与上游逐字节一致。

```bash
python scripts/sync_core.py --check     # 离线校验：快照没被动、未标注的文件没漂移
python scripts/sync_core.py --fetch     # 联网对比最新 HA tag，列出上游改了哪些文件
python scripts/sync_core.py --fetch --tag 2026.13.0 --write   # 刷新快照
```

每周一的 `Upstream watch` 工作流会自动跑 `--fetch`，上游动了我们跟踪的文件就开 issue，不会静默漂移。

改代码前先跑一遍本地四连（`pytest -q`、`ruff check .`、`ruff format --check .`、`sync_core.py --check`）。
改动碰到 Home Assistant 的接口时，还得靠 CI 里那个 `Integration (real HA)` job —— 它把集成装进真的
Home Assistant 再跑，`tests/` 的 stub 证明不了“装上能起来”。

## 许可

本仓库整体以 GPL-3.0-or-later 发布（见 `LICENSE`）。

`custom_components/ecovacs_deebot/` 中的大部分代码源自
[home-assistant/core](https://github.com/home-assistant/core) 的 `ecovacs` 组件，
版权归 Home Assistant 及其贡献者所有，按 Apache License 2.0 授权（副本见
`vendor/ha_core_ecovacs/LICENSE`）。本项目对其进行了修改：更换 domain、增加选项流、
增加借用能力表与诊断，详见 `docs/FORK.md`。

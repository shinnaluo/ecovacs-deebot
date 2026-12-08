# Changelog

## 2.6.2

**真空实体的属性不再每次写状态重建一次**

- `vacuum` 的 `rooms` 属性（房间名 → 房间 id）以前在**每次**写状态时重算一遍
  `slugify`。清洁过程中状态每秒会写好几次，而房间只在收到新的 `RoomsEvent` 时才变。
- 现在按事件对象缓存：同一个事件反复写状态只取缓存，新事件才重建。
  12 个房间实测：`14.33 µs` → `0.14 µs` 每次写状态（约 100 倍）。
  绝对量很小（10 次/秒的写入节奏下省 0.14 ms/s），但这是稳态路径上唯一重复的计算。
- 顺带修掉 `vacuum.send_command` 里一个够不着的检查：`spot_area` / `custom_area`
  没带 `params` 时，原本该报「参数缺失」，实际因为前面先把 `params` 归一化成 `{}`，
  直接变成 `KeyError: 'rooms'`。现在按原意报服务错误。
- 代价：`vacuum.py` 不再与上游逐字节一致，已加入 `scripts/sync_core.py` 的 `ADAPTED`
  （9 → 10 个），`--check` 依然会守住其它文件。上游仓库、`vendor/` 快照都没动。

**测试**：69 → 76。新增 7 条：房间名映射、同名房间保留多个 id、空房间、
缓存只在事件变化时重建（并断言旧结果不被改写）、`params` 检查不被重新归化、`vacuum.py` 在 `ADAPTED` 里。

## 2.6.1

**先量了一遍，再只改真的那几处**

- 运行期开销逐条查过：`device_info` 不在每次写状态的路径上（只在注册设备时读一次），
  `_get_segments()` 只在房间/地图事件里跑，`extra_state_attributes` 的重建写在
  `vacuum.py` 里 —— 那个文件与上游逐字节一致，为几十微秒去脱离上游不划算，没动。
  结论：**本集成自己写的代码没有热点**，所以这一版是整理，不是性能大修。
- 真正修掉的一处分配：前端补丁以前每开一次弹窗就 `new CSSStyleSheet()` 再把同一段 CSS
  解析一遍。现在整页只建一张 sheet，所有弹窗共用（`adoptedStyleSheets` 允许跨 shadow
  root 共享），同一段 CSS 只解析一次。

**代码整理**

- Ruff 规则从 6 组扩到 13 组（新增 `BLE`/`C4`/`PIE`/`RET`/`RUF`/`SIM`/`T20`），并补
  `allowed-confusables`（中文标点是故意的）与两处 per-file ignore（`scripts/` 允许
  print、`vacuum.py` 放行上游的可变类属性）。新报的问题全部修完。
- `tests/test_official_conflict.py` 里的 `open(...).read()` 改成 `Path.read_text()`，
  不再泄漏文件句柄。
- `class_map`：`set_class` / `remove_class` 原先各写一遍「临时文件 + `os.replace`」，
  现在共用 `_read_payload` / `_write_payload`；写入前先校验档位名（拼错档位不再写进
  文件），class 名统一去空格、转小写。
- `discovery`：候选条目改成 `TypedDict`，去掉散落的 `int(...)` / `str(...)` 转换。
- 修复项的 id 前缀提到 `const.py`（`ISSUE_ADOPTED_PREFIX` / `ISSUE_REFUSED_PREFIX` /
  `ISSUE_CLASS_MAP_INVALID` / `ISSUE_OFFICIAL_CONFLICT`），`__init__.py` 与 `repairs.py`
  不再各写一份字面量。
- `support_services`：两个服务原先各抄一段「写文件失败就报错」，合并成
  `_async_write_class_map`。
- `manifest.json` 的 `loggers` 补上本域（Hassfest 要求声明用到的 logger）。

**测试**：66 → 69。新增三条：拼错的档位不许落到文件、class 名归一化、manifest 声明本域 logger。

## 2.6.0

**弹窗里「已停靠」不再压住「26分钟前」**

- 真空吸尘器的 more-info 弹窗把状态画成 36px 大字、行高 1.2，紧跟着相对时间；中文字形是
  满格方框，会顶穿到下一行。弹窗窄一些时，绝对定位在行尾的电量也会压到那行时间上。
  两处都是 Home Assistant 前端的排版，上游没动，本集成自己带补丁。
- 补丁只作用于真空弹窗：向头部组件注入几行 CSS —— 状态行高 1.2 → 1.5，电量从绝对定位
  改回正常流、跟在时间后面。其它弹窗、其它组件一律不碰。
- 实现方式：`frontend/ecovacs_deebot_ui.js` 随集成发布，启动时注册静态路径并作为前端模块
  加载，不改上游任何代码。注册是**软**的：没装前端包的环境（无头安装、CI 里的真 HA）
  直接跳过，不会让整个集成起不来。
- 副作用只有一个：电量从「贴最右」变成「跟在时间后面」。上游修好后，删掉该文件与
  `_async_setup_dialog_patch` 即可，没有别处引用。

**测试**：65 → 66。新增一条守护：补丁资源必须存在、必须只指向 `more-info-vacuum`、
静态路径与前端模块必须真的接上、manifest 依赖齐全。

## 2.5.0

**改国家/地区不用再删条目重加了**

- 新增 reconfigure 流程（条目右上角「重新配置」）：改账号、密码或国家/地区，
  **原地更新同一条目**，实体、历史记录和自动化都保留。国家决定云端节点，
  选错时设备列表是空的 —— 以前只能删掉整个条目重建，代价是所有实体 ID 和历史。
- 密码留空表示「沿用当前那个」。客户端设备 ID 保留，所以科沃斯不会把它当新设备、
  再要一次验证码。
- 切到别的国家时，旧地区的访问令牌会被丢弃（令牌按地区签发，留着只会在新节点上失败）；
  认证成功后写入的是新地区的令牌。
- 改成另一个账号时同样过两道检查：不能和本集成的其他条目重复，也不能是内置 `ecovacs`
  正在用的账号。

**`scan_unknown_classes` 不再只认一个文件名**

- 之前写死读 `homeassistant.log`。日志被挪到别处（或重启后轮转成 `.log.1`）时，
  那条带机型代码的告警就扫不到 —— 而这正是这个服务存在的理由。
- 现在按顺序读：日志处理器实际写入的文件 → `homeassistant.log` → `homeassistant.log.1..3`，
  合并计数、按频次排序；返回值新增 `logs`，说明到底读了哪几个文件。

**测试**：60 → 65（`tests/`）+ 12（`tests_ha/`，新增 reconfigure 与日志扫描各两例）。

## 2.4.0

**修复项能点了：被跳过的机型一键接管**

- 「机型 xxx 暂不支持」这条修复项以前只能看，现在带「修复」按钮：选一个能力档位，
  它把 `"<class>": "<档位>"` 写进 `deebot_classes.json` 并立刻重载本域的所有条目，
  不用改文件、不用重启。写的就是服务写的那个文件，不是第二套机制。
- 写不进去（`OSError` / `ValueError`）时表单里报错、原文件保持不动 —— 用户的文件优先，
  解析不了就绝不用空表覆盖它。
- 可修复的修复项在 Home Assistant 里**没有正文**（`description` 与 `fix_flow` 同属一个
  互斥组，Hassfest 会拦）。所以「为什么跳过」的原因改到弹窗正文里显示，通过修复项
  `data` 传给流程。

**CI 里跑真的 Home Assistant**

- 新增 `tests_ha/`：用 `pytest-homeassistant-custom-component` 装上真的核心，
  把 `custom_components/ecovacs_deebot` 当自定义集成加载，8 个用例覆盖平台模块导入、
  manifest 加载、认证表单、凭据建条目、同账号中止、不同账号放行、停用条目不冲突、
  修复流写文件与写不进去两种情况。
- `validate.yml` 加 `Integration (real HA)` job，Python 3.14（`deebot-client` 18.x 的硬要求），
  `pytest-asyncio` 用 `-o asyncio_mode=auto` 打开 —— 否则核心的异步 fixture 不会被接管。
- 这条 job 是为了堵一类具体的事故：单测用 stub，全绿，装进 Home Assistant 就 ImportError
  （2.0.0 的 `Undefined`）。

**测试**：45 → 60（`tests/`）+ 8（`tests_ha/`）。

## 2.3.1

**修复**

- 2.3.0 的中止文案写成了 `{title, description}` 对象，而 `config.abort.*` 只接受字符串，
  Hassfest 因此报 `Invalid strings.json ... value should be a string`。改回单条字符串，
  并加测试卡住这一点（只有 `issues.*` 允许对象）。
- `brand/logo.png` 从 1000×400 缩到 640×256：Hassfest 要求短边落在 128–256 之间，
  之前每次 CI 都会多一条警告。

## 2.3.0

**不再和官方集成抢同一个账号**

- 添加集成时，认证通过后会检查内置 `ecovacs` 集成里是否有同一个账号的条目
  （`data.username`，回退到条目标题；忽略大小写与空格）。命中就中止，并说明
  “先去「设备与服务」删掉官方 Ecovacs 集成”，而不是让人装完才发现实体全是双份。
- 已经同时存在（迁移途中）的情况出一条警告级修复项，列出冲突账号；只剩一个时自动消失。
- 被停用的官方条目不算冲突——停用是明确的动作，也不影响以后重开。
- **只读不写**：不删除、不停用、不修改官方条目。删条目不可逆，判断错账号就等于毁掉用户
  退回官方集成的路，所以这条边界写进了测试。
- 新增 `official.py`（`account_of` / `official_entry_for` / `conflicting_accounts`），
  不导入 Home Assistant，可直接单测。用例数 45 → 58。

## 2.2.0

**中文汉化**

- `translations/zh-Hans.json` 全量重写，不再是「只有几个键是中文」的半成品：
  93 个实体的名称、选择项取值、配置/选项表单的字段与说明、4 个自有服务（含字段）、
  7 条异常、3 条修复建议，全部中文。
- 顺手清掉三个文件里残留的 `[%key:...]` 引用（`common::state::*`、
  `component::ecovacs::entity::*`）。自定义集成不做引用展开，留着会在界面上原样显示
  `[%key:common::state::high%]` 这种字符串；现在英文侧也写成了纯文本。
- 配置流程补了步骤标题：登录科沃斯账号 / 输入验证码 / 重新认证——之前这三步没有标题，
  弹窗顶上只有集成名。
- 服务名称与说明从 `services.yaml` 同步进 `strings.json`，中文侧才有地方翻译。
- 新增 3 条守护测试：任何翻译文件里出现 `[%key:` 就失败；中文实体名必须含中文；
  配置/选项/异常/服务的每一条文案都必须含中文。用例数 42 → 45。

## 2.1.0

**移除**

- **自建服务器（Self-hosted）模式整个删掉**。之前添加集成先让你选 Cloud / Self-hosted，
  选了后者还要填 REST 与 MQTT 地址、勾证书校验。这条路已经放弃（NAS 与机器人不在同一局域网，
  自建中枢没有意义），留着只会让人多填两项再出错。
- 现在添加集成直接是账号、密码、国家/地区三步，没有模式选择。
- 连带清掉：`InstanceMode`、`override_rest_url` / `override_mqtt_url` / `verify_mqtt_certificate`
  三个配置键、对应的 URL 校验与错误文案、诊断里的脱敏项、以及相关翻译键。
- 已存在的配置条目不受影响：旧条目里残留的这几个键会被忽略，按云端处理，不用重建。

## 2.0.1

**修复**

- 装不上（`ImportError: cannot import name 'Undefined' from 'homeassistant.helpers.typing'`）：
  较新的核心把 `helpers.typing.Undefined` 改了名或挪走，`sensor.py` 的顶层导入直接炸掉，
  整个条目 `Error setting up entry`。现在改成三级回退（`Undefined` → `UNDEFINED` → 自带哨兵），
  并加 `from __future__ import annotations`，注解不再在运行时求值，注释里那个 `str | Undefined | None`
  在哪种核心上都不会报错。

## 2.0.0

**这是一次重写，不是升级。**之前的版本是官方 `ecovacs` 集成上的补丁（往
`deebot_client.hardware._DEVICES` 写条目、清负缓存、meta path finder 接管未知 class）。
现在本仓库**自己就是**那个集成：`homeassistant/components/ecovacs` 2026.12.0 的完整移植，
加上一层机型支持。

**破坏性变更**

- 集成域名 `deebot_model_support` → **`ecovacs_deebot`**，显示名 `Ecovacs Deebot`。
  旧条目不会被继承，需要在 HACS 卸载旧版后重新添加。
- **必须删除官方「Ecovacs」集成**：两者都登录同一账号、都会建实体，同时启用会重复。
  先删官方、再加本集成，`entity_id` 一般会重新拿到同名；长期统计会断档。
- 配置条目从"一个 class 一条"变成**一个账号一条**，机型在选项里和 `deebot_classes.json` 里管。
- 服务前缀改为 `ecovacs_deebot.*`：`pin_class` / `unpin_class` / `scan_unknown_classes` / `check_classes`
  （`adopt_detected` 取消——自动接管已是默认行为）。
- `deebot-client` 从"官方集成顺带装"变成**本集成自己的依赖**（`>=18.7.0,<19`）。

**实现方式的变化**

- 不再 monkeypatch：控制器拿到 `Devices.not_supported` 后，用公开类型 `DeviceInfo` /
  `StaticDeviceInfo` 构造一个"借了能力表"的设备，交给正常的 MQTT 初始化流程。
  升级库不会让改动静默失效。
- 借用、跳过都写进「修复」：`model_adopted` / `model_refused` / `class_map_invalid`，
  恢复正常自动消失。诊断文件新增 `model_support` 段。
- 集成选项：默认档位 + 「自动接管未知机型」开关（默认开）；`GOAT` 命名的割草机永不被接管。
- 移植来的 22 个文件里只有 8 个被改过，其余与上游逐字节一致；`scripts/sync_core.py --check`
  在 CI 里用 sha256 守住这一点，`--fetch` 用来跟新版本。

**许可**

- 上游代码为 Apache-2.0，副本见 `vendor/ha_core_ecovacs/LICENSE`，来源与修改点写在 README 与
  `docs/FORK.md`。

## 1.4.0

**新增**

- **`check_classes` 服务**：按 deebot-client 的真实解析路径逐个探测已钉死的 class，返回
  `resolves` / `source`（`cache` / `module` / `missing`）/ `profile` / `error`，并附库版本与接缝状态。
  注册成功不等于能用——这个服务查的是"能不能用"。
- **接管失效的修复提示**：`hardware.health()` 在每次条目 setup 与 `_async_sync_issues` 时运行，
  若某个 class 注册了却解析不到，会在「设置 → 系统 → 修复」里生成 `class_not_resolving` 错误项，
  写明档位与失败原因；恢复正常后自动消失。升级 HA 后机器人静默消失的情况不再只有一行日志。

**内部**

- 用例 49 → 53（`health` 四例：正常、缓存被丢弃、未注册、库缺失）。

## 1.3.1

**新增**

- **`unpin_class` 服务**：从 `deebot_classes.json` 删掉一条、撤销运行时注册（把 class 放回负缓存）、
  重载 Ecovacs，设备立刻回到"未支持"状态。class 还挂在配置条目上时直接拒绝，并提示先删条目。
- **`adopt_detected` 服务**：一条调用把日志里所有不支持的 class 全部钉死（参数 `profile`，默认 `auto`），
  已在 JSON 里或官方库自带的会跳过，并在返回体里列出 `pinned` / `skipped` 及原因。
- `hardware.unregister()`：从 `_DEVICES` 撤条目、写回 `_NOT_FOUND`、清 `sys.modules` 别名；
  对 `mechanism="native"` 的 class 只解除登记，绝不动官方缓存。

**内部**

- `fake_client` 夹具在每个用例前后清空 `_REGISTERED`，修掉注册状态跨用例泄漏（否则 `unregister` 的
  幂等语义会被上一个用例污染）。用例 42 → 49。

## 1.3.0

**新增**

- **`scan_unknown_classes` 服务**：读 `homeassistant.log` 里 Ecovacs 的
  `Device "..." not supported ... 'class': 'xxxxxx'` 警告，返回设备名与 class 列表（按出现次数排序）。
  只读 2 MB 尾巴，不整读大日志；同时出现在配置流程说明里，省掉手动 grep。
- **`pin_class` 服务**：一条调用把 class 写进 `deebot_classes.json` 并立刻生效
  （原子写入、保留 `_comment` 与他人条目、坏 JSON 拒绝覆盖），随后注册 class、重载本集成与 Ecovacs。
- 诊断信息新增 `seam`（`devices_cache` / `negative_cache` / `resolver` 是否还在）与 `log_scan`，
  一条诊断就能判断"是上游改了私有接缝，还是日志里根本没这个 class"。

**内部**

- `services.py`（服务注册与 pin 流程）、`discovery.py`（日志解析，HA 无关）、`class_map.set_class`（幂等写入）
  三层拆开，日志解析与文件写入各有单测（新增 10 个用例，合计 42）。
- Ecovacs 重载逻辑从 `__init__` 移到 `services.async_reload_ecovacs`，配置流、服务共用一份。

## 1.2.1

**新增**

- 上游收录机型后，在「修复」里主动提示"本集成可以删了"（`native_support`），而不是只在日志里
  写一句 info。删掉后实体 ID、统计历史与自动化引用都不受影响。
- 仓库 README 增加排错表，把每条修复项与常见症状对应到具体处理动作。

**内部**

- 新增 `tests/test_metadata.py`：翻译键在三份 JSON 之间必须一致、manifest/pyproject 版本必须一致、
  每条 Repairs 的 `translation_key` 与占位符必须真实存在、配置流每个 `step_id`/`abort`/`error`
  都有文案、下拉里的档位必须与代码里的档位表一致。这类问题以前只能靠 hassfest 与肉眼发现。

## 1.2.0

**新增**

- **自动让位**：注册前检查 `deebot_client.hardware.<class>` 是否已是真实模块。上游一旦支持该机型，
  本集成不再写入 `_DEVICES`，改为记录 `mechanism="native"`，官方定义不会被近似档位覆盖。
- **重新配置**：条目 → ⋮ → 重新配置，可直接改 device class 与档位，不必删除重建；保存后按新
  unique_id 重载，实体与历史数据保留。已存在的同名 class 会被拦下。
- **修复提示（Repairs）**：被接管的未知 class 会生成一条 warning 级修复项（含 class 名与处理建议）；
  `deebot_classes.json` 写错时生成 error 级修复项并列出被忽略的条目。把 class 钉死后提示自动消失。
- manifest 声明 `loggers: ["deebot_client"]`，组件目录加 `py.typed`。

**修复**

- 删除最后一条配置后，`接管未知机型` 的 finder 仍留在进程里（要重启才失效）。
  现在卸载条目时会排除自身重算开关，删完即恢复原样。
- 诊断信息里 `registered.*.profile` 可能为空（`native` 机制），不再抛 `AttributeError`。

**变更**

- 仓库更名为 `ecovacs-deebot`（旧地址 301 跳转），manifest 的 documentation / issue_tracker 同步更新。

## 1.1.2

**变更**

- 集成显示名改为 **Ecovacs Deebot**（manifest / HACS / 常量统一）。
  domain 保持 `deebot_model_support` 不变，已有配置条目与实体不受影响。

## 1.1.1

**修复**

- 接管未知机型开启时，缺失的档位模块会被自建的 finder 误判为"存在"，导致
  `get_device_info()` 回调解析、递归到 `RecursionError`。`profile_available()` 改为
  直接用 `PathFinder` 查文件，绕过 `sys.meta_path`；缺失档位恢复为清晰的 `ProfileError`。
- 配置流描述里的 `{'class': 'a6hvwf'}` 被 hassfest 当成占位符，导致 HA 校验失败。

## 1.1.0

从"一个机型一个包"改成通用机型支持层。domain 由 `deebot_x11pro` 改为
`deebot_model_support`，仓库更名为 `deebot-model-support`（旧链接自动跳转）。

**新增**

- 任意 device class：每条配置对应一个 class，可并存多台不同机型，各自独立档位。
- `<config>/deebot_classes.json`：声明式映射（借鉴 openHAB 的 `deviceClassLink`），
  支持 `default` 兜底，写错只报日志不影响启动。
- 「接管未知机型」开关：meta path finder 接管任何未知
  `deebot_client.hardware.<class>`，并清空 `_NOT_FOUND` 负缓存；默认关闭，
  被接管的 class 会逐个 warning 记录。
- 诊断新增 `catch_all`、`class_map` 段；`class_map.errors` 直接指出 JSON 哪一行写错。

**变更**

- 配置流拆成 class + 档位两个字段，`unique_id` 改为 device class。
- 选项流新增「接管未知机型」，仍走 `OptionsFlowWithReload` 自动重载。

**修复**

- 多 class 场景下不再共用 `DEFAULT_DEVICE_CLASS`，`async_setup` 会按每条配置预注册。

## 1.0.0

首个可发布版本，取代桌面上的临时原型（`deebot_x11pro` 0.3.0）。

**修复**

- 不再把 `a6hvwf.py` 复制进 `site-packages`：改为写入 `deebot_client.hardware._DEVICES`
  注册表，容器重建与 HA 升级后不再失效。
- 清理 `deebot_client.hardware._NOT_FOUND` 负缓存。之前"探测过就不支持"的结果会让
  注入看起来成功、设备却仍不出现。
- 修正 class 名：`a6hwf` → `a6hvwf`（原 README 记录的真实机型值）。
- 不再"随便抓一个 hardware 模块当自己"：原实现会遍历所有模块并采用第一个能 import 的，
  可能落到割草机或能力残缺的老机型上。

**新增**

- 能力档位（donor profile）数据表 + `auto` 自动选择，UI 可切换（options flow）。
- 诊断信息：deebot-client 版本、可用档位、实际注册机制。
- 中英文翻译。
- 单元测试：负缓存清理、auto 优选、指定档位、缺失模块、重复注册、库缺失。
- `upstream/`：可直接提 PR 的 `a6hvwf.py` 与软链接生成脚本。

**兼容**

- Home Assistant ≥ 2024.12，deebot-client 18.x。

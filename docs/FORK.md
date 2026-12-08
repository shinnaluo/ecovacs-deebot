# 从“补丁”到“集成”：这个仓库是怎么来的

## 为什么要自己维护一份组件

官方 `ecovacs` 组件只认 `deebot-client` 已经收录的机型。新机（例如 X11 PRO OMNI，class `a6hvwf`）
不在库里，组件只会打一行 warning 然后跳过，用户拿到的是一个空设备列表。

早期版本试图在**不改官方组件**的前提下解决：往 `deebot_client.hardware._DEVICES` 里写条目、
清 `_NOT_FOUND` 负缓存、必要时用 meta path finder 接管未知 class。能跑，但有三个硬伤：

1. 私有接缝一旦改名，补丁静默失效，用户只看到设备消失；
2. HACS 里装两个集成才能用一台机器人，配置和排错都要跨两个地方；
3. 真正要修 UI、加诊断、加选项时，无处落脚——那些代码在官方组件里。

所以改成现在这样：**把官方组件整体搬进来**，它成为本仓库的主体，机型支持层只是加在中间的一段逻辑。

## 目录结构

```text
vendor/ha_core_ecovacs/          home-assistant/core 2026.12.0 的原样快照
  UPSTREAM.json                  每个文件的 sha256 + tag
  LICENSE                        Apache-2.0（上游许可）

custom_components/ecovacs_deebot/
  __init__.py         ← 改：注册服务、同步修复项、建控制器
  config_flow.py      ← 改：加选项流（档位 / 自动接管开关）+ reconfigure（原地换账号/国家）
  const.py            ← 改：DOMAIN、class 映射文件名等
  controller.py       ← 改：把 not_supported 交给 adopt()
  diagnostics.py      ← 改：加 model_support 段
  manifest.json       ← 改：域名、依赖、打包信息
  services.yaml       ← 改：本项目自己的四个服务
  strings.json        ← 改：选项流、服务与修复项文案，去掉 `[%key:...]` 引用
  translations/       ← 新增：`en.json` 与 `zh-Hans.json`，中文侧全量翻译（上游仓库不带翻译）
  device_support.py   ← 新增：借用能力表的决策与探测
  support_services.py ← 新增：四个服务
  profiles.py         ← 新增：档位表
  class_map.py        ← 新增：deebot_classes.json 的读写
  discovery.py        ← 新增：从日志里捞不认识的 class
  official.py         ← 新增：判断内置 ecovacs 集成是否占了同一账号（只读）
  repairs.py          ← 新增：修复卡的流程（一键接管被跳过的机型）
  frontend/           ← 新增：`ecovacs_deebot_ui.js`，真空弹窗头部的排版补丁
  attributes.py       ← 新增：房间属性的缓存（按 RoomsEvent 复用，不在每次写状态时重建）
  sensor.py           ← 改：`Undefined` 哨兵的版本兼容导入
  vacuum.py           ← 改：房间属性走缓存；`spot_area`/`custom_area` 缺 params 时真的报错
  <其余 12 个文件>    ← 与上游逐字节一致

tests/                单元测试：deebot-client 用 stub 顶替，不需要真的 Home Assistant
tests_ha/             集成测试：跑在真的 Home Assistant 上，CI 里单独一个 job
```

“与上游逐字节一致”不是口号：`scripts/sync_core.py --check` 会在 CI 里逐文件比对 sha256，
没有写在 `ADAPTED` 集合里的文件一旦被改动就失败。

## 关键改动：借用发生在控制器里，而不是库里

上游把设备分成三堆：

```python
# deebot_client/api_client.py
for device in api_devices.values():
    case "eco-ng":
        if static_device_info := await get_static_device_info(device["class"]):
            mqtt.append(DeviceInfo(device, static_device_info))
        else:
            not_supported.append(device)
```

官方组件拿到 `not_supported` 只能打日志。我们拥有控制器，所以在这里多接一步：

```python
adopted, skipped = await self._hass.async_add_executor_job(
    adopt, devices.not_supported, self._support
)
mqtt_infos = [*devices.mqtt, *adopted]
```

`adopt()` 只做一件事：给每个被拒绝的设备找一份能力表，构造成合法的 `DeviceInfo`。
用到的都是 `deebot_client` 的公开类型（`ApiDeviceInfo`、`DeviceInfo`、`StaticDeviceInfo`），
没有私有属性、没有缓存写入、没有 import hook。上游改内部结构时，我们最多丢一个档位模块，
而那是一个能读懂的错误，不是“设备凭空消失”。

`skipped` 里每条都带原因（不是 MQTT、名字像割草机、档位模块缺失……），会进日志、进修复项、进诊断。

## 上游没有的三块：reconfigure、日志兜底、弹窗排版

上游 `ecovacs` 只有 user / reauth / 验证码三步。选错国家/地区时没有补救手段，只能删条目重建 ——
这一删，实体 ID、长期统计和所有自动化引用一起没了。所以 `config_flow.py` 加了 reconfigure 流程：
`async_step_reconfigure` 把账号、密码、国家合并进同一条目，`async_update_reload_and_abort` 原地保存并重载；
国家变了就丢掉旧地区的访问令牌（按地区签发，留着只会在新节点上失败）；客户端设备 ID 保留，
免得科沃斯把改了区的客户端当新设备、再要一次验证码。

`scan_unknown_classes` 同理：上游把 warning 写进 `homeassistant.log`，但文件可能被挪走、被轮转成
`.log.1`，重启后新文件里根本没有那条 —— 而这条 warning 是唯一能拿到未知 class 的地方（不登录）。
`support_services.py` 于是先问日志处理器要它实际写的文件，再退到 `homeassistant.log` 与
`.log.1..3`，`discovery.scan_logs` 合并计数并在返回里写明读了哪几个。

第三块是纯前端排版：真空弹窗头部用 36px 状态大字、行高 1.2 紧贴相对时间，电量又绝对定位在
同一行右端。中文状态名是满格字形，会顶穿到时间那行；窄一些的弹窗上电量也压着时间。上游改的是
前端仓库（`ha-more-info-state-header` 的 `.state` 与 `.time-row`），而我们只想在自己的仓库里解决，
于是 `frontend/ecovacs_deebot_ui.js` 在启动时被注册成静态路径并作为前端模块加载：只用
`customElements.whenDefined` 拿到那个组件、只在其 shadow root 里且**仅当它处在 `more-info-vacuum`
内部**时追加一段样式表。组件改名就自动不再匹配，不会抛错，也不碰任何上游代码。注册是软的：
没有前端包（无头安装、测试环境）就静默跳过，绝不因此让集成起不来。

## 名称与许可

## 名称与许可

- 组件域名是 `ecovacs_deebot`，显示名 `Ecovacs Deebot`。没有沿用 `ecovacs`：HACS 不允许自定义集成
  覆盖核心集成，而且同名会让升级时的加载优先级变成一个谜。
- 上游代码是 Apache-2.0。本仓库整体按 GPL-3.0-or-later 发布，`vendor/ha_core_ecovacs/LICENSE`
  保留了 Apache-2.0 副本，`README.md` 末尾写明来源与修改点，满足 Apache-2.0 第 4 条的署名与变更说明要求。

## 跟上游的节奏

```bash
python scripts/sync_core.py --check                          # 离线，CI 每次跑
python scripts/sync_core.py --fetch                          # 联网，列出上游改动
python scripts/sync_core.py --fetch --tag 2026.13.0 --write  # 刷新快照后手工移植
```

每周一的 `Upstream watch` 工作流跑 `--fetch`，有变化就开 issue（同一 tag 不重复开）。
移植顺序建议：先 `--write` 刷新快照，`git diff` 看上游动了什么，把改动合并进我们改过的那 9 个文件，
最后 `pytest -q && ruff check . && python scripts/sync_core.py --check`。

## CI 里为什么要跑真的 Home Assistant

`tests/` 里的用例把 `deebot_client` 换成 stub，跑得快，但只证明“我的逻辑自洽”，
不证明“装进 Home Assistant 能起来”。2.0.0 就是这么翻的车：`Undefined` 导入失败，
单测全绿、装上直接炸。所以 `tests_ha/` 用 `pytest-homeassistant-custom-component`
装上真的核心，把 `custom_components/` 当自定义集成加载，覆盖平台模块导入、
manifest、认证表单、同账号中止、修复流写文件。`validate.yml` 里它是独立 job，
Python 版本必须 ≥ 3.14 —— `deebot-client` 18.x 自己就这么要求。

# Changelog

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

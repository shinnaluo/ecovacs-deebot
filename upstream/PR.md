# 上游 PR 材料（复制即用）

> 状态核实：2026-12-06 查 `DeebotUniverse/client.py`（`dev` 分支），
> `deebot_client/hardware/` 下**没有** `a6hvwf.py`；`ilt3k8.py`、`twunby.py` 均存在。
> 也就是说这个缺口还在，提 PR 仍然有意义。

## 标题

```text
Add support for DEEBOT X11 PRO OMNI (a6hvwf)
```

## 正文模板

```markdown
### Device

- Model: DEEBOT X11 PRO OMNI
- `class`: `a6hvwf`
- `btName`: `ECOVACS-a6hvwf-XXXX`
- Firmware: vX.X.X (app → 设备设置 → 固件版本)

### Why a link to `ilt3k8`

X11 PRO OMNI reports the same command set and capability keys as X9 PRO OMNI in
my logs; only the class id differs. Verified working through the official
Ecovacs integration: clean / spot / pause / resume / charge, fan speed, water
level, map + furniture, consumables (main brush, side brush, filter, dust bag).

Same convention as #1917 (`tquqs3.py -> fd60kt.py`).

### Log excerpt

```text
Device "DEEBOT X11 PRO OMNI" not supported. Please add support for it to
https://github.com/DeebotUniverse/client.py: {'class': 'a6hvwf', 'btName': 'ECOVACS-a6hvwf-XXXX', ...}
```

Attached: `diagnostics.json` from my HA instance (capability list actually used).
```

把上面带 `XXXX` 的地方换成你设备的真实值，日志片段从 HA 日志里复制原文。

## 生成软链接（Windows 也可）

上游用软链接表示同协议机型，git 里就是 `120000` 模式的条目：

```bash
git -C /path/to/client.py update-index --add --cacheinfo 120000,<blob-sha>,deebot_client/hardware/a6hvwf.py
```

更省事的做法：在 Linux/macOS 或 WSL 里

```bash
cd /path/to/client.py
ln -s ilt3k8.py deebot_client/hardware/a6hvwf.py
```

或者用本仓库的脚本（同目录 `make_symlink.py`）：

```bash
python make_symlink.py /path/to/client.py --donor ilt3k8
```

提 PR 前确认 `git status` 里是 `typechange: ... a6hvwf.py` 而不是新增普通文件——
普通文件也能被上游接受，但软链接才是它们的既有约定。

## 提 PR 之前自检

- [ ] `python -m pytest -q` 在上游仓库里全过
- [ ] `python -m ruff check .` 干净
- [ ] 只加了一个文件，没有顺手改别的东西
- [ ] PR 描述里带上了真实 class、btName、固件版本
- [ ] 明确写了"已通过官方 Ecovacs 集成本地验证"以及验证了哪些能力

## 合并之后

上游发版 → HA 升到带该 `deebot-client` 版本 → 本集成会在「修复」里提示
"官方已支持，可以删除"，此时删掉即可；实体 ID 与历史数据都保留。

# 回归上游（可选，但强烈建议）

本项目只是"用户侧过渡层"。真正的修复在上游
[DeebotUniverse/client.py](https://github.com/DeebotUniverse/client.py)：新增
`deebot_client/hardware/a6hvwf.py`。

## 上游的约定

同协议机型用**软链接**表示，文件内容就是目标文件名。例：

```text
deebot_client/hardware/tquqs3.py  ->  fd60kt.py      # PR #1917（T50 OMNI Gen3）
```

所以 `a6hvwf`（DEEBOT X11 PRO OMNI）最标准的提交形式是：

```text
deebot_client/hardware/a6hvwf.py  ->  ilt3k8.py      # X9 PRO OMNI
```

## 步骤

1. Fork `DeebotUniverse/client.py`，检出 `dev` 分支。
2. 在检出目录里生成软链接：

   ```bash
   python upstream/make_symlink.py /path/to/client.py --donor ilt3k8
   ```

   Windows 没有开启开发者模式时脚本会退化为"再导出模块"，功能等价，
   但**提 PR 前请改成真软链接**（Linux/macOS 或 `git update-index --add --cacheinfo 120000,...`）。

3. 跑一遍上游测试：

   ```bash
   python -m pytest -q
   ```

4. 提 PR，标题参考：`Add support for DEEBOT X11 PRO OMNI (a6hvwf)`。
   PR 描述里请附上设备日志片段，证明 class 与关键字段：

   ```text
   'class': 'a6hvwf'
   'btName': 'ECOVACS-a6hvwf-0850'
   ```

   以及已验证可用的能力（清扫/回充/水量/风量/地图/耗材等）。

## 合并之后

- 上游发布 → HA 升级到带该版本的 `deebot-client` → 卸载本集成。
- 实体 ID、历史数据、自动化都不受影响：class 相同，能力来源相同。

## 如果发现档位不对

如果 X11 Pro 的某些能力与 X9 PRO OMNI 不一致（例如新增基站动作、耗材项不同），
那就不是软链接能解决的了，需要**复制一份模块再改**：

```bash
cp deebot_client/hardware/ilt3k8.py deebot_client/hardware/a6hvwf.py
# 然后按 capabilities.py / events 的定义调整
```

这种情况下请把差异一并反馈到本仓库 issue，本项目的档位表也会同步更新。

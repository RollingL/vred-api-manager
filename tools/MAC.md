# VRED API Manager · 离线资料库

用 Codex 或 Claude Code 打开包含 [版本目录](INDEX.md) 的整个资料库。图形版可在「设置」页点击「打开资料库」定位。独立应用默认保存在用户主目录的 `VRED-API-Library`，Windows 也可沿用旧版管理器目录。离线 ZIP 解压后目录为 `VRED-API`。打开应用，在「资料库」页查询官方版本即可更新，使用「查询」和「对比」页无需另外安装 Python。请将个人代码放在 `projects/` 或单独的工程目录内，避免修改 `versions/` 里的原件。

例如，可以这样提问：

> 请读取根目录的开发约定，根据 INDEX.md 中的默认版本，开发一个列出当前所选节点的插件。请逐项核对 API 并附上文档出处，最后给出宿主测试步骤。

在版本目录内执行 `python3 lookup.py vrNodeService.findNode --detail`。也可以从根目录运行 `python3 compare.py` 选择两个已收录的版本。查询和比较只依赖 Python 3.9 以上的标准库。没有 Python 也能直接阅读 Markdown、JSONL 和文档原文。

版本目录中如有 typings/，可将其设为编辑器的 Python 类型查找路径。同一工程选定一个版本即可。这里不含 VRED 运行库。插件最终需要回到对应版本的 VRED 中验证。原始资料及示例的权利归原权利人所有。

## 针对 2026 开发

如果目录里已收录 `2026.2`，可使用 `python3 versions/2026.2/lookup.py vrNodeService.findNode --detail` 查询官网版。其 API_MAP.md 说明了文档范围、个别原文问题和来源。其他版本请替换目录名。示例提问如下。

> 请按本地 VRED 2026.2 官网文档编写脚本。在插件入口使用宿主提供的服务，不使用 2027.2 新增接口。请先核实方法签名和返回值，列出文档依据与 Windows 上的测试步骤。

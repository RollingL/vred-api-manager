# VRED 脚本开发约定

1. 首先读根目录 INDEX.md。用户指定的版本优先，否则使用 INDEX.md 标出的默认版本。若缺少精确目标版本，明确说明，不能仅依据新版声明保证旧版兼容。
2. 在相应 versions/<版本>/ 下查 API_MAP.md、docs/v2-overview.rst.txt、inventory.json。执行 `python3 versions/<版本>/lookup.py vrNodeService.findNode --detail` 核对重载、必填参数、返回类型、弃用和信号。命令支持 --members、--examples、--api v1、--json。无 Python 时搜索 api.jsonl，对应 file、line 和 end 标出原文与行号。枚举值可用简写查询，例如 vrScenegraphTypes.TransformNode，结果会显示完整名称。约束、网页接口、命令行等说明文章在 docs/guides/（若有）。用 inheritance.json 追查基类。仅查任务相关条目。
3. 新代码优先用 v2，必填参数按位置传递。脚本插件主入口与辅助模块的导入规则可能不同。2027.2 之前不要显式导入服务单例。插件入口可使用宿主注入的服务，类型、枚举、Qt 和信号用法以目标版本文档及示例为准。v1 的索引名称不一定等同调用路径。
4. 支持多个版本时查 changes/ 并逐版核对涉及的接口。可运行 `python3 compare.py 旧版本 新版本`。索引差异仅反映文档变化，不保证二进制及运行行为一致。typings/ 是可选静态声明，原件在 reference/。发生冲突时引用原文路径、行号并标记待实测项。
5. 新开发代码放 projects/ 或用户指定目录。保持 versions/ 中的资料不变。Mac 上可以做语法与模拟测试，最终在 Windows VRED 中验证界面、场景和重载。不要自动执行参考示例，部分示例会清空或修改场景。
6. 用户只说年度时，用该年度的目录，例如“VRED 2026”对应 2026.2，“VRED 2023”对应 2023。官网每个年度只有一份文档，2021、2022、2023 没有标明小版本。说明使用的版本，若用户的 VRED 是更早的小版本，不要使用 lookup.py 标有更新版本 `[new in …]` 的接口，也不要使用 `[parameters or overloads changed in …]` 里后来增加的参数。标有 `unknown release` 的接口请注明未验证。标记来自官方更新说明，保存在 changes/new_in_<版本>.json，可能有遗漏。没有该文件时，直接阅读该版的更新说明。官网 2024 年度的文档混入了 2025 的接口，它们会标成 `[new in 2025…]`，不能用于 VRED 2024。优先读该版 API_MAP.md 的注意事项。sources.json 可追溯网页。summary_only 表示仅有摘要。不得用其他年度的类型文件填补缺失的声明。

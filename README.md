# VRED API Manager

在 Mac 或 Windows 上按年份下载 Autodesk VRED Python API 英文文档和示例，保存历史版本，生成可搜索的本地资料库。支持 2021 年起的年度帮助，无需安装 VRED。

## 自动检查软件更新

**从 3.2.0 开始，检查和安装更新无需登录或配置令牌。** 3.0 和 3.1 用户直接从 [Releases](https://github.com/RollingL/vred-api-manager/releases) 选择 Windows x64、Mac Apple 芯片或 Mac Intel 对应的文件，退出旧程序后在原位置替换一次。资料库文件夹保持原样。

1. 默认启动时检查，长期开启时每 24 小时检查一次。可以在「设置」页关闭自动检查，或随时点击「检查更新」。发现新版本时，窗口右上角会显示提示。
2. 点击「升级并重启」。应用会检查文件大小、SHA-256 和新版启动情况，再原位替换。资料库、配置文件、查询资料和个人项目不移动。更新应用不会触发 VRED 文档下载。
3. 应用所在目录需可写。若网络、系统权限或签名检查阻止操作，请点击「查看发布页」手动下载。

软件更新只获取公开的发布信息和适配当前平台的安装包，不上传本地资料。新版不会读取或删除旧版保存在系统凭据库的令牌。如果曾专门为本工具创建令牌，可在 [GitHub 令牌设置](https://github.com/settings/personal-access-tokens) 中自行撤销。

**维护者发布**　在 `updater.py` 增大 `VERSION`（三段数字）并提交至 main。构建流程验证应用、模拟替换与重启、匿名下载并校验已有版本，再按平台分别发布。相同版本的构建号不触发重复升级。支持 `vX.Y.Z`、`vX.Y.Z-windows.N` 与 `vX.Y.Z-build.N`。草稿与预发布版本均会跳过。

## 独立 Windows 应用

在 [Releases](https://github.com/RollingL/vred-api-manager/releases) 中找到 Windows x64 版本，下载 `VRED-API-Manager-Windows-x64.exe` 后双击即可。程序内置 Python、Qt 和 HTTPS 证书，首次启动需要几秒钟。无需安装依赖或运行批处理。程序未使用商业代码签名证书，下载后可根据同一发布页的 SHA-256 文件核对。

- **从官网下载**　在「资料库」页点击「查询官方版本」，列出 Autodesk 现在提供的每个版本、更新日期和本机状态，再点击对应的「下载」或「更新」。不需要安装 VRED，下载期间可以继续查询。官网每个年度只保留最新的一份，旧的小版本会被覆盖，无法单独下载。
- **从本机提取**　选择自动识别的安装版本，点击「提取」。如果安装在其他位置，点击「选择目录…」并选中含 `doc/_sources` 的 VRED 安装根目录。安装目录内的脚本插件和 UI 也会进入本地离线包，请留意个人文件。
- **查询和对比**　在「查询」页边输入边出结果，点击蓝绿色的名称可以继续查看。收录至少两个版本后，「对比」页会列出消失、弃用、变化和新增的接口，并在 `changes/` 保存 Markdown 和 JSON 报告。
- **交给 AI 使用**　在「资料库」页复制给 AI 的说明，粘贴到脚本项目的 `CLAUDE.md` 或 `AGENTS.md`。查询时也可以用「复制给 AI」复制单个接口的写法和出处。
- **沿用旧资料**　将 EXE 放到旧资料库根目录，或与名为 `VRED API Manager` 的旧资料库文件夹并列。程序会查找含 `INDEX.md` 和版本快照的旧资料库。其他位置启动时默认使用 `%USERPROFILE%\VRED-API-Library`。在「设置」页确认位置。升级时在原位置替换 EXE 即可，个人项目与文档保留在本机。

开发者可以在 Windows x64 的 Python 3.12 虚拟环境中执行 `python -m pip install -r requirements-desktop.txt` 和 `python build_windows.py`。脚本会运行测试，在 `dist/` 生成 EXE 和 SHA-256 校验文件，并用独立进程验证启动和建库。

## 独立 Mac 应用

从 [Releases](https://github.com/RollingL/vred-api-manager/releases/latest) 下载适合本机的 ZIP。Apple 芯片选择 `arm64`，Intel 选择 `x86_64`。解压后将 `VRED API Manager.app` 拖入「应用程序」，双击打开。已内置 Python 和 Qt，无需安装依赖，也无需启动终端。GitHub 的 Source code 下载项仅含源码。

首次打开时，如果 macOS 提示无法验证开发者，请先核实来源。该构建仅采用本地签名，没有 Apple Developer ID 和公证。如确认信任，请参阅 [Apple 打开 App 说明](https://support.apple.com/zh-cn/102445)。

- 在「资料库」页点击「查询官方版本」，选择一个版本后点击「下载」或「更新」。窗口右上角显示进度，期间可以继续查询。重复下载不会覆盖旧快照。
- 在「查询」页搜索，例如 `vrNodeService.findNode`，或只输入 `select node` 这样的几个单词。收录两份资料后，「对比」页会列出差异。
- 在「资料库」页可以设置默认版本，并复制给 AI 的说明，粘贴到脚本项目的 `CLAUDE.md` 或 `AGENTS.md`。
- 在「设置」页点击「打开资料库」，用 Codex 或 Claude Code 打开 `~/VRED-API-Library`。此目录与旧版共用，替换 App 会保留数据。应用不会将本地资料回传 GitHub。

## Mac 源码运行方式（可选）

以下步骤仅适用于脚本版。若要从源码构建图形版，请在 macOS 上使用 Python 3.12 虚拟环境，运行 `python -m pip install -r requirements-mac.txt` 和 `bash build_macos.sh`。成品位于 `dist/`。

1. [下载项目 ZIP](https://github.com/RollingL/vred-api-manager/archive/refs/heads/main.zip)，解压到固定位置。若终端中 `python3 --version` 不可用或版本太低，先安装 [Python 3](https://www.python.org/downloads/macos/)。
2. 双击 **`VRED API Manager.command`**。选择 **下载或更新 VRED 2026** 或 **下载或更新 VRED 2027**。也可选择 **输入其他年度**，支持 2021 年起。下载进度显示在终端，完成后 Finder 打开资料库。
3. 用 Codex 或 Claude Code 打开 **`~/VRED-API-Library`**。在 Finder 中按 ⇧⌘G 可直接输入该路径。先看 `INDEX.md`，根目录的 `AGENTS.md` 与 `CLAUDE.md` 提供查询指引。
4. 再次选择同一年份即可检查官网更新。选择 **设置默认开发版本** 可以固定目标，`latest` 跟随本地最新版本。收录两份以上资料后可以选择 **对比两个版本**。每次更新会自动生成相邻版本报告。

例如，收录 2026 年度文档后，可以告诉编程助手

> 请根据 INDEX.md 确认本地 VRED 2026 资料的小版本，开发一个显示当前所选节点名称的插件。先用 lookup.py 核实方法签名，列出本地文档出处和在 VRED 中的验证步骤。

**升级程序**　下载新版源码后替换工具目录即可。历史版本、默认设置、日志及个人工程保存在用户主目录下的 `VRED-API-Library`，请单独备份。资料库中的 `VRED-API-Mac.zip` 是离线参考包。管理器不会把资料或工程上传到 GitHub。

**终端启动**　如果下载的启动文件缺少执行权限或系统无法打开，请在终端输入 `cd `，将解压后的工具文件夹拖进终端并回车。确认源码可信后运行以下命令。第一条使用选择窗口，第二条只显示文字菜单。

```sh
python3 -I -B -X utf8 mac.py
python3 -I -B -X utf8 mac.py --terminal
```

也可以运行 `python3 -I -B -X utf8 manager.py --web 2027` 直接更新某一年。若出现证书验证错误，使用 python.org 安装包的用户可运行对应 Python 安装目录里的 `Install Certificates.command` 后重试。若官网尚未发布对应年份或更改了页面结构，请查看资料库中的 `update.log`。

## 官网资料的范围

工具校验年份、产品、语言与目录，再按更新说明标记可识别的小版本。官网按年度提供资料，无法任选历史补丁。同时收录上一年度后，查询结果会按官方更新说明标出接口从哪个小版本开始提供，例如 `[new in 2027.2]`，方便用 2027.2 的文档为 2027.1 写脚本。更新说明没有写到的接口标为 `unknown release`。升级应用后，在「资料库」页点击「重新打包」即可为已有资料补上标记。

3.3.0 从同一份官网文档里读出更多接口，补上旧版接口（v1）的常量和以前查不到的函数，改正官网标题里的错字，并补全弃用标记。升级后点击「查询官方版本」，对显示「更新索引」的年度各点一次。目录名不变，项目里的路径无需修改。后续年度需要官网发布且页面格式仍受支持。官网版不含安装包里的 `.pyi` 类型文件、配套 UI 或 VRED 运行库。代码可在 Mac 上编写和做静态检查，实际行为仍需在目标版本 VRED 中验证。

## Windows 脚本版启动方式（可选）

**要从 Autodesk 下载，请双击 `官网下载 VRED API.bat`。** 官网下载支持 2021 年及以后的年度。要读取本机安装的文档和类型文件，仍可双击 `更新 VRED API.bat`，本机提取仅支持 2026 及以后的安装。

### 只选年份，从官网下载

1. Windows 电脑上解压整个工具包，双击 `官网下载 VRED API.bat`。可用任一安装的 VRED 自带的 Python 3.9+，或独立的 Python 3.9+。不需要安装目标版本的 VRED。
2. 输入 `1` 选择 2026，`2` 选择 2027，也能直接输入 2021 起的四位年份。输入 `0` 或空回车退出。官网发布后续年度后，可输入对应年份尝试。未发布或网页结构不兼容时，工具会报告错误。
3. 等待下载、校验、生成索引和差异报告。出现“官网下载完成”后，把同目录的 `VRED-API-Mac.zip` 复制到 Mac。此操作无须再运行本机更新。

官网按年度提供英文帮助，包括接口文档、示例和说明文章（保存在 `docs/guides/`）。工具以更新说明中的最新标题标记小版本，无法单独选择历史补丁。不能核实时只标年份。官网提供接口文档和示例，未附安装版的 .pyi 和插件 UI。按页来源在各版的 sources.json，索引和注意事项见 API_MAP.md。示例只作为文字保存，不会自动运行。

重复选择同一年份会重新检查官网内容。相同网页不会产生重复快照。只有转换规则改进时，直接更新原目录，目录名不变。网页内容变化、原目录被手动改过或同版本已存在本机资料时，新增本地修订目录，例如 `2027.2-r2`。选定下载年份不会修改 config.json，使用 Mac 资料时可告诉 AI 具体目录名。

网络中断后，在 24 小时内重新选择相同年份可继续。每次恢复都会重新读取主目录并校验已缓存页面。缓存位于 `.downloads/`，不会进入 Mac ZIP。若提示下载失败，请查看 update.log 并确认可访问 help.autodesk.com。下载阶段失败时保留已收录版本与上次生成的 ZIP。

### 从 Windows 导出离线资料

1. 在本机保留整个 `VRED API Manager` 文件夹。若拿到的是 Windows 工具 ZIP，先解压到可写目录，路径尽量短。
2. 双击 `更新 VRED API.bat`。窗口会显示识别到的安装目录、版本、数量和警告。看到“更新完成”后按任意键关闭。查看生成的 `INDEX.md` 可以确认默认目标和各版本提取结果。
3. 将同目录的 **`VRED-API-Mac.zip`** 复制到 Mac，解压到新位置。用 Codex 或 Claude Code 打开整个 `VRED-API` 文件夹。根目录已附 `AGENTS.md` 和 `CLAUDE.md`。自己的工程请另行保存，更新资料时不要覆盖已有项目。
4. 例如，可以告诉 AI “请基于本地 VRED 2027.2 资料开发一个只读选择面板，用 lookup.py 检查 API 并给出文档出处”。换目标时直接指定已收录的版本。

## 历史和对比

Mac 的资料库位于 `~/VRED-API-Library`。Windows 脚本版把资料保存在管理器目录，独立版可通过「打开资料库」确认位置。首次运行时按需下载。资料库结构如下。

| 位置 | 用途 |
| --- | --- |
| `versions/` | 每个目录都是独立快照，含文档、示例、查询工具、索引、清单、可用的类型文件及 SHA256SUMS。请保持原样，只有查询工具 lookup.py 会随应用更新。 |
| `changes/` | 每次更新自动生成相邻版本的 Markdown 和 JSON 报告。手动比较生成的非相邻报告保存在当地电脑。 |
| `projects/` | 供个人工程使用。自动更新和 Mac 打包不会包含这里的内容。 |
| `update.log` | 更新记录，含本机路径，只在本地保留。 |
| `config.json` | 自定义安装路径和默认开发目标。 |
| `VRED-API-Mac.zip` | 所有已收录快照、相邻版本差异、比较脚本、版本目录及 AI 指引。 |

**查看差异**　双击 `对比版本.bat`，在窗口中输入两个已收录的完整版本名，或直接按两次回车比较最近两份。只有一份时会提示等待新版本。Mac 上在根目录运行 `python3 compare.py` 也可比较。

报告区分新增、在新版文档中未找到、声明变化和新增弃用标记。按 v1/v2 和完整名称分组，比较重载、参数、默认值、文档给出的类型、返回值和直接基类。变更行链接到对应的文档，部分查看器需要手动跳到所示行号。仅改说明文字，或只有空格、引号、类型写法（如 `integer` 与 `int`）不同，通常不会算作接口变化。改名、缺页、未描述的行为变化或文档格式变化需要人工复核。

**保留历史**　相同快照不会重复写入。相同版本号下的构建号、资料或生成内容发生变化时，追加 `-r2`、`-r3` 等本地修订号。修订号不是 Autodesk 版本号。即使 Windows 卸载旧版，管理器也会保留其已收录快照。请定期备份整个管理器目录。重新安装工具时保留原有 versions/ 和 config.json。

## Windows 可选配置

如需修改默认值，将 `config.example.json` 复制为 `config.json` 再编辑。

本机更新读取 Windows 安装注册表、Program Files 下的 Autodesk 目录、`VRED_ROOT` 和自定义路径。用软件识别标记 `.swidtag` 确认版本，缺少时尝试用本地 v2 更新说明推定，并提示核对。官网下载功能独立运行，无需填写安装目录。

默认 `target_version` 为 `latest`，按数字选资料库中最高的版本和修订。要一直针对某版开发，编辑 `config.json` 并重新运行更新。路径可填安装目录或其 Autodesk 父目录，使用正斜杠。例如

```json
{
  "install_paths": ["D:/Autodesk/VREDPro-19.2"],
  "target_version": "2027.2"
}
```

## 遇到问题时

- **没有 Python**　批处理会寻找 VRED 自带的解释器，再尝试系统 Python 3.9 或以上。非标准安装可将环境变量 `VRED_MANAGER_PYTHON` 指向可信的完整 `python.exe` 路径，并在配置中填写 VRED 安装目录。只需要标准库。
- **没有 API 文档**　需要安装目录内具有 `doc/_sources` 的 VRED 文档。未识别到 v2 方法时不会写入该版快照。缺少可选的 `.pyi` 或部分示例时会保留可用资料，缺项见 `inventory.json`。如未来安装结构改变，可能需调整 tools/ 中的提取脚本。
- **校验失败**　不要直接在 versions/ 中开发或修改原件。先移出新增的文件，或从备份恢复损坏的快照。打包只在校验通过后替换上一个 ZIP。若有某个安装提取失败，其他成功版本仍可打包，请以 INDEX.md 和日志为准。
- **更新范围**　两种更新方式都只更新资料库。使用本机更新时会提取安装目录 `lib/plugins/WIN64/Scripts` 中的 .py 和 .ui。若自己也在这里放过插件，请注意这些文件会随资料进入 ZIP。原始文件及示例的权利归原权利人所有。

## 可选命令行

在本目录使用 Python 3.9 或更高版本运行。`--source` 仅提取指定路径，`--pack-only` 只重建已有资料包，回归测试使用临时模拟数据。

```powershell
python -I -B -X utf8 manager.py --web 2027
python -I -B -X utf8 manager.py --source "C:\Program Files\Autodesk\VREDPro-19.2"
python -I -B -X utf8 manager.py --pack-only
python -I -B -X utf8 test_manager.py
```

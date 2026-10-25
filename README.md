# 暨南大学教务系统（jwxk）选课脚本。

项目包含两个核心脚本：

- `get_cookies.py`：打开浏览器登录，提取并校验 `cookies` 与 `token`，同时获取学生信息和选课轮次列表，保存到本地文件。
- `jwxk.py`：读取本地凭据和课程配置，按每个课程匹配的批次码轮询提交志愿选课请求。

## 目录说明

- `get_cookies.py`：获取并校验登录态 + 学生信息。
- `jwxk.py`：发送志愿选课请求。
- `query_course.py`：查询可选课程（按筛选条件搜索）。
- `query_selected.py`：查询已选课程（当前学期所有已中选的课）。
- `export_schedule_pdf.py`：将课表 JSON 导出为单页 PDF 课表。
- `export_schedule_excel.py`：按指定教学周导出可视化 Excel 课表。

（脚本生成的文件）
- `cookies.json`：登录后保存的 cookies。
- `token.json`：登录后保存的 token。
- `student_info.json`：学生基本信息 + 所有选课轮次（含批次码、名称、时间窗口）。
- `volunteer_response.jsonl`：选课接口响应日志（JSONL 格式，每行一条记录）。

（用户编辑的配置文件）
- `course_batch.json`：教学班ID → 批次码 的映射，需用户自行填写。

## 运行环境

- Windows（当前项目在 Windows 下开发）
- Python 3.9+
- 已安装 Chrome 浏览器

Python 依赖：

```bash
pip install requests selenium openpyxl reportlab
```

说明：

- `selenium` 启动 Chrome 时需要可用的驱动环境。新版 Selenium 通常可自动处理驱动；若失败，请检查本机 Chrome 与驱动兼容性。

## 快速开始

### 1. 获取登录态和学生信息

```bash
python get_cookies.py
```

执行后会：

1. 打开选课系统登录页。
2. 你手动完成登录。
3. 终端回车后脚本自动提取并校验 token。
4. 尝试从页面自动提取学号（失败则手动输入）。
5. 请求学生信息接口，获取选课轮次列表。
6. 生成/更新 `cookies.json`、`token.json`、`student_info.json`。

终端会打印所有可用选课轮次的摘要，含批次码和时间窗口。

### 2. 配置课程批次映射

编辑 `course_batch.json`，**初次使用需要新建此文件**。为每个目标课程填写对应的批次码：

```json
{
  "1234567890": "io93nnd8amnmn34ofysagvcbje4effax",
  "1234567890": "io93nnd8amnmn34ofysagvcbje4effax"
}
```

批次码来源：`student_info.json` → `electiveBatchList` 中对应轮次的 `code` 字段。不同课程可能属于不同选课轮次（专业课 / 通选课），需要分别匹配。

### 3. 启动选课循环

```bash
python jwxk.py
```

脚本会：

- 从 `student_info.json` 加载学号。
- 从 `course_batch.json` 加载课程→批次映射。
- 按课程列表轮询提交（每秒一次），每个课程使用各自匹配的批次码。
- 将每次请求的响应以 JSONL 格式追加写入 `volunteer_response.jsonl`。

### 4.提前验证脚本是否生效
在选课时间前按照步骤开始选课后，如果`msg`显示"当前时间不在选课开放时间范围内"，则表示脚本已正常运作。如果显示其他，请检查你的设置。


## 其他脚本说明

### 查询可选课程（`query_course.py`）

按筛选条件搜索当前可选课程，用于选课前浏览课程信息、查看容量和冲突情况。

```bash
python query_course.py                     # 使用 query_config.json 中的配置
python query_course.py "大学生职业生涯规划"   # 命令行指定搜索关键词
python query_course.py --page 1            # 查询第 2 页（页码从 0 开始）
```

**前置条件**：先运行 `get_cookies.py` 登录，确保 `cookies.json`、`token.json`、`student_info.json` 存在。

**配置文件 `query_config.json`**（仓库中已有示例）：

```json
{
  "electiveBatchCode": "d7d8c03b35884aa88ae2b9887f4f8a51",
  "isMajor": "1",
  "campus": "",
  "teachingClassType": "QXKC",
  "filters": {
    "KCXF": "0.5",
    "SKXQ": "1"
  },
  "pageSize": "10",
  "pageNumber": "0"
}
```

- `electiveBatchCode`：选课批次码，来自 `student_info.json` → `electiveBatchList`。
- `isMajor`：`"1"` 为专业课，`"0"` 为通选课。
- `filters`：筛选条件，如 `KCXF`（课程学分）、`SKXQ`（上课校区）、`KKDWDM`（开课单位）等，值为中文名时会自动通过 `SXDM.json` 转码（这个转码字典映射还没有完善，慎用）。
- `searchName`：搜索关键词（命令行为准，配置文件中的会被覆盖）。

**建议优先使用配置文件查询**
结果保存到 `query_results/` 文件夹，包含完整 JSON 和可读文本日志。

### 查询已选课程（`query_selected.py`）

查询当前学期所有已中选的课程（按选课批次分别查询），用于确认选课结果。

```bash
python query_selected.py
```

**前置条件**：先运行 `get_cookies.py` 登录，确保 `cookies.json`、`token.json`、`student_info.json` 存在。

脚本会自动遍历 `student_info.json` 中的所有选课批次，对每个批次查询已中选课程并汇总。结果保存到 `selected_results/` 文件夹，包含完整 JSON 和按批次汇总的可读文本日志。

### 导出完整学期的 Excel 课表（`export_schedule_excel.py`）

根据课表 JSON 中的周次位串，在同一个 Excel 文件中生成每个教学周的独立工作表，可处理单双周和非每周课程：

```bash
python export_schedule_excel.py
```

脚本默认读取 `selected_results/` 下最新的 `selected_courses_*.json`，自动识别实际周数，生成
`selected_results/course_schedule_all_weeks.xlsx`。每个工作表对应一周，最后附带全部课程明细。
如果需要覆盖自动识别的周数，可以使用 `--week-count 18`。


## PDF 课表导出与跨平台字体

PDF 导出支持 Windows、macOS 和 Linux，会自动搜索系统及用户字体目录，
选择可嵌入 PDF 的中文字体。GUI 和命令行共用此逻辑，无需另外配置。
字体会嵌入 PDF，查看课表的设备无需安装同一字体。

- Windows：自动查找黑体、宋体、微软雅黑等字体，支持非 C 盘系统目录。
- macOS：自动查找宋体、黑体、Arial Unicode 等字体。
- Linux：自动查找文泉驿、Noto CJK、Droid Sans Fallback 等字体，包含
  `/usr/share/fonts`、`/usr/local/share/fonts`、`~/.local/share/fonts`（遵循
  `XDG_DATA_HOME`）和 `~/.fonts`。无需图形桌面。

Linux 精简系统通常需要先安装中文字体。例如 Debian/Ubuntu：

```bash
sudo apt install fonts-wqy-zenhei
```

也可以通过环境变量指定字体（路径可以含空格）：

```bash
# macOS / Linux
export JNU_PDF_FONT="/path/to/chinese-font.ttf"
python export_schedule_pdf.py
```

```powershell
# Windows PowerShell
$env:JNU_PDF_FONT = "C:\path\to\chinese-font.ttf"
python export_schedule_pdf.py
```

指定字体后仅使用该字体；路径错误、字体损坏或缺少中文时会给出提示。
ReportLab 不支持嵌入 CFF 格式的 OpenType 字体，部分 Noto CJK、苹方字体属于
此类，自动搜索时会跳过它们。若没有可用字体，请安装文泉驿或指定支持中文的
TrueType 字体；不会退回到缺少中文的默认字体。

## 返回码与常见提示

- `code = "2"` 且 `msg` 类似"该课程已经存在选课结果中"：表示该课已在你的结果里。
- `msg = "未查询到登录信息"`：登录态失效，先重新运行 `get_cookies.py`。
- `code = "302"` 且提示"身份不一致"：通常与登录态异常有关，优先重新获取 cookies/token。

## 桌面界面（GUI · Beta）

Windows 桌面 GUI 目前为 Beta 版本，整合了登录、课程查询、目标配置、选课提交、已选查询和课表导出：

```bash
pip install -r requirements-gui.txt
python gui.py
```

界面包含「准备」「找课」「目标与运行」「已选与课表」四页：

1. 在「准备」页打开 Chrome，手动登录选课系统后，返回界面点击「完成登录并验证」。如果自动识别学号或 token 失败，可填写备用值再试。已有凭据也可以点击「验证已保存的会话」。
2. 在「找课」页选择批次、课程类别和关键词，点击「查询在线课程」。结果保存到 `query_results/`，并可加入目标列表。
3. 在「目标与运行」页填写教学班 ID 和对应的选课批次。点击「开始提交」后才会发送真实选课请求；可以暂停或停止。轮次未开放时等待，轮次结束后停止；接口接受后会查询已选结果核实。请求中的 `isMajor=1`、`campus=1`、`teachingClassType=QXKC` 沿用 `jwxk.py` 的固定值。
4. 在「已选与课表」页点击「在线刷新已选」，再按周查看课表或生成 PDF、Excel。

目标的教学班 ID → 批次码仍保存在 `course_batch.json`。本地凭据文件存在不代表会话仍有效。界面启动和切换页面不会自动访问教务系统。提交响应写入 `volunteer_response.jsonl`。

可生成界面截图：

```bash
python gui.py --page run --screenshot gui_preview_run.png
```

## 常见问题

### 1) 浏览器打开了但提取不到 token

- 确认已进入选课系统页面（不是统一认证中间页）。

### 2) 一直提示未登录

- 先删除旧的 `cookies.json`、`token.json`、`student_info.json`。
- 重新运行 `python get_cookies.py` 完整登录。
- 再运行 `python jwxk.py`。

## 注意事项

- GUI 和 CLI 共用 `cookies.json`、`token.json`、`student_info.json`、`course_batch.json`、`query_config.json`、查询结果及提交日志。可以交替使用；不要同时运行 GUI 的「开始提交」和 CLI 的 `jwxk.py`，否则会对同一批课程重复发出请求，日志也可能交错。
- 在 GUI 中修改目标后，已启动的 `jwxk.py` 不会自动重新读取 `course_batch.json`，需停止并重新运行；CLI 更新了本地文件后，点击 GUI 的「刷新本地数据」。查询和课表导出也会写入共用目录，避免两边同时生成同名文件。
- 通过任一方式重新登录后，另一边正在使用的旧会话可能失效。切换前先停止提交任务，再验证会话或重新登录。
- 同一账号在其他设备登录教务系统，也可能使这里保存的 cookies 失效。
- `cookies.json`、`token.json`、`student_info.json` 属于敏感凭据和个人信息，不要外传。
- 目前尚不清楚请求间隔过短会不会被限制，调节间隔需谨慎，后果自付。
- 本脚本仅供学习与个人使用，请遵守学校选课系统相关规定，严禁用于任何形式的商业用途。
- 脚本有随时过期无法使用的风险，不一定保证可以使用。每次使用前请自行检查脚本是否正常运作。
- **如果你发现了bug**，你可以提issue告诉作者，作者可能会不定期查看（即使作者可能不会怎么修）。

# 暨南大学教务系统选课助手 JNU_

命令行和 Windows 桌面界面（Beta）共用登录、查课、选课检查、提交与核实、课表导出逻辑。两端可以交替使用同一份登录资料和目标清单。

**只想查课或检查资格时，使用 `query_course.py` 或 `jwxk.py --check`。无参数运行 `jwxk.py` 会启动真实选课任务。**

## 从旧版升级

原来的三步仍然适用。已有有效会话和目标清单时，可直接从第 3 步开始。

1. 运行 `python get_cookies.py`，在 Chrome 中完成登录。
2. 在 `course_batch.json` 中填写教学班 ID 和对应批次码，或在 GUI 中添加目标。使用已有目标时无需执行 `--switch` 或 `--add`。
3. 核对目标后运行 `python jwxk.py`，按 Ctrl+C 停止。**开放前每次启动都会对每个未开放目标真实提交一次**，明确被拒后等待开放。已核实选中或结果待核实的目标会退出本次循环。

`cli.py` 是各命令共用的辅助模块，无需单独运行。可用 `python jwxk.py --help` 查看选课参数，不会发送请求。其他变化见[更新日志](CHANGELOG.md)。

## 运行环境

- 使用 Python 3.9 或以上版本。桌面版需安装与所选 Python 版本兼容的 PySide6。
- 登录需要 Chrome。Selenium 会尝试自动管理驱动，启动失败时请核对浏览器和驱动版本。
- 在项目目录运行以下命令安装命令行依赖。只用桌面版可直接按下文「桌面界面」一节安装。

```bash
python -m pip install requests selenium openpyxl reportlab
```

## 快速开始

### 1. 登录并选择轮次

```bash
python get_cookies.py
python query_course.py --batches
python query_course.py --switch <批次码>
```

命令里的 `<批次码>` 和 `<教学班ID>` 均为占位符，使用时连同尖括号一起替换。登录时在 Chrome 手动完成认证，进入选课系统后回到终端按回车。程序会验证账号并列出各轮次的完整批次码、学期、教学周范围和开放时间。

`--batches` 可以随时刷新轮次。用 `--switch` 切换前先核对轮次名称。切换会重置关键词、筛选及页码，查询新轮次的第一页，成功后保存默认配置。仅临时指定轮次时用 `--batch <批次码>`。

### 2. 查课、查看详情并检查限制

```bash
python query_course.py --options
python query_course.py "高等数学" --source QXKC --clear --filter SKXQ=星期二
python query_course.py --detail <教学班ID>
python jwxk.py --check <教学班ID> --batch <批次码>
```

`--detail` 读取最近一次本地查询。详情包含教师、授课语言、学分、容量、剩余名额、课程属性、完整上课安排、考试和冲突信息。名额为容量减去已选人数的估算值。检查会在线查询系统列出的限制，不提交志愿。检查通过也不能保证最终选中。

### 3. 加入目标

```bash
python query_course.py --add <教学班ID>
```

`--add` 只把最近查询到的教学班加入本地清单，保留课程入口与批次，不覆盖同一班号的已有配置。也可以手动创建或编辑 `course_batch.json`。每个教学班只需对应一个批次码，下面是虚构示例。

```json
{
  "1234567890": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "1234567891": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
}
```

手动配置默认从全校课程提交。推荐班、方案内和重修课程建议直接从查询结果加入。查询结果的入口信息会保存在 `course_sources.json`，只对教学班 ID 和批次码同时匹配的目标生效。切换默认查询轮次不会改动已有目标。

### 4. 单次选课或循环提交

**以下命令会发出真实选课请求。请按需选择一种方式。**

| 命令 | 行为 |
| --- | --- |
| `python jwxk.py --once <教学班ID>` | 仅提交指定教学班一次。开放前也会发送真实表单，显示并记录教务系统的回复。 |
| `python jwxk.py --once <教学班ID> --batch <批次码> --source FANKC` | 明确指定单次提交的轮次及课程入口。 |
| `python jwxk.py` | 按 `course_batch.json` 循环处理全部目标，按 Ctrl+C 停止。 |
| `python jwxk.py --interval 3` | 将循环提交间隔设置为 3 秒，默认和最小值均为 1 秒。 |

单次选课优先使用显式参数，其次是已保存目标、最近查询中同一教学班的资料，最后使用默认查询批次和全校课程入口。提交使用学生资料的当前校区，按网页提交格式发送 `isMajor=1`。需要确认选课须知、另选实验班或其他额外步骤时，请到教务网页办理。

**每次启动循环，尚未到开放时间的目标也会按间隔各真实提交一次。** 开放前的请求在日志中标为 `_beforeOpen: true`。若明确被拒绝，该目标等到开放时间再继续。已结束的轮次会跳过。开放时段内仍未确认开放时，程序会再向教务系统查询。

收到受理提示、提示已经存在或发送超时后，程序会回查对应批次的已选排课，并核对教学班 ID。**结果待核实时，该目标会退出本轮循环，避免重复提交。** 请用 `python query_selected.py` 或网页复核。已核实的目标也会退出当前循环，原清单保留。

## 课程查询与个人信息

### 课程入口与筛选

`python query_course.py` 使用 `query_config.json` 的条件查询。关键词可填课程名称、教师、课程编号或教学班号。入口按轮次开放情况提供。

| `--source` | 网页入口 | 支持的筛选项 |
| --- | --- | --- |
| `QXKC` | 全校课程 | 排课单位 `KKDWDM`、校公选课类别 `XGXKLBDM`、学分 `KCXF`、校区 `campus`、慕课 `SFMOOC`、星期 `SKXQ`、起止节次 `KSJC` 和 `JSJC` |
| `TJKC` | 推荐班课程 | 课程类别 `KCLB`、课程性质 `KCXZ`、是否冲突 `checkConflict`、是否已满 `checkCapacity`、校区 `campus` |
| `FANKC` | 方案内课程 | 同推荐班课程 |
| `CXKC` | 本学期待重修课程 | 同推荐班课程，另支持重修类型 `CXCKLX` |

```bash
python query_course.py "计算机" --source QXKC --clear --filter SFMOOC=否 --filter KSJC=3 --filter JSJC=4
python query_course.py --source TJKC --clear --filter checkConflict=否 --save
python query_course.py --page 1 --size 10
python query_course.py --source FANKC --options
python query_course.py --profile --batch <批次码>
```

- `--options` 从教务系统刷新筛选字典。也可用 `SXDM.json` 补充本地映射。筛选项接受名称或代码，`--filter` 可重复指定。星期一至星期日对应 1 到 7，是否慕课的“否”对应 0，留空表示不限。
- `--clear` 在本次查询中清空原有筛选和关键词，`--save` 将成功查询的条件保存为默认值。命令行页码从 0 开始，桌面版从第 1 页开始。查询结果写入 `query_results/`，含 JSON 和文本日志。
- `--profile` 展示学生信息、对应轮次的学年学期和教学周、主辅修的学分上限、已选和剩余学分，以及在线人数。系统未提供的数据用“—”或提示说明。

### 已选和落选课程

```bash
python query_selected.py
python query_selected.py --lost --batch <批次码>
python query_selected.py --lost --view unread
```

默认查询所有轮次的已选排课，按教学班 ID 去重统计，保留同一班的多次上课安排。部分轮次查询失败时会列明，全部失败时保留原有课表。落选记录按轮次查看，`--view` 可选 `all`、`unread` 或 `read`，默认合并未读和已读，按记录去重。仅查询，不会将提醒标记为已读。

已选排课写入 `selected_results/selected_courses_*.json`，落选记录单独保存在 `selected_results/unsuccessful_*.json`，不会混入课表。导出前请先刷新已选，确认所需轮次查询成功。

### 导出完整学期的 Excel 课表（`export_schedule_excel.py`）

根据课表 JSON 中的周次位串，在同一个 Excel 文件中生成每个教学周的独立工作表，可处理单双周和非每周课程。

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

- Windows 会自动查找黑体、宋体、微软雅黑等字体，支持非 C 盘系统目录。
- macOS 会自动查找宋体、黑体、Arial Unicode 等字体。
- Linux 会自动查找文泉驿、Noto CJK、Droid Sans Fallback 等字体，包含
  `/usr/share/fonts`、`/usr/local/share/fonts`、`~/.local/share/fonts`（遵循
  `XDG_DATA_HOME`）和 `~/.fonts`。无需图形桌面。

Linux 精简系统通常需要先安装中文字体。Debian 和 Ubuntu 可使用以下命令安装文泉驿。

```bash
sudo apt install fonts-wqy-zenhei
```

也可以通过环境变量指定字体，路径可以含空格。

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

指定字体后仅使用该字体。路径错误、字体损坏或缺少中文时会给出提示。
ReportLab 不支持嵌入 CFF 格式的 OpenType 字体，部分 Noto CJK、苹方字体属于
此类，自动搜索时会跳过它们。若没有可用字体，请安装文泉驿或指定支持中文的
TrueType 字体。不会退回到缺少中文的默认字体。

## 返回码与常见提示

- 接口返回 `code="1"` 表示请求受理，程序会继续检查处理状态和已选结果。返回“该课程已经存在选课结果中”时也会核实。
- 提示“未查询到登录信息”“身份不一致”或登录跳转时，请重新登录。
- 命令行选课核实成功时退出码为 0，运行出错为 1，未全部核实或参数有误为 2。已选查询部分轮次失败时也返回 2。

## 桌面界面（GUI · Beta）

```bash
python -m pip install -r requirements-gui.txt
python gui.py
```

| 页面 | 可用操作 |
| --- | --- |
| 01 准备 | 打开 Chrome 手动登录后点击「完成登录并验证」，或验证已保存会话。每个轮次可复制完整批次码、查看个人信息与学分，点击「切换并查课」切换轮次。 |
| 02 找课 | 可设置每页 1–200 条，滚动到底部自动续页，也可点「加载更多」。本地筛选覆盖已加载的所有行。双击查看详情，可检查限制、加入目标或单次选课。 |
| 03 目标与运行 | 用班号和轮次添加目标，课程名从历史查询匹配。可编辑、移除、单次选课或循环提交。「清空目标」只移除本地目标，「清空记录」会永久清空两端共用的运行日志。 |
| 04 已选与课表 | 在线刷新已选，跨轮次相同排课只显示一次，保留不同时间的上课安排。周课表按实际节次合并显示课程、教师和地点。可查询落选记录并导出 PDF 或 Excel。 |

启动和切换页面只读取本地数据。GUI 查询成功后会保存默认条件。**确认「单次选课」或点击「开始提交」会发出真实选课请求。** 暂停或停止不会撤销已发出的请求。

本地预览可使用 `python gui.py --page run --screenshot gui_preview_run.png`，页面名可选 `ready`、`search`、`run` 和 `schedule`。截图可能包含个人信息，请勿直接外传。

## 常见问题

### 浏览器打开了但无法识别学号或 token

请先完成学校统一认证，进入选课系统后再确认。自动识别失败时可以在本地终端按提示输入，或在 GUI 登录页填写备用学号和 token。

### 已保存登录文件，仍提示会话过期

停止正在提交的任务，重新运行 `python get_cookies.py` 或在「准备」页重新登录。用 `python query_course.py --batches` 检查新会话和轮次。换学期后请重新核对目标课程与批次的对应关系。

### 如何确认配置正确

用 `--check` 只检查限制。要验证提交链路，可在开放前对确实想选的教学班使用「单次选课」或 `python jwxk.py --once <教学班ID> --batch <批次码>`。收到“当前时间不在选课开放时间范围内”说明提交接口已返回时间限制，无法保证开放后一定选中。若系统提前受理，可能实际选中。

## 注意事项

- CLI 和 GUI 共用项目根目录的 `volunteer_response.jsonl` 运行日志。含 `_localState` 的行记录等待开放、未开放、轮次结束或等待期间停止，表示该次没有提交。等待状态不变时不会反复写入。实际提交每次记一行，需要回查时核实后写入，`_verification` 区分已核实选中和待核实。
- 两端都使用进程锁 `.registration.lock`，同一目录同时只允许一个提交任务，等待或暂停期间仍持有锁。进程退出后锁会释放，文件可以保留。不同项目副本之间无法互斥。
- 改动配置前先停止任务。已启动任务不会自动重新读取目标，程序会阻止在提交任务期间保存目标。CLI 更新文件后，点击 GUI 的「刷新本地数据」。GUI 在提交前会核对账号，使用已保存目标时还会检查配置是否变更。两端不要同时修改配置或导出同名文件。
- 重新登录或在其他设备登录同一账号，可能使旧会话失效。`cookies.json`、`token.json`、`student_info.json`、结果和日志包含敏感信息，不要分享或提交到 Git。仓库跟踪 `query_config.json`，提交前也请检查是否含有个人查询条件。
- 请遵守学校选课规则。本项目仅供个人学习使用，禁止商业用途。教务系统接口可能随学期调整，遇到异常请在网页核对结果。反馈问题时请先移除凭据和个人信息。

## 代码结构

| 模块 | 职责 |
| --- | --- |
| `courses.py` | 轮次、入口、筛选参数、详情和学分计算 |
| `login.py`、`jnu_service.py` | 手动登录、会话校验、教务请求和结果保存 |
| `registration.py` | 目标读写、互斥、提交调度和结果核实 |
| `local_data.py`、`schedule.py` | 本地查询结果、目标匹配、课表文件选择及教学周判断 |
| `get_cookies.py`、`query_course.py`、`query_selected.py`、`jwxk.py` | 分别用于登录、查课、查询已选与落选、检查与提交选课 |
| `cli.py` | 共用的轮次展示、默认批次读取、异常处理和退出码管理，无独立启动入口 |
| `gui.py`、`gui_workers.py` | 桌面交互、后台任务与进度展示 |
| `export_schedule_pdf.py`、`export_schedule_excel.py` | 共用的课表导出函数和对应命令行入口 |

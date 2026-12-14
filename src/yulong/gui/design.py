"""Desktop design tokens, route registry and small reusable Qt controls."""

from PySide6 import QtWidgets as W, QtCore as C, QtGui as G, QtSvg

GLOBAL = ("Home", "Projects", "Activity", "Resources", "AI Services", "Settings")
PROJECT = ("Overview", "Work", "Experiments", "Knowledge", "Assets", "Environments")
# route: subtitle, actions, sections
PAGES = {
    "Home": (
        "Your projects. Your resources. Your progress.",
        ["New Project", "Connect Server", "New Task"],
        [],
    ),
    "Projects": (
        "Manage your long-lived project workspaces.",
        ["New Project", "Import Project"],
        ["Active", "Archived", "All"],
    ),
    "Activity": (
        "Observe executions and events across projects.",
        ["Refresh", "Attention Inbox", "Register execution"],
        ["All Executions", "Agent", "Compute", "Infrastructure", "Events"],
    ),
    "Resources": (
        "Global inventory, connections and historical instances.",
        ["Connect Server", "Add Storage"],
        ["Compute", "Connections", "Storage", "History"],
    ),
    "AI Services": (
        "Connect independent, user-authorized AI services.",
        ["Add Service"],
        ["Configured", "Available adapters"],
    ),
    "Settings": (
        "Preferences, permissions and diagnostics.",
        [],
        [
            "General",
            "Appearance",
            "Workspace & Data",
            "Permissions",
            "Background Services",
            "Network",
            "Integrations",
            "Diagnostics",
        ],
    ),
    "Overview": (
        "Current objective, working context and next steps.",
        ["Resume", "New Task", "Edit objective"],
        [],
    ),
    "Work": (
        "Tasks, sessions and reviewed results.",
        ["New Task", "New Session", "Workflows"],
        ["Tasks", "Sessions"],
    ),
    "Experiments": (
        "Experiment definitions and independent runs.",
        ["New Experiment", "Register Run", "Managed runs"],
        ["Experiments", "Runs", "Compare"],
    ),
    "Knowledge": (
        "Persistent project memory, evidence and decisions.",
        ["New Note", "Import note", "Handoff"],
        [
            "All",
            "Inbox",
            "Objectives",
            "Hypotheses",
            "Findings",
            "Decisions",
            "Failures",
            "References",
            "Handoffs",
            "Notes",
        ],
    ),
    "Assets": (
        "Metadata, provenance and locations. Files stay at their source.",
        ["Register Asset", "Transfer", "Checkpoints"],
        [
            "All",
            "Code",
            "Datasets",
            "Checkpoints",
            "Reports",
            "Visualizations",
            "Other",
        ],
    ),
    "Environments": (
        "Project environments, readiness and migration.",
        ["Attach Resource", "Migrate", "Bindings"],
        ["Environments", "Resource History", "AI Bindings"],
    ),
}
ZH = dict(
    zip(
        GLOBAL + PROJECT,
        "主页 项目 动态 资源 AI服务 设置 概览 工作 实验 知识 资产 资源".split(),
    )
)
ZH.update(
    dict(
        line.split("|", 1)
        for line in """Global Workspace|全局工作区
Workspace|工作区
Project Space|项目空间
Current project|当前项目
Recent projects|最近项目
GPU inventory|GPU 设备
Knowledge review|待审查的知识条目
Compare changes|对比修订
Save as candidate|另存为候选
Edit conflict|编辑冲突
Keep both versions|保留两版
Open|待处理
InProgress|进行中
Todo|待办
Manual|手工
External|外部
Decision|决策
Finding|发现
Unknown|未知
Reports|报告
Name|名称
Category|分类
Health|健康
Usage label|用量
Auth state|认证状态
Provider|提供方
Level|级别
Revision|版本
State|状态
Location count|位置数
Size bytes|大小（字节）
Resource unreachable|资源不可达
Current objective, working context and next steps.|项目目标、工作现场与下一步。
Experiment definitions and independent runs.|管理实验和独立运行。
Persistent project memory, evidence and decisions.|记录项目知识、证据和决策。
Your projects. Your resources. Your progress.|继续项目，查看需要处理的事项。
Register a tool or a manual service. Sign-in is optional.|可登记外部工具或手工服务，无需先登录。
Index a file by reference. The original stays in place.|仅登记文件索引，保留原件。
Start with a task or a standalone session.|可创建任务，也可直接建立独立会话。
Use a trusted SSH profile for your first connection.|使用可信 SSH 配置连接服务器。
Group managed or external runs in an experiment.|将受管和外部运行归入实验。
Add an existing local or SSH workspace.|关联现有的本机目录或 SSH 工作目录。
Projects can start without Git, servers or AI.|无需 Git、服务器或 AI 账户即可创建项目。
Record usage|登记用量
Manual|手动
Edit objective|编辑目标
Type|类型
Source|来源
Mode|方式
Updated at|更新时间
Priority|优先级
Owner|负责人
Open project|进入项目
Review|审查
All projects|所有项目
Active|活跃
Candidate|候选
Confirm|确认
Reject|拒绝
Defer|稍后处理
Theme|主题
System|跟随系统
Dark|深色
Light|浅色
On startup|启动时
Language|语言
Shortcuts|快捷键
Edit shortcuts|编辑快捷键
Text size|文字大小
Density|界面密度
Compact|紧凑
Comfortable|舒适
Panels|面板
Reset layout|重置布局
Local database|本地数据库
Preferences|偏好设置
Export preferences|导出偏好
Import preferences|导入偏好
Back up metadata|备份元数据
Check and export|检查并导出
External tools|外部工具
Changes apply immediately.|更改即时生效。
Preferences apply to this workspace.|偏好设置保存在当前工作区。
Review package|查看交接包
Prepare package|生成交接包
Edit|修改
Add location|添加位置
Preview asset|预览资产
Verify locations|核验位置
Record finding|记录发现
Manage your long-lived project workspaces.|管理项目、目标和工作现场。
Observe executions and events across projects.|查看各项目的执行与事件。
Global inventory, connections and historical instances.|管理计算资源、连接与历史实例。
Connect independent, user-authorized AI services.|连接经你授权的独立 AI 服务。
Preferences, permissions and diagnostics.|管理偏好、权限和诊断。
Metadata, provenance and locations. Files stay at their source.|查看元数据、来源与位置。原文件保留在来源处。
Project environments, readiness and migration.|管理项目环境、就绪检查与迁移。
Tasks, sessions and reviewed results.|跟踪任务、会话和已审查的结果。
New Project|新建项目
New Task|新建任务
Connect Server|连接服务器
Import Project|导入项目
New Session|新建会话
Resume|恢复现场
Edit objective|编辑目标
New Experiment|新建实验
Register Run|登记运行
New Note|新建笔记
Import note|导入笔记
Register Asset|登记资产
Attach Resource|关联资源
Add Service|添加服务
Add Storage|添加存储
Refresh|刷新
Attention Inbox|待处理
Continue Working|继续工作
Needs Attention|需要关注
Running Now|正在运行
Infrastructure|基础设施
AI Services|AI 服务
GPU Usage|GPU 使用
Servers|服务器
All projects|全部项目
View activity|查看动态
Open project|打开项目
Open|打开
Inspector|检查器
Utility|工具面板
Search / commands|搜索或执行命令
Terminal|终端
Logs|日志
Output|输出
Sessions|会话
Tasks|任务
Inbox|收件箱
All|全部
Active|活跃
Archived|已归档
Runs|运行
Compare|对比
Agent|智能体
Compute|计算
Events|事件
All Executions|全部执行
Connections|连接
History|历史
Storage|存储
Configured|已配置
Available adapters|可用适配器
General|通用
Appearance|外观
Workspace & Data|工作区和数据
Permissions|权限
Background Services|后台服务
Network|网络
Integrations|集成
Diagnostics|诊断
Save|保存
Cancel|取消
Close|关闭
Search|搜索
Review|审查
Handoff|交接
Workflows|工作流
Migrate|迁移
Transfer|传输
Checkpoints|检查点
Managed runs|受管运行
Bindings|工作目录
Your projects. Your resources. Your progress.|你的项目、资源与工作进度。
No projects yet|还没有项目
No active executions|暂无活动执行
No open attention items|暂无待处理事项
No matching records|没有符合条件的记录
Not configured|未配置
Unknown|未知
Pin|固定
Unpin|取消固定
Open full detail|打开完整详情
Collections|分类
Objectives|目标
Hypotheses|假设
Findings|发现
Decisions|决策
Failures|失败
References|参考
Handoffs|交接
Notes|笔记
Code|代码
Datasets|数据集
Reports|报告
Visualizations|可视化
Other|其他
Resource History|资源历史
AI Bindings|AI 绑定
Objective & Stage|目标与阶段
Continue / Next Steps|继续与下一步
Active Work & Runs|活跃工作与运行
Resource Readiness|环境就绪情况
Recent Findings & Assets|近期发现与资产
Recent Activity|近期动态
Files|文件浏览
Git|Git 差异
Probe|探测资源
Set slots|设置槽位
Release|标记释放
Test storage|测试存储
Unregister|解除登记
Check readiness|检查就绪
Set default|设为默认
Detach|解除关联
Register execution|登记执行
Cancel execution|取消执行
View Logs|查看日志
Add Metric|记录指标
Import Metrics|导入指标
View Metrics|指标图表
Bind project|绑定项目
Start tunnel|启动隧道
Stop tunnel|停止隧道
Tunnel status|刷新隧道
New Tunnel|新建隧道
Open Terminal|打开终端
Open Files|浏览文件
Git Diff|查看 Git 差异
Reconnect|重连
Find|查找
Copy|复制
Pop out|独立窗口
External|外部终端
Raw|原始值
Smoothed|平滑值
Probe service|探测服务
Record usage|记录用量
Unregister service|解除服务
Capability Matrix|能力矩阵
Bind AI Service|绑定 AI 服务
Open External|打开外部工具
Confirm Handoff|确认交接""".splitlines()
    )
)
ICON = {
    "Home": "M3 10 12 3 21 10V21H15V14H9V21H3Z",
    "Projects": "M3 5H9L12 8H21V20H3Z M3 11H21",
    "Activity": "M2 12H7L10 4 14 20 17 12H22",
    "Resources": "M3 4H21V10H3Z M3 14H21V20H3Z M6 7H8 M6 17H8",
    "AI Services": "M10 4Q11 11 18 12Q11 13 10 20Q9 13 2 12Q9 11 10 4Z M19 2V8 M16 5H22",
    "Settings": "M5 3V21 M12 3V21 M19 3V21 M2 8H8 M9 16H15 M16 10H22",
    "Overview": "M3 3H21V21H3Z M3 10H21 M11 10V21",
    "Work": "M3 6L5 8 9 4 M12 6H21 M3 15L5 17 9 13 M12 15H21",
    "Experiments": "M8 3H16 M10 3V10L4 20H20L14 10V3 M8 14H16",
    "Knowledge": "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
    "Assets": "M12 2L22 7 12 12 2 7Z M2 7V17L12 22 22 17V7 M12 12V22",
    "menu": "M3 5H21 M3 12H21 M3 19H21",
    "Utility": "M3 4H21V20H3Z M3 14H21",
    "Inspector": "M3 4H21V20H3Z M14 4V20",
    "Search": "M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10 M15 15L21 21",
    "Inbox": "M3 14L6 5H18L21 14V20H3Z M3 14H9L10 16H14L15 14H21",
    "Theme": "M18 16A9 9 0 0 1 8 3A9 9 0 1 0 21 15Z",
    "Global Workspace": "M21 12H3 M10 5L3 12 10 19",
    "plus": "M12 4V20 M4 12H20",
}


def icon(name, color):
    name = "Resources" if name == "Environments" else name
    path = ICON.get(name, ICON["Projects"])
    svg = QtSvg.QSvgRenderer(
        f'<svg width="24" height="24" viewBox="0 0 24 24"><path fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" d="{path}"/></svg>'.encode()
    )
    pix = G.QPixmap(40, 40)
    pix.fill(C.Qt.transparent)
    painter = G.QPainter(pix)
    svg.render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return G.QIcon(pix)


def panel(horizontal=False, margin=0, space=8, role=""):
    w = W.QFrame()
    if role:
        w.setProperty("role", role)
    layout = (W.QHBoxLayout if horizontal else W.QVBoxLayout)(w)
    layout.setContentsMargins(*([margin] * 4))
    layout.setSpacing(space)
    return w, layout


def put(layout, *items):
    for x in items:
        if x is None:
            layout.addStretch()
        elif isinstance(x, int):
            layout.addSpacing(x)
        else:
            layout.addWidget(x)


def label(text, role="", wrap=False):
    w = W.QLabel()
    w.setTextFormat(C.Qt.PlainText)
    w.setText(str(text))
    w.setProperty("role", role)
    w.setWordWrap(wrap)
    w.setTextInteractionFlags(C.Qt.TextSelectableByMouse)
    return w


def clear(layout):
    while layout.count():
        i = layout.takeAt(0)
        if w := i.widget():
            w.hide()
            w.deleteLater()
        elif i.layout():
            clear(i.layout())


def scroll(w):
    s = W.QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(W.QFrame.NoFrame)
    s.setWidget(w)
    return s


def style(dark, scale=1, compact=False):
    bg, surface, line, text, muted, accent, select, ok, danger = (
        (
            "#111418",
            "#1A1E24",
            "#303640",
            "#E7EDF4",
            "#AAB5C2",
            "#51B9AE",
            "#253c3b",
            "#6ad19a",
            "#fa9696",
        )
        if dark
        else (
            "#F6F7F9",
            "#FFFFFF",
            "#E2E6EB",
            "#17212D",
            "#566374",
            "#087C78",
            "#E1EFED",
            "#146743",
            "#ad3535",
        )
    )
    on = "#111418" if dark else "#FFFFFF"
    active = "#78d9ce" if dark else "#086963"
    return (
        (text, muted, accent, on),
        f"""
 QWidget {{color:{text};font-size:{int(14 * scale)}px;}}
 QMainWindow,QDialog,QMessageBox,QScrollArea,QScrollArea>QWidget>QWidget {{background:{bg};}}
 QFrame {{border:none;}}
 QFrame[role=surface],QFrame[role=nav],QFrame[role=bar] {{background:{surface};}}
 QFrame[role=nav] {{border-right:1px solid {line};}}
 QFrame[role=bar] {{border-bottom:1px solid {line};}}
 QFrame[role=card],QTableWidget,QListWidget,QTreeWidget,QTabWidget::pane {{background:{surface};border:1px solid {line};border-radius:8px;}}
 QLabel[role=title] {{font-size:{int(24 * scale)}px;font-weight:700;}}
 QLabel[role=heading] {{font-size:{int(16 * scale)}px;font-weight:600;}}
 QLabel[role=bold] {{font-weight:600;}}
 QLabel[role=muted],QLabel[role=section] {{color:{muted};font-size:{int(12 * scale)}px;}}
 QLabel[role=section] {{letter-spacing:1px;font-weight:600;}}
 QLabel[role=error] {{color:{danger};padding:4px;}}
 QPushButton,QLineEdit,QComboBox,QPlainTextEdit,QTextEdit,QSpinBox,QListView {{background:{surface};border:1px solid {line};border-radius:6px;padding:4px 10px;selection-background-color:{accent};selection-color:{on};}}
 QPushButton,QComboBox,QLineEdit,QSpinBox {{min-height:{max(20, int(20 * scale)) if compact else max(24, int(20 * scale))}px;}}
 QPushButton:hover,QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QPushButton:focus {{border:1px solid {accent};}}
 QPushButton[role=primary] {{background:{accent};color:{on};font-weight:600;}}
 QPushButton[role=primary]:hover {{background:{active};}}
 QPushButton[role=primary]:focus {{border:2px solid {text};}}
 QPushButton[role=flat],QPushButton[role=link],QPushButton[role=nav],QPushButton[role=current] {{background:transparent;border-color:transparent;}}
 QPushButton[role=link] {{color:{active};padding:2px 6px;}}
 QPushButton[role=nav],QPushButton[role=current] {{text-align:left;padding:5px 8px;}}
 QPushButton[role=search] {{color:{muted};text-align:left;background:{bg};}}
 QPushButton[role=current],QPushButton[role=flat]:hover,QPushButton[role=nav]:hover,QPushButton[role=link]:hover {{background:{select};color:{active};}}
 QPushButton[role=current] {{font-weight:600;}}
 QPushButton[role=ok] {{color:{ok};border:0;background:transparent;}}
 QPushButton:disabled {{color:{muted};background:{bg};}}
 QPushButton[role]:focus {{border:1px solid {accent};}}
 QTableWidget {{gridline-color:{line};font-size:{int(13 * scale)}px;}}
 QHeaderView::section {{background:{bg};color:{muted};padding:9px;border:none;border-bottom:1px solid {line};}}
 QTableWidget::item {{padding:6px;border-bottom:1px solid {line};}}
 QTableWidget::item:selected,QListWidget::item:selected {{background:{select};color:{text};}}
 QTabBar::tab {{color:{muted};padding:9px 12px;background:transparent;border-bottom:2px solid {line};}}
 QTabBar::tab:selected {{border-bottom-color:{accent};color:{active};font-weight:600;}}
 QSplitter::handle {{background:{line};}}
 QToolTip,QMenu {{background:{surface};color:{text};border:1px solid {line};}}
 QMenu::item:selected {{background:{select};}}
 """,
    )

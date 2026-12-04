"""Markdown 卡片输出：给支持原生 Markdown 的平台（目前是 QQ 官方机器人）用。

QQ 官方机器人走 msg_type=2 的原生 markdown 通道，比图片省资源、比纯文本有层次。

排版骨架（按用户指定）：

    # 　　　未来任务列表
    ***
    ## **・**一次性提醒
    - [ ] 任务名

    > ⏰ 时间
    ***
    ## **・**循环提醒
    - [ ] 任务名

    > ⏰ 时间

标题层级承担结构：一级是整张卡片，二级是分区，三级是单条任务。
分割线把三个区块切开，块引用给每条任务画一条左侧竖线，时间用加粗突出。

只用 QQ 官方文档明确列出的语法：标题 (#/##)、加粗、斜体、删除线、链接、
有序/无序列表、列表嵌套、块引用 (>)、分割线 (***)。
不用表格、不用代码块——QQ 客户端不渲染这两样。
"""

from __future__ import annotations

import re

from .models import TaskEntry, TaskListData

# QQ 官方机器人 markdown content 上限 4000 字符，留余量避免卡边界。
MAX_CONTENT_CHARS = 3800

# 标题"居中"用的全角空格数。
# markdown 没有对齐语法，只能用空格把文字往右推。
# 注意必须放在 "# " 之后：行首空格会让 "#" 不被识别成标题。
# 这个数字跟着客户端气泡宽度走，觉得偏了就改这里。
TITLE_INDENT = "\u3000" * 5

# 分区标题前的圆点，加粗后才有"列表点"的分量感。
SECTION_DOT = "**\u30fb**"

# 行内需要转义的字符：强调符和链接符会把后面的排版吃掉。
_INLINE_ESCAPE_RE = re.compile(r"([*_\[\]])")

# 行首的 # 和 > 会被当成标题/引用，只在这两个位置补转义，
# 避免正文里到处是反斜杠（日期里的 - . : 绝不能动）。
_LINE_HEAD_ESCAPE_RE = re.compile(r"(?m)^([#>])")


def _plain(text: str) -> str:
    """把用户内容压成单行纯文本。

    任务名/备注里可能带换行，直接拼进 markdown 会把结构撑断，统一压成空格。
    """

    return " ".join(str(text or "").split())


def _escape(text: str) -> str:
    """转义会破坏 markdown 结构的字符。"""

    if not text:
        return ""
    out = _INLINE_ESCAPE_RE.sub(r"\\\1", _plain(text))
    return _LINE_HEAD_ESCAPE_RE.sub(r"\\\1", out)


def _entry_block(entry: TaskEntry) -> list[str]:
    """把一条任务渲染成「三级标题 + 块引用」的组合。"""

    # 任务条目用「无序列表 + 任务列表复选框」，客户端会渲染成带方框的待办项。
    lines: list[str] = [f"- [ ] {_escape(entry.name)}"]
    # 空行不能省：块引用紧贴列表项时解析不出引用，客户端会把 ">" 原样显示。
    lines.append("")

    time_line = f"> ⏰ **{_escape(entry.next_run_text)}**" if entry.next_run_text else "> ⏰ 时间待定"
    if entry.type_label:
        time_line += f" ｜ {_escape(entry.type_label)}"
    lines.append(time_line)

    if entry.description:
        lines.append(f"> 📝 {_escape(entry.description)}")
    if entry.session_text:
        lines.append(f"> 💬 {_escape(entry.session_text)}")
    if entry.error_text:
        lines.append(f"> ⚠️ 上次失败：{_escape(entry.error_text)}")

    return lines


def render_markdown(data: TaskListData) -> str:
    """把任务列表渲染成 QQ 官方机器人可用的 markdown 卡片。

    Args:
        data: 采集好的任务列表。

    Returns:
        markdown 文本。调用方负责设置 use_markdown(True) 标记。
    """

    lines: list[str] = [f"# {TITLE_INDENT}{_escape(data.title)}", "", "***", ""]

    if data.empty:
        lines.append("现在没有待执行的未来任务。")
        lines.append("")
        lines.append("> 用 AstrBot 的定时任务功能创建任务后，这里就会列出来")
    else:
        sections: list[tuple[str, list[TaskEntry]]] = []
        one_time = data.one_time_entries
        recurring = data.recurring_entries
        if one_time:
            sections.append(("一次性提醒", one_time))
        if recurring:
            sections.append(("循环提醒", recurring))

        for section_index, (title, entries) in enumerate(sections):
            if section_index > 0:
                lines.append("***")
                lines.append("")
            # 不用列表格式：列表项会把后面的块引用一起吞进去，导致引用不渲染。
            lines.append(f"## {SECTION_DOT}{title}")
            lines.append("")
            for entry in entries:
                lines.extend(_entry_block(entry))
                lines.append("")

    # 未排程的任务和读取异常放在卡片末尾，不打断上面的任务列表。
    tail: list[str] = []
    if data.unscheduled > 0:
        tail.append(f"> 💡 另有 {data.unscheduled} 个任务已启用但暂未排程")
    if data.notice:
        tail.append(f"> 💡 {_escape(data.notice)}")
    if tail:
        lines.append("***")
        lines.append("")
        lines.extend(tail)

    content = "\n".join(lines).rstrip()

    # 超出平台上限时截断。这是平台的硬限制，必须明确告知，不能悄悄少条目。
    if len(content) > MAX_CONTENT_CHARS:
        cut = content[: MAX_CONTENT_CHARS - 70].rstrip()
        content = cut + "\n\n> ✂️ 内容超出平台长度上限，已截断，完整列表请切换文字模式查看"
    return content

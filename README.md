<div align="center">

<img src="https://cdn.jsdelivr.net/gh/HoshimiSenya/astrbot_plugin_task_list@main/logo.png" width="120" alt="任务列表 Logo">

# 任务列表

**把 AstrBot 里排着的定时任务拉成一张图，谁建的、什么时候跑一目了然**

[![AstrBot](https://img.shields.io/badge/AstrBot-%E2%89%A54.5-5865f2?style=flat-square)](https://github.com/AstrBotDevs/AstrBot)
[![License](https://img.shields.io/badge/license-MIT-3b82f6?style=flat-square)](LICENSE)

</div>

> **项目状态：稳定可用。** 单一职责，55 个测试覆盖。接口随 AstrBot 定时任务模块变化时可能需要适配。

AstrBot 的定时任务散在各处：AI 通过 `future_task` 建的、WebUI 里手填的、插件自己注册的。想知道「接下来会跑什么、谁建的、会不会发错群」，以前只能翻日志。

发一条 `/任务列表`，插件读出所有待执行任务，按「一次性」「循环」分区渲染成图片。QQ 官方机器人上会自动改发 markdown 卡片——图片内联展开，比图片附件的缩略图大得多。

<div align="center">

<img src="https://cdn.jsdelivr.net/gh/HoshimiSenya/astrbot_plugin_task_list@main/docs/preview.png" alt="渲染效果">

</div>

## 为什么用它

AstrBot 自带的任务管理在 WebUI 里，能看但不好扫——尤其当你想确认「某个 AI 建的提醒会不会明天准时发到对的群」。

- **分区排序**：一次性任务跑完就没了，最怕错过，所以排在循环任务前面，各自按下次执行时间升序。
- **来源可辨**：标出 AI 自建 / 用户自建 / 插件内置 / 插件自建，排查「这任务谁塞进来的」不用猜。
- **时区标注**：cron 按任务自身时区解释，展示按你配置的时区换算。不一致时会标注出来——跨时区部署时这是最容易搞错的地方。

**它不做什么**：只读，不增删改任何任务；不接管调度，只是把 AstrBot 已有的任务列出来。

## 前提

| 项目 | 要求 |
| --- | --- |
| AstrBot | ≥ 4.5（4.x 系列） |
| Pillow | AstrBot 自带，`requirements.txt` 也会装 |
| `tzdata` | Windows 环境需要，`requirements.txt` 已含 |
| 中文字体 | 需装 `fonts-noto-cjk` 或类似字体 |

字体缺失时无法出图，会自动回退纯文本。

## 快速开始

**方法一：插件市场**

管理面板 → **插件** → **插件市场**，搜索「任务列表」安装。

**方法二：WebUI 上传**

把插件目录压成 zip，在 WebUI →「插件管理」→ 从本地安装 / 上传里选中它，重载插件。

**方法三：手动安装**

```bash
cd AstrBot/data/plugins
git clone https://github.com/HoshimiSenya/astrbot_plugin_task_list
pip install -r astrbot_plugin_task_list/requirements.txt
```

装好后：

```text
/任务列表
```

## 命令

| 命令 | 说明 |
| --- | --- |
| `/任务列表` | 列出全部待执行任务，按分区渲染成图片（QQ 官方机器人发 markdown 卡片） |

命令**默认仅限 AstrBot 管理员**使用，由 `admin_only` 控制。关闭后所有用户可用。

## 配置

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `output_mode` | string | `auto` | `auto` 按平台判断，`image` 出图，`text` 纯文本，`markdown` 发卡片 |
| `markdown_image` | bool | `true` | markdown 卡片里内联图片；上传失败自动退回文字 |
| `image_cache` | bool | `true` | 内容未变化时复用上次的图片 |
| `cache_max_mb` | int | `32` | 缓存上限，按最久未使用淘汰；`0` 不限制 |
| `cache_ttl_hours` | int | `168` | 缓存有效期；`0` 不过期 |
| `admin_only` | bool | `true` | 仅管理员可用 |
| `only_current_session` | bool | `false` | 只显示当前会话的任务 |
| `show_session` | bool | `false` | 标注任务所属会话（umo） |
| `show_description` | bool | `true` | 显示任务备注，过长截断 |
| `timezone` | string | 空 | 展示用时区（IANA 名称），留空跟随系统 |
| `render_scale` | int | `2` | 超采样倍数 1–4 |

## 工作原理

```mermaid
flowchart LR
    A[/任务列表/] --> B[读 APScheduler 任务]
    B --> C[判定来源与分区]
    C --> D[时区换算与格式化]
    D --> E{内容指纹}
    E -- 命中 --> F[复用上次 PNG]
    E -- 未命中 --> G[渲染并缓存]
    F --> H{平台判断}
    G --> H
    H -- QQ 官方 --> I[上传素材并内联进 markdown]
    H -- 其他平台 --> J[发图片]
```

从 APScheduler 读实时任务列表（不用异步回写的数据库副本），判定来源与分区，按配置时区换算并格式化成展示文本，再渲染。内容未变化时复用上次的图。QQ 官方机器人会把图上传到素材库、内联进 markdown 卡片，避免被压成缩略图。

来源判定规则、时间语义与缓存指纹的构成见 [docs/BEHAVIOR.md](docs/BEHAVIOR.md)。

## 安全与隐私

- **权限**：`admin_only` 默认开启，只有 AstrBot 管理员能用。
- **只读**：不修改、不删除任何任务，也不接管调度。
- **会话可见性**：`show_session` 默认关闭。开启后图片会显示任务所属会话（umo），排查「任务发错群」时有用，但也会暴露群号等信息。

## 常见问题

<details>
<summary><b>列表是空的</b></summary>

说明当前没有待执行任务。一次性任务跑完会自删，停用的任务也不会列出。可以到 AstrBot 面板确认任务是否启用。
</details>

<details>
<summary><b>图片没发出来，只收到文字</b></summary>

说明渲染降级生效了。检查服务器是否装了中文字体，或看日志里的字体缺失提示。任务数据本身不受影响。
</details>

<details>
<summary><b>时间和我预期差几小时</b></summary>

cron 按任务自身时区解释，展示按 `timezone` 换算。两者不一致时图片里会标注任务时区。把 `timezone` 设成任务实际使用的时区即可对齐。
</details>

<details>
<summary><b>第三方插件的任务标成「插件自建」</b></summary>

说明该任务的 payload 里没有 `origin` 字段。插件无法区分具体是哪个插件创建的，所以统一标「插件自建」。可以让插件作者在 payload 写入 `"origin": "plugin"`。
</details>

## 测试

```bash
python tests/test_task_list.py     # 24 个纯逻辑用例，不需要 AstrBot
python tests/test_end_to_end.py    # 15 个端到端用例，使用最小框架桩
```

合计 39 个用例，覆盖分区逻辑、来源标签、文本分组、时区换算、缓存命中与失效、渲染失败回退，以及「只注册一个命令」这类防回归断言。

开发环境搭建与目录结构见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE)

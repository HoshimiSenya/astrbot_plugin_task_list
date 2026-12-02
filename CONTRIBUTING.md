# 贡献指南

感谢你愿意改进 **任务列表**。本文说明如何搭建开发环境、跑测试、以及提交改动。

## 开始之前

- 提 Issue 前先搜一下[已有 issue](https://github.com/HoshimiSenya/astrbot_plugin_task_list/issues)。
- **不要在 Issue、PR、日志或截图里粘贴真实的群号、用户 ID 或会话 umo**。任务列表会展示这些信息，排查问题时请自行打码。

## 开发环境

只需要 Python 3.10+，**不需要安装 AstrBot**。测试用最小框架桩替代宿主。

```bash
git clone https://github.com/HoshimiSenya/astrbot_plugin_task_list
cd astrbot_plugin_task_list

python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

运行时依赖只有两个：`pillow`（渲染）与 `tzdata`（Windows 上的时区数据）。

## 跑测试

```bash
python tests/test_task_list.py     # 24 个纯逻辑用例
python tests/test_end_to_end.py    # 15 个端到端用例
```

两个脚本都直接执行，输出形如 `24/24 passed`。合计 39 个用例。

测试不需要真实 AstrBot 实例，但改动以下内容时请额外在真实实例里验证：

- **来源判定**：确认 AstrBot 的 `job_type` 与 `payload["origin"]` 实际取值仍与代码假设一致。这几个值来自 AstrBot 4.14.0 起的 cron 实现。
- **时区换算**：跨时区部署（服务器时区与任务时区不同）时，确认标注正确。
- **渲染结果**：不同平台（`aiocqhttp`、`telegram` 等）的图片发送能力不同，改动图片尺寸或格式时请实测。

## 项目结构

| 路径 | 职责 |
| --- | --- |
| `main.py` | 插件入口、命令注册、权限校验、取数到输出的编排 |
| `tasks.py` | 从 APScheduler 采集未来任务，转换成渲染层能直接用的结构 |
| `models.py` | 数据模型：`TaskEntry`、分区常量、来源标签映射 |
| `schedule.py` | 把 cron 重复规则翻译成中文描述 |
| `render.py` | Pillow 渲染：卡片布局、分区、来源角标 |
| `text.py` | 图片不可用时的纯文本输出 |
| `cache.py` | 图片缓存：内容指纹、TTL 与容量淘汰 |
| `fonts.py` | 跨平台中文字体查找 |

数据流是单向的：`tasks.py` 采集 → `models.py` 建模 → `render.py` / `text.py` 输出。时间格式化在采集层完成，渲染层不做任何时间计算，避免两边算出不一样的结果。

## 改动约定

- **目标 Python 3.10+**。
- **渲染层不做业务计算**：时间、分区、来源都应在 `tasks.py` 或 `models.py` 里定好，`render.py` 只负责画。
- **文字与图片同源**：两种输出必须读同一份数据。不要给图片单独算一套，否则迟早会出现图上和文字里数字不一致。
- **改样式要升 `STYLE_VERSION`**：`cache.py` 里的这个常量会让旧图片缓存失效。改了版式或配色却不升版本，用户会继续看到旧图。
- **加测试**：行为变化必须有对应用例。现有测试覆盖分区逻辑、来源标签、时区换算、缓存命中与失效、渲染失败回退。

## 提交信息

建议用 Conventional Commits：

```text
feat: 支持按会话过滤任务
fix: 一次性任务与循环任务混排时分区错误
docs: 补充时区换算说明
test: 覆盖来源未知的任务
chore: 调整卡片内边距
```

## 提 PR

1. Fork 仓库并开一个主题分支。
2. 改动保持聚焦，避免无关的格式化改动。
3. 跑上面两个测试脚本。
4. 说明你如何验证的——尤其是改动涉及真实 AstrBot 行为时。
5. 确认 diff 里没有真实的群号、会话 umo 或用户 ID。

提交即表示你同意以 [MIT 许可证](LICENSE) 授权你的贡献。

# AI 文件智能重命名(本地 Ollama)

一个基于 Python + PyQt6 的桌面端应用,通过本地 Ollama 多模态大模型
分析图片 / 视频内容,生成符合中文语义的简洁文件名;同时支持把子目录中
散落的视频 / 图片递归归集到根目录。核心思路参考开源项目
[ozgrozer/ai-renamer](https://github.com/ozgrozer/ai-renamer),做了图形化、
中文优化与二次确认机制。

## 功能特性

- 📁 **递归归集**:一键把子目录下所有视频 / 图片移动到根目录,带重名 `_01/_02` 兜底
- 🤖 **AI 重命名**:本地 Ollama 多模态模型(llava / qwen2-vl 等)分析内容生成中文文件名
- 🎬 **视频抽帧**:ffmpeg 自动抽取前/中/后多帧,综合判断主题
- 📋 **二次确认**:结果表格预览,可手动编辑建议新名,勾选后才真正重命名
- 🖼 **缩略图预览**:表格内直接显示文件缩略图
- ⚙️ **全异步**:所有重活在 QThread 子线程中执行,UI 始终流畅,支持取消
- 🔒 **零命令注入**:`subprocess` 全部使用 list 参数,中文 / 空格 / 特殊字符路径全兼容
- 💾 **配置持久化**:首次设置自动写入 `~/.ai-renamer-gui.json`

## 环境准备

### 1. 安装 Ollama 并拉取多模态模型

下载:https://ollama.com/download

拉取模型(任选其一,推荐 llava):
```bash
ollama pull llava
# 或者通义千问视觉模型
ollama pull qwen2-vl
# 或者轻量级
ollama pull moondream
```

启动 Ollama 服务(默认监听 `http://localhost:11434`):
```bash
ollama serve
```

### 2. 安装 ffmpeg

- **Windows**:从 https://ffmpeg.org/download.html 下载,把 `bin/ffmpeg.exe`
  所在目录加入系统 `PATH`。可在 PowerShell 中 `ffmpeg -version` 验证。
- **macOS**:`brew install ffmpeg`
- **Linux**:`sudo apt install ffmpeg` 或对应包管理器

### 3. 安装 Python 依赖

```bash
cd ai-renamer-gui
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

> 要求 Python 3.10+。

## 启动

```bash
python main.py
```

## 使用流程

1. 启动应用 → 顶部【选择目录】选定目标文件夹
2. 点击【检测本地模型】确认 Ollama 已连接并选择模型
3. (可选)点击【递归归集视频】/【递归归集图片】,把散落文件汇总到根目录
4. 勾选【扫描视频】/【扫描图片】,设置抽帧数、语言、最大字符数
5. 点击【开始 AI 分析】,等待进度条走完
6. 表格中预览结果:
   - 可手动编辑【建议新文件名】列
   - 复选框控制是否应用(默认全勾)
   - 失败的行不可勾选
7. 确认无误后点击【一键应用修改】,二次确认后真正执行重命名

## 命令行参数(可选)

无。所有配置通过 UI 即可,首次设置后自动写入 `~/.ai-renamer-gui.json`。

## 常见问题

**Q: 提示「未连接 Ollama」?**
- 确认 `ollama serve` 已运行,浏览器访问 `http://localhost:11434/api/tags` 应返回 JSON
- 若端口被改,在 UI 中修改【Ollama 地址】后回车

**Q: 视频「未找到 ffmpeg」?**
- 把 ffmpeg 加入 PATH 后**重启**应用
- 或修改 `config.py` 中 `detect_ffmpeg` 的实现指向完整路径

**Q: 中文路径 / 中文文件名会乱码吗?**
- 不会。代码全程使用 `pathlib.Path` 与 `subprocess` list 参数,Windows / macOS / Linux 全兼容

**Q: 文件太多分析很慢?**
- 减少【视频抽帧】数量(默认 3)
- 选择更小的本地模型(如 `moondream`)
- 取消勾选不需要的文件类型

## 项目结构

```
ai-renamer-gui/
├── main.py                     # 入口
├── requirements.txt
├── README.md
├── config.py                   # 全局配置 / 常量 / 持久化
├── core/
│   ├── __init__.py
│   ├── file_collector.py       # 递归归集 + 重名安全
│   ├── media_extractor.py      # ffmpeg 抽帧
│   ├── ollama_client.py        # Ollama HTTP
│   ├── renamer.py              # Prompt / 净化 / 应用
│   └── workers.py              # QThread Worker
└── ui/
    ├── __init__.py
    └── main_window.py          # 主窗口
```

## 打包成单文件 exe(可选)

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --name ai-renamer main.py
# 生成的 exe 在 dist/ 目录
```

## 许可

参考原项目 GPL-3.0。

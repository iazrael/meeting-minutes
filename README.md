# Meetily 会议记录助手 (中文版)

> 本仓库是 [Zackriya-Solutions/meeting-minutes](https://github.com/Zackriya-Solutions/meeting-minutes) 的中文版本，主要将原项目中的Whisper模型替换成了FunASR。

Meetily 是一款现代化的桌面应用程序，用于录制、转录和通过AI辅助分析会议内容。它结合了本地运行的语音识别和大语言模型技术，为会议管理提供了全面的解决方案。

## ✨ 主要特点

- 实时音频录制（支持麦克风和系统音频）
- 使用 FunASR（阿里开源语音识别模型）进行本地实时转录，相比原版使用的Whisper，在中文场景下表现更佳
- 基于大语言模型（支持 Claude、Groq 和 Ollama）的会议内容分析
- 隐私优先：所有处理均在本地进行
- 跨平台支持（Linux、Windows 和 macOS）
- 丰富的文本编辑器用于笔记记录

注：当前仅在ubuntu22.04下测试通过。理论上客户端是不用改的，所以windows和mac使用原版客户端即可。（官网下载）

## 🖥️ 系统架构

项目分为两个主要部分：

### 1. 前端 (Next.js + Tauri)

- 使用 Next.js 和 Tauri 构建的桌面应用程序
- 提供现代化、响应式的用户界面
- 通过 Tauri 提供原生桌面集成
- 支持实时音频录制和转录
- 富文本编辑功能

### 2. 后端 (FastAPI + FunASR)

- 基于 FastAPI 的 REST API
- 使用FunASR服务进行实时音频转录，替换了原项目中的Whisper.cpp服务器
- 使用各种 LLM 进行会议分析
- 数据存储和管理
- 支持音频文件上传和处理

## 💡 为什么使用FunASR替换Whisper

- FunASR在中文场景下识别准确率更高
- 对中文语音的方言、特殊表达有更好的支持
- 性能优化更适合中文环境下的实时转录需求
- 提供更好的中文标点符号和语义分割

## 🛠️ 技术栈

- **前端**：Next.js、TypeScript、Tailwind CSS、Tauri (Rust)
- **后端**：Python、FastAPI、FunASR、ChromaDB
- **AI 模型**：FunASR (语音识别)、各种 LLM (内容分析)

## 快速开始
### 前端部分
本仓库仅仅修改适配了Linux。如果你使用windows，直接参考原工程，使用原工程release即可。

### 后端部分
使用uv进行开发，确保你的环境中安装了uv。直接运行backend目录下的 start_services.sh即可。没安装也会提醒你安装的。


## 🤝 贡献

欢迎贡献！请查看 [CONTRIBUTING.md](./CONTRIBUTING.md) 获取详细信息。

## 📄 许可证

本项目采用 MIT 许可证 - 详情请参阅 [LICENSE.md](./LICENSE.md) 文件。

## 🙏 致谢

- 感谢 [FunASR](https://github.com/alibaba-damo-academy/FunASR) 提供强大的中文语音识别技术
- 特别感谢 [Zackriya-Solutions](https://github.com/Zackriya-Solutions) 团队提供原始项目

# FunASR语音识别服务

基于阿里达摩院开源的FunASR工具包和SenseVoiceSmall模型的语音识别服务，完全兼容原有的whisper接口。

## 特性

- **高精度识别**: 使用SenseVoiceSmall模型，支持中文、英文、粤语、日语、韩语等多种语言
- **快速推理**: 相比Whisper模型有显著的速度提升
- **接口兼容**: 完全兼容原有的whisper `/stream` 接口，无需修改前端代码
- **情感识别**: 支持语音情感识别功能
- **事件检测**: 支持音频事件检测（如掌声、笑声等）

## 安装依赖

```bash
# 进入funasr目录
cd backend/funasr

# 安装依赖
pip install -r requirements.txt
```

## 启动服务

### 方法1: 使用启动脚本（推荐）

```bash
./start_funasr.sh
```

### 方法2: 直接运行

```bash
python3 main.py
```

### 方法3: 自定义配置

```bash
# 设置监听地址和端口
export HOST=0.0.0.0
export PORT=8178

# 启动服务
python3 main.py
```

## API接口

### POST /stream

语音识别接口，兼容whisper格式。

**请求格式:**
- Content-Type: multipart/form-data
- 参数: audio (音频文件)

**音频要求:**
- 支持多种音频格式（WAV、MP3等）
- 推荐采样率: 16kHz
- 推荐格式: 单声道

**响应格式:**
```json
{
  "segments": [
    {
      "text": "识别的文本内容",
      "t0": 0.0,
      "t1": 1.5
    }
  ],
  "buffer_size_ms": 1500
}
```

### GET /health

健康检查接口。

**响应格式:**
```json
{
  "status": "healthy",
  "model_loaded": true,
  "service": "funasr"
}
```

## 使用示例

### curl测试

```bash
# 测试健康检查
curl http://127.0.0.1:8178/health

# 测试语音识别
curl -X POST \
  -F "audio=@test.wav" \
  http://127.0.0.1:8178/stream
```

### Python测试

```python
import requests

# 健康检查
response = requests.get("http://127.0.0.1:8178/health")
print(response.json())

# 语音识别
with open("test.wav", "rb") as f:
    files = {"audio": f}
    response = requests.post("http://127.0.0.1:8178/stream", files=files)
    print(response.json())
```

## 模型信息

- **模型名称**: SenseVoiceSmall (iic/SenseVoiceSmall)
- **支持语言**: 中文、英文、粤语、日语、韩语
- **模型大小**: 约200MB
- **推理速度**: 比Whisper快15倍以上

## 配置说明

### 环境变量

- `HOST`: 服务监听地址，默认 `127.0.0.1`
- `PORT`: 服务监听端口，默认 `8178`
- `CUDA_VISIBLE_DEVICES`: GPU设备ID，如果设置则使用GPU，否则使用CPU

### 模型配置

在 `main.py` 中可以调整以下参数：

```python
model = AutoModel(
    model="iic/SenseVoiceSmall",  # 模型名称
    vad_model="fsmn-vad",         # VAD模型
    vad_kwargs={"max_single_segment_time": 30000},  # VAD配置
    device="cuda:0",              # 设备选择
)
```

### 识别参数

```python
res = model.generate(
    input=audio_path,
    language="auto",      # 语言: auto, zh, en, yue, ja, ko
    use_itn=True,        # 是否使用逆文本标准化
    batch_size_s=60,     # 批处理大小（秒）
    merge_vad=True,      # 是否合并VAD分段
    merge_length_s=15,   # 合并长度（秒）
)
```

## 故障排除

### 常见问题

1. **端口被占用**
   ```bash
   # 查看端口占用
   lsof -i :8178
   netstat -tlnp | grep :8178
   
   # 杀死占用进程
   kill -9 <PID>
   ```

2. **模型下载失败**
   - 检查网络连接
   - 首次运行会自动下载模型，需要一定时间
   - 模型会缓存在 `~/.cache/modelscope/` 目录

3. **GPU内存不足**
   ```bash
   # 使用CPU运行
   unset CUDA_VISIBLE_DEVICES
   python3 main.py
   ```

4. **依赖安装失败**
   ```bash
   # 升级pip
   pip install --upgrade pip
   
   # 使用清华源
   pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple/
   ```

### 日志查看

服务运行时会输出详细日志，包括：
- 模型加载状态
- 请求处理信息
- 错误信息

## 性能优化

1. **使用GPU**: 设置 `CUDA_VISIBLE_DEVICES` 环境变量
2. **批处理**: 调整 `batch_size_s` 参数
3. **VAD优化**: 调整 `max_single_segment_time` 参数
4. **内存优化**: 根据硬件配置调整模型参数

## 与Whisper的对比

| 特性 | Whisper | FunASR |
|------|---------|--------|
| 中文识别准确率 | 良好 | 优秀 |
| 推理速度 | 基准 | 15倍以上提升 |
| 模型大小 | 较大 | 较小 |
| 多语言支持 | 广泛 | 重点优化亚洲语言 |
| 情感识别 | 不支持 | 支持 |
| 事件检测 | 不支持 | 支持 |

## 许可证

本项目基于Apache 2.0许可证开源。 
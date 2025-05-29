#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import io
import re
import logging
import tempfile
import numpy as np
import soundfile as sf
import sys
from typing import List, Dict, Any
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from funasr import AutoModel
from funasr.utils.postprocess_utils import rich_transcription_postprocess
import torch  # 导入PyTorch

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stdout,
    force=True  # 强制重新配置日志，覆盖之前的配置
)
logger = logging.getLogger(__name__)

# 设置根日志器的级别
logging.getLogger().setLevel(logging.INFO)

# 强制刷新日志
import sys
sys.stdout.flush()
sys.stderr.flush()

# 创建FastAPI应用
app = FastAPI(
    title="FunASR Speech Recognition Service",
    description="基于FunASR的语音识别服务，兼容asr接口",
    version="1.0.0"
)

# 配置CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局模型实例
model = None

def init_model():
    """初始化FunASR模型"""
    global model
    try:
        logger.info("正在初始化FunASR模型...")
        
        # 使用SenseVoiceSmall模型
        model_dir = "iic/SenseVoiceSmall"
        
        # 使用PyTorch检测CUDA是否可用
        if torch.cuda.is_available():
            device = "cuda:0"
            logger.info(f"检测到CUDA可用: {torch.cuda.get_device_name(0)}")
        else:
            device = "cpu"
            logger.info("未检测到CUDA，使用CPU")

        logger.info(f"使用设备: {device}")

        model = AutoModel(
            model=model_dir,
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30000},
            device=device,
            disable_update=True
        )
        
        logger.info("FunASR模型初始化成功")
        return True
        
    except Exception as e:
        logger.error(f"模型初始化失败: {str(e)}")
        return False

def convert_audio_to_16k_mono(audio_data: bytes) -> np.ndarray:
    """
    将音频数据转换为16kHz单声道格式
    
    Args:
        audio_data: 原始音频字节数据
        
    Returns:
        np.ndarray: 16kHz单声道音频数组
    """
    try:
        # 首先尝试作为32位浮点PCM数据读取（前端发送的格式）
        try:
            # 前端发送的是32位浮点PCM数据，直接解析
            data = np.frombuffer(audio_data, dtype=np.float32)
            sample_rate = 16000  # 前端已经重采样到16kHz
            
            logger.info(f"成功解析32位浮点PCM数据，样本数: {len(data)}")
            
        except Exception as e:
            logger.warning(f"32位浮点PCM解析失败: {str(e)}，尝试其他格式")
            
            # 尝试使用soundfile读取其他音频格式
            audio_buffer = io.BytesIO(audio_data)
            try:
                data, sample_rate = sf.read(audio_buffer, dtype='float32')
                logger.info(f"使用soundfile解析成功，采样率: {sample_rate}Hz，样本数: {len(data)}")
            except Exception as e2:
                logger.error(f"soundfile解析也失败: {str(e2)}")
                raise HTTPException(status_code=400, detail=f"无法解析音频数据: {str(e2)}")
        
        # 如果是立体声，转换为单声道
        if len(data.shape) > 1:
            data = np.mean(data, axis=1)
            logger.info("转换立体声为单声道")
        
        # 如果采样率不是16kHz，需要重采样
        if sample_rate != 16000:
            logger.info(f"重采样从 {sample_rate}Hz 到 16000Hz")
            # 简单的线性插值重采样
            target_length = int(len(data) * 16000 / sample_rate)
            data = np.interp(
                np.linspace(0, len(data), target_length),
                np.arange(len(data)),
                data
            )
        
        # 确保数据在有效范围内
        data = np.clip(data, -1.0, 1.0)
        
        logger.info(f"音频转换完成，最终样本数: {len(data)}")
        return data.astype(np.float32)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"音频转换失败: {str(e)}")
        raise HTTPException(status_code=400, detail=f"音频格式转换失败: {str(e)}")

def transcribe_audio(audio_array: np.ndarray) -> Dict[str, Any]:
    """
    使用FunASR进行语音识别
    
    Args:
        audio_array: 16kHz单声道音频数组
        
    Returns:
        Dict: 识别结果
    """
    try:
        if model is None:
            raise HTTPException(status_code=500, detail="模型未初始化")
        
        # 创建临时文件保存音频
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as temp_file:
            sf.write(temp_file.name, audio_array, 16000)
            temp_path = temp_file.name
        
        try:
            # 使用FunASR进行识别
            res = model.generate(
                input=temp_path,
                cache={},
                language="auto",  # 自动检测语言
                use_itn=True,     # 使用逆文本标准化
                batch_size_s=60,
                merge_vad=True,
                merge_length_s=15,
            )
            
            # 输出完整的响应结构，帮助调试
            logger.info(f"FunASR返回的原始结果：{res}")
            if res and len(res) > 0:
                logger.info(f"第一个结果的字段：{list(res[0].keys())}")
                for key, value in res[0].items():
                    logger.info(f"字段 {key}: {type(value)} - {value}")
            
            # 处理识别结果
            if res and len(res) > 0:
                # 获取识别文本
                text = rich_transcription_postprocess(res[0]["text"])
                
                # 计算音频总时长（秒）
                audio_samples = len(audio_array)
                sample_rate = 16000  # 采样率
                total_duration = audio_samples / sample_rate
                
                logger.info(f"音频总样本数: {audio_samples}, 采样率: {sample_rate}Hz, 计算得到的总时长: {total_duration:.3f}秒")
                
                # 构造兼容asr格式的响应
                segments = []
                
                if text.strip():  # 如果有识别结果
                    # 检查是否有VAD分段信息
                    if "vad_time" in res[0] and res[0]["vad_time"]:
                        # 使用VAD分段时间信息
                        vad_segments = res[0]["vad_time"]
                        logger.info(f"使用VAD分段时间信息: {vad_segments}")
                        
                        # 将文本按标点符号分割成句子
                        sentences = re.split(r'[。！？.!?，,]', text)
                        sentences = [s.strip() for s in sentences if s.strip()]
                        
                        if not sentences:  # 如果没有标点符号，就把整个文本作为一个句子
                            sentences = [text.strip()]
                        
                        # 尝试将句子匹配到VAD分段
                        if len(sentences) <= len(vad_segments):
                            # 有足够的VAD分段，一一对应
                            for i, sentence in enumerate(sentences):
                                start_time = float(vad_segments[i][0])
                                end_time = float(vad_segments[i][1])
                                # 原来的值是秒，转换为毫秒单位
                                start_time_ms = start_time * 1000.0
                                end_time_ms = end_time * 1000.0
                                logger.info(f'句子: "{sentence}", start_time:{start_time:.2f}秒, end_time:{end_time:.2f}秒')
                                logger.info(f'转换为毫秒: start_time:{start_time_ms:.1f}ms, end_time:{end_time_ms:.1f}ms')
                                segments.append({
                                    "text": sentence,
                                    "t0": round(start_time_ms, 1),
                                    "t1": round(end_time_ms, 1)
                                })
                        else:
                            # VAD分段数量少于句子数量，需要分配
                            vad_total_duration = sum(float(seg[1]) - float(seg[0]) for seg in vad_segments)
                            sentence_count = len(sentences)
                            
                            # 计算每个句子平均时长
                            avg_sentence_duration = vad_total_duration / sentence_count
                            current_vad_index = 0
                            vad_position = 0.0  # 当前VAD段内的位置
                            
                            for i, sentence in enumerate(sentences):
                                current_vad = vad_segments[current_vad_index]
                                vad_start = float(current_vad[0])
                                vad_end = float(current_vad[1])
                                vad_duration = vad_end - vad_start
                                
                                # 计算这个句子在VAD段中的开始和结束位置
                                start_time = vad_start + vad_position
                                end_position = vad_position + avg_sentence_duration
                                
                                # 如果超出当前VAD段，需要跨段
                                while end_position > vad_duration and current_vad_index < len(vad_segments) - 1:
                                    # 剩余时长
                                    remaining = vad_duration - vad_position
                                    end_position -= remaining
                                    
                                    # 移动到下一个VAD段
                                    current_vad_index += 1
                                    current_vad = vad_segments[current_vad_index]
                                    vad_start = float(current_vad[0])
                                    vad_end = float(current_vad[1])
                                    vad_duration = vad_end - vad_start
                                    vad_position = 0
                                
                                # 确保不超出当前VAD段的结束时间
                                end_time = min(vad_start + end_position, vad_end)
                                
                                # 更新VAD段内的位置
                                vad_position = end_position if end_position < vad_duration else 0
                                
                                # 原来的值是秒，转换为毫秒单位
                                start_time_ms = start_time * 1000.0
                                end_time_ms = end_time * 1000.0
                                logger.info(f'句子: "{sentence}", start_time:{start_time:.2f}秒, end_time:{end_time:.2f}秒')
                                logger.info(f'转换为毫秒: start_time:{start_time_ms:.1f}ms, end_time:{end_time_ms:.1f}ms')
                                segments.append({
                                    "text": sentence,
                                    "t0": round(start_time_ms, 1),
                                    "t1": round(end_time_ms, 1)
                                })
                    else:
                        # 没有VAD分段信息，继续使用原来的均分方法
                        logger.info("没有VAD分段信息，使用均分方法分配时间戳")
                        
                        # 将文本按标点符号分割成句子
                        sentences = re.split(r'[。！？.!?，,]', text)
                        sentences = [s.strip() for s in sentences if s.strip()]
                        
                        if not sentences:  # 如果没有标点符号，就把整个文本作为一个句子
                            sentences = [text.strip()]
                        
                        # 为每个句子分配时间戳
                        sentence_count = len(sentences)
                        
                        # 根据句子数量和总时长分配时间，确保时间戳不超过实际音频时长
                        if sentence_count > 0:
                            sentence_duration = total_duration / sentence_count
                            
                            # 创建分段
                            for i, sentence in enumerate(sentences):
                                start_time = i * sentence_duration
                                end_time = (i + 1) * sentence_duration
                                
                                # 确保最后一个句子的结束时间不超过总时长
                                if i == sentence_count - 1:
                                    end_time = min(end_time, total_duration)
                                # 转换为毫秒，和前端保持一致
                                start_time_ms = start_time * 1000.0
                                end_time_ms = end_time * 1000.0
                                logger.info(f'句子: "{sentence}", start_time:{start_time:.2f}秒, end_time:{end_time:.2f}秒')
                                logger.info(f'转换为毫秒: start_time:{start_time_ms:.1f}ms, end_time:{end_time_ms:.1f}ms')
                                segments.append({
                                    "text": sentence,
                                    "t0": round(start_time_ms, 1),
                                    "t1": round(end_time_ms, 1)
                                })
                        else:
                            # 如果分割后没有有效句子，将整个文本作为一个句子
                            logger.info(f'完整文本: "{text.strip()}", start_time:0.00秒, end_time:{total_duration:.2f}秒')
                            segments.append({
                                "text": text.strip(),
                                "t0": 0.0,
                                "t1": round(total_duration * 1000.0, 1)  # 转换为毫秒
                            })
                else:
                    # 没有识别结果，返回空分段
                    segments.append({
                        "text": "",
                        "t0": 0.0,
                        "t1": round(total_duration * 1000.0, 1)  # 转换为毫秒
                    })
                
                logger.info(f"返回总时长(秒): {total_duration:.2f}")
                return {
                    "segments": segments,
                    "buffer_size_ms": int(total_duration * 1000)
                }
            else:
                # 没有识别结果
                total_duration = len(audio_array) / 16000.0
                return {
                    "segments": [{
                        "text": "",
                        "t0": 0.0,
                        "t1": round(total_duration * 1000.0, 1)  # 转换为毫秒
                    }],
                    "buffer_size_ms": int(total_duration * 1000)
                }
                
        finally:
            # 清理临时文件
            try:
                os.unlink(temp_path)
            except:
                pass
                
    except Exception as e:
        logger.error(f"语音识别失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"语音识别失败: {str(e)}")

@app.post("/stream")
async def stream_transcribe(audio: UploadFile = File(...)):
    """
    流式语音识别接口，兼容asr的/stream接口
    
    Args:
        audio: 上传的音频文件
        
    Returns:
        Dict: 识别结果，格式兼容asr
    """
    try:
        # 读取音频数据
        audio_data = await audio.read()
        
        if len(audio_data) == 0:
            raise HTTPException(status_code=400, detail="音频数据为空")
        
        logger.info(f"接收到音频数据，大小: {len(audio_data)} 字节")
        
        # 转换音频格式
        audio_array = convert_audio_to_16k_mono(audio_data)
        
        # 检查音频长度
        duration_ms = len(audio_array) / 16000.0 * 1000
        if duration_ms < 100:  # 少于100ms的音频可能太短
            logger.warning(f"音频时长较短: {duration_ms:.1f}ms")
        
        # 进行语音识别
        result = transcribe_audio(audio_array)
        
        logger.info(f"识别完成，结果: {result}")
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"处理请求时发生错误: {str(e)}")
        raise HTTPException(status_code=500, detail=f"处理请求失败: {str(e)}")

@app.get("/health")
async def health_check():
    """健康检查接口"""
    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "service": "funasr"
    }

@app.on_event("startup")
async def startup_event():
    """应用启动时初始化模型"""
    logger.info("=" * 50)
    logger.info("启动FunASR服务...")
    logger.info("Python版本: %s", sys.version)
    logger.info("工作目录: %s", os.getcwd())
    logger.info("CUDA_VISIBLE_DEVICES: %s", os.environ.get("CUDA_VISIBLE_DEVICES", "未设置"))
    logger.info("=" * 50)
    
    success = init_model()
    if not success:
        logger.error("模型初始化失败，服务可能无法正常工作")
    else:
        logger.info("FunASR服务启动完成！")
    
    # 强制刷新日志
    sys.stdout.flush()
    sys.stderr.flush()

@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时清理资源"""
    logger.info("关闭FunASR服务...")

if __name__ == "__main__":
    import uvicorn
    
    # 从环境变量获取配置
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8178"))
    
    # 添加测试日志，确保日志配置正常工作
    logger.info("=" * 60)
    logger.info("开始启动FunASR服务...")
    logger.info(f"Python版本: {sys.version}")
    logger.info(f"工作目录: {os.getcwd()}")
    logger.info(f"启动FunASR服务，监听 {host}:{port}")
    logger.info("=" * 60)
    
    # 强制刷新日志
    sys.stdout.flush()
    sys.stderr.flush()
    
    # 配置uvicorn的日志，确保不会覆盖我们的日志配置
    log_config = uvicorn.config.LOGGING_CONFIG
    log_config["formatters"]["default"]["fmt"] = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    log_config["formatters"]["access"]["fmt"] = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        log_config=log_config,
        access_log=True
    ) 
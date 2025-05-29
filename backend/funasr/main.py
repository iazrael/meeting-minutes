#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import io
import logging
import tempfile
import numpy as np
import soundfile as sf
from typing import List, Dict, Any
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from funasr import AutoModel
from funasr.utils.postprocess_utils import rich_transcription_postprocess

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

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
        
        model = AutoModel(
            model=model_dir,
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30000},
            device="cuda:0" if os.environ.get("CUDA_VISIBLE_DEVICES") else "cpu",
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
            
            # 处理识别结果
            if res and len(res) > 0:
                # 获取识别文本
                text = rich_transcription_postprocess(res[0]["text"])
                
                # 构造兼容asr格式的响应
                segments = []
                
                # 如果有时间戳信息，使用它；否则创建默认时间戳
                if "timestamp" in res[0] and res[0]["timestamp"]:
                    timestamps = res[0]["timestamp"]
                    words = text.split()
                    
                    # 为每个词分配时间戳
                    if len(timestamps) >= 2:
                        duration = timestamps[-1] - timestamps[0]
                        word_duration = duration / len(words) if words else 0
                        
                        for i, word in enumerate(words):
                            start_time = timestamps[0] + i * word_duration
                            end_time = start_time + word_duration
                            segments.append({
                                "text": word,
                                "t0": start_time / 1000.0,  # 转换为秒
                                "t1": end_time / 1000.0
                            })
                    else:
                        # 如果时间戳信息不完整，创建默认分段
                        segments.append({
                            "text": text,
                            "t0": 0.0,
                            "t1": len(audio_array) / 16000.0
                        })
                else:
                    # 没有时间戳信息，创建单个分段
                    segments.append({
                        "text": text,
                        "t0": 0.0,
                        "t1": len(audio_array) / 16000.0
                    })
                
                return {
                    "segments": segments,
                    "buffer_size_ms": int(len(audio_array) / 16000.0 * 1000)
                }
            else:
                return {
                    "segments": [],
                    "buffer_size_ms": int(len(audio_array) / 16000.0 * 1000)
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
    logger.info("启动FunASR服务...")
    success = init_model()
    if not success:
        logger.error("模型初始化失败，服务可能无法正常工作")

@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时清理资源"""
    logger.info("关闭FunASR服务...")

if __name__ == "__main__":
    import uvicorn
    
    # 从环境变量获取配置
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8178"))
    
    logger.info(f"启动FunASR服务，监听 {host}:{port}")
    
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info"
    ) 
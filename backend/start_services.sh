#!/bin/bash

# 启动所有服务的Shell脚本

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

log_info "开始启动所有服务..."

# 检查uv是否安装
if ! command -v uv &> /dev/null; then
    log_error "uv 未安装，请先安装uv"
    log_info "安装命令: pip install uv"
    exit 1
fi

# 设置环境变量（如果没有设置的话）
export APP_HOST=${APP_HOST:-"127.0.0.1"}
export APP_PORT=${APP_PORT:-"5167"}
export FUNASR_HOST=${FUNASR_HOST:-"127.0.0.1"}
export FUNASR_PORT=${FUNASR_PORT:-"8178"}

log_info "服务配置:"
log_info "  主应用服务: $APP_HOST:$APP_PORT"
log_info "  FunASR服务: $FUNASR_HOST:$FUNASR_PORT"

# 检查端口是否被占用，如果被占用则杀掉程序
check_port() {
    local port=$1
    local service_name=$2
    
    # 查找占用端口的进程PID，尝试多种方法
    local pid=""
    
    # 方法1: 使用lsof
    if command -v lsof &> /dev/null; then
        pid=$(lsof -ti :$port 2>/dev/null | head -1)
    fi
    
    # 方法2: 如果lsof没找到，使用ss
    if [ -z "$pid" ] && command -v ss &> /dev/null; then
        pid=$(ss -tlnp 2>/dev/null | grep ":$port " | grep -o 'pid=[0-9]*' | cut -d'=' -f2 | head -1)
    fi
    
    # 方法3: 如果ss也没找到，使用netstat
    if [ -z "$pid" ] && command -v netstat &> /dev/null; then
        pid=$(netstat -tlnp 2>/dev/null | grep ":$port " | awk '{print $7}' | cut -d'/' -f1 | head -1)
    fi
    
    if [ -n "$pid" ] && [ "$pid" != "-" ]; then
        log_warning "端口 $port ($service_name) 已被占用，PID: $pid"
        
        # 获取进程信息
        local process_info=$(ps -p $pid -o comm= 2>/dev/null || echo "未知进程")
        log_info "占用进程: $process_info (PID: $pid)"
        
        # 尝试优雅地终止进程
        log_info "尝试优雅地停止进程 $pid..."
        if kill -TERM $pid 2>/dev/null; then
            # 等待进程结束
            local count=0
            while [ $count -lt 5 ] && kill -0 $pid 2>/dev/null; do
                sleep 1
                count=$((count + 1))
            done
            
            # 如果进程仍在运行，强制杀掉
            if kill -0 $pid 2>/dev/null; then
                log_warning "进程未响应TERM信号，强制终止..."
                kill -KILL $pid 2>/dev/null
                sleep 1
            fi
            
            # 再次检查进程是否已终止
            if kill -0 $pid 2>/dev/null; then
                log_error "无法终止进程 $pid，请手动处理"
                return 1
            else
                log_success "成功释放端口 $port"
            fi
        else
            log_error "无法发送终止信号给进程 $pid"
            return 1
        fi
    fi
    
    return 0
}

# 检查所有端口
log_info "检查端口占用情况..."
if ! check_port $APP_PORT "主应用"; then
    log_error "无法释放主应用端口 $APP_PORT，退出"
    exit 1
fi

if ! check_port $FUNASR_PORT "FunASR"; then
    log_error "无法释放FunASR端口 $FUNASR_PORT，退出"
    exit 1
fi

log_success "所有端口检查完成"

# 创建PID文件目录
PID_DIR="$SCRIPT_DIR/pids"
mkdir -p "$PID_DIR"

# 创建日志目录
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

# 设置Python环境变量，禁用输出缓冲
export PYTHONUNBUFFERED=1

# 启动主应用服务
log_info "启动主应用服务 (app/main.py)..."
cd "$SCRIPT_DIR"
uv run uvicorn app.main:app --host $APP_HOST --port $APP_PORT --reload --log-level info > "$LOG_DIR/app.log" 2>&1 &
APP_PID=$!
echo $APP_PID > "$PID_DIR/app.pid"
log_success "主应用服务已启动，PID: $APP_PID"
log_info "主应用日志文件: $LOG_DIR/app.log"

# 等待一下确保第一个服务启动
sleep 2

# 启动FunASR服务
log_info "启动FunASR服务 (funasr/main.py)..."
cd "$SCRIPT_DIR"
uv run uvicorn funasr.main:app --host $FUNASR_HOST --port $FUNASR_PORT --reload --log-level info --access-log > "$LOG_DIR/funasr.log" 2>&1 &
FUNASR_PID=$!
echo $FUNASR_PID > "$PID_DIR/funasr.pid"
log_success "FunASR服务已启动，PID: $FUNASR_PID"
log_info "FunASR日志文件: $LOG_DIR/funasr.log"

# 创建停止脚本
cat > "$SCRIPT_DIR/stop_services.sh" << 'EOF'
#!/bin/bash

# 停止所有服务的Shell脚本

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$SCRIPT_DIR/pids"

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

stop_service() {
    local service_name=$1
    local pid_file="$PID_DIR/$service_name.pid"
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            log_info "停止 $service_name 服务 (PID: $pid)..."
            kill "$pid"
            sleep 2
            if kill -0 "$pid" 2>/dev/null; then
                log_info "强制停止 $service_name 服务..."
                kill -9 "$pid"
            fi
            log_success "$service_name 服务已停止"
        else
            log_info "$service_name 服务已经停止"
        fi
        rm -f "$pid_file"
    else
        log_info "$service_name 服务PID文件不存在"
    fi
}

log_info "停止所有服务..."
stop_service "app"
stop_service "funasr"

# 清理PID目录
if [ -d "$PID_DIR" ] && [ -z "$(ls -A "$PID_DIR")" ]; then
    rmdir "$PID_DIR"
fi

log_success "所有服务已停止"
EOF

chmod +x "$SCRIPT_DIR/stop_services.sh"

log_success "服务启动完成！"
log_info "服务访问地址:"
log_info "  主应用服务: http://$APP_HOST:$APP_PORT"
log_info "  FunASR服务: http://$FUNASR_HOST:$FUNASR_PORT"
log_info ""
log_info "日志文件位置:"
log_info "  主应用日志: $LOG_DIR/app.log"
log_info "  FunASR日志: $LOG_DIR/funasr.log"
log_info ""
log_info "实时查看日志命令:"
log_info "  主应用: tail -f $LOG_DIR/app.log"
log_info "  FunASR: tail -f $LOG_DIR/funasr.log"
log_info "  所有日志: tail -f $LOG_DIR/*.log"
log_info ""
log_info "要停止所有服务，请运行: ./stop_services.sh"
log_info "要查看服务状态，请运行: ps aux | grep uvicorn"

# 直接查看所有日志
echo ""
log_info "开始实时查看所有服务日志 (按Ctrl+C返回)..."
sleep 1
tail -f "$LOG_DIR/app.log" "$LOG_DIR/funasr.log"

# 等待用户中断
log_info "按 Ctrl+C 停止所有服务..."
trap 'log_info "正在停止服务..."; ./stop_services.sh; exit 0' INT

# 保持脚本运行
wait 
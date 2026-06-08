#!/bin/bash
# Railway 快速部署脚本

set -e

echo "🚂 Railway.app 部署准备脚本"
echo "=========================="

# 检查是否安装了 Railway CLI
if ! command -v railway &> /dev/null; then
    echo "❌ 未安装 Railway CLI"
    echo "📦 正在安装..."
    npm install -g @railway/cli
fi

# 检查是否登录
if ! railway whoami &> /dev/null; then
    echo "🔐 请先登录 Railway..."
    railway login
fi

echo "✅ Railway CLI 已就绪"
echo ""

# 检查 Git 状态
if [ -d .git ]; then
    echo "📦 Git 仓库检测到"
    echo "⚠️  请确保代码已推送到 GitHub："
    echo "   git add ."
    echo "   git commit -m 'chore: add Railway deployment'"
    echo "   git push origin main"
    echo ""
fi

echo "🚀 开始部署..."
echo ""

# 初始化 Railway 项目
railway init

echo ""
echo "✅ Railway 项目已创建！"
echo ""
echo "📋 下一步操作："
echo "1. 在 Railway 控制台配置环境变量"
echo "2. 运行 'railway up' 部署"
echo "3. 运行 'railway domain' 获取公网 URL"
echo ""
echo "📖 详细文档：docs/RAILWAY_DEPLOY.md"

# Railway 快速部署脚本 (Windows PowerShell)

Write-Host "🚂 Railway.app 部署准备脚本" -ForegroundColor Cyan
Write-Host "==========================" -ForegroundColor Cyan

# 检查是否安装了 Railway CLI
try {
    $null = Get-Command railway -ErrorAction Stop
    Write-Host "✅ Railway CLI 已安装" -ForegroundColor Green
} catch {
    Write-Host "❌ 未安装 Railway CLI" -ForegroundColor Red
    Write-Host "📦 正在安装..." -ForegroundColor Yellow
    npm install -g @railway/cli
}

# 检查是否登录
try {
    railway whoami 2>&1 | Out-Null
    Write-Host "✅ 已登录 Railway" -ForegroundColor Green
} catch {
    Write-Host "🔐 请先登录 Railway..." -ForegroundColor Yellow
    railway login
}

Write-Host ""

# 检查 Git 状态
if (Test-Path .git) {
    Write-Host "📦 Git 仓库检测到" -ForegroundColor Green
    Write-Host "⚠️  请确保代码已推送到 GitHub：" -ForegroundColor Yellow
    Write-Host "   git add ."
    Write-Host "   git commit -m 'chore: add Railway deployment'"
    Write-Host "   git push origin main"
    Write-Host ""
}

Write-Host "🚀 开始部署..." -ForegroundColor Cyan
Write-Host ""

# 初始化 Railway 项目
railway init

Write-Host ""
Write-Host "✅ Railway 项目已创建！" -ForegroundColor Green
Write-Host ""
Write-Host "📋 下一步操作：" -ForegroundColor Cyan
Write-Host "1. 在 Railway 控制台配置环境变量"
Write-Host "2. 运行 'railway up' 部署"
Write-Host "3. 运行 'railway domain' 获取公网 URL"
Write-Host ""
Write-Host "📖 详细文档：docs/RAILWAY_DEPLOY.md" -ForegroundColor Yellow

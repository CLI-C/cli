# Railway.app 部署指南

## 前置要求

1. GitHub 账号（用于登录 Railway）
2. 项目代码已推送到 GitHub 仓库

## 部署步骤

### 1. 准备代码

```bash
# 确保代码已提交并推送到 GitHub
git add .
git commit -m "chore: add Railway deployment config"
git push origin main
```

### 2. 登录 Railway

1. 访问 [railway.app](https://railway.app)
2. 点击 **"Login"** → **"Login with GitHub"**
3. 授权 Railway 访问你的 GitHub 账号

### 3. 创建项目

1. 点击 **"New Project"**
2. 选择 **"Deploy from GitHub Repo"**
3. 找到并选择你的 RPA 仓库
4. Railway 会自动检测到 `Dockerfile` 和 `railway.json`

### 4. 配置环境变量

在 Railway 项目设置中，添加以下环境变量：

```env
# 必填
DEEPSEEK_API_KEY=sk-your-deepseek-api-key

# 可选（有默认值）
DEEPSEEK_ENABLE_LLM=1
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
API_KEY=your-secret-api-key  # 设置后，API 需要此 key 访问
RPA_BROWSER=chrome
RPA_HEADLESS=1
```

**添加环境变量方法：**
1. 在 Railway 项目中点击你的服务
2. 选择 **"Variables"** 标签
3. 点击 **"New Variable"** 添加

### 5. 持久化存储（重要！）

Railway 默认不持久化数据。如果需要保留数据：

1. 点击服务 → **"Settings"**
2. 找到 **"Volumes"**
3. 添加卷挂载：
   - Mount Path: `/app/data`
   - 这会持久化 `data/` 目录

### 6. 获取公网 URL

1. 部署完成后，点击 **"Settings"**
2. 找到 **"Networking"** → **"Public Networking"**
3. Railway 会分配一个公网域名，格式如：
   ```
   https://your-project-name.up.railway.app
   ```

### 7. 自定义域名（可选）

1. 在 **"Settings"** → **"Networking"**
2. 点击 **"Custom Domain"**
3. 输入你的域名（如 `rpa.yourdomain.com`）
4. 按提示配置 DNS CNAME 记录

## 部署后验证

```bash
# 健康检查
curl https://your-project-name.up.railway.app/health

# 访问 Web UI
open https://your-project-name.up.railway.app

# API 测试（如果设置了 API_KEY）
curl -H "X-API-Key: your-secret-api-key" \
     https://your-project-name.up.railway.app/api/config
```

## 常见问题

### Q: 部署失败，日志显示 "port binding failed"
A: Railway 会自动设置 `PORT` 环境变量，已在配置中适配。

### Q: 数据重启后丢失
A: 需要配置 Volumes 挂载 `/app/data` 目录。

### Q: 如何查看日志？
A: Railway 控制台 → 点击服务 → **"Deployments"** → 点击最新部署 → **"View Logs"**

### Q: 如何更新部署？
A: 推送代码到 GitHub，Railway 会自动重新部署：
```bash
git add .
git commit -m "update: your changes"
git push origin main
```

## 费用说明

- Railway 提供 **$5 免费额度/月**
- 个人项目通常足够
- 超出后按用量计费

## 相关链接

- [Railway 文档](https://docs.railway.app)
- [Railway 定价](https://railway.app/pricing)

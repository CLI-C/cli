# 🚀 快速部署到 Railway.app

## 3 步部署

### 1️⃣ 推送代码到 GitHub

```bash
# 初始化 git（如果还没有）
git init

# 添加所有文件
git add .

# 提交
git commit -m "feat: prepare for Railway deployment"

# 推送到 GitHub（先在 GitHub 创建仓库）
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

### 2️⃣ 在 Railway 创建项目

1. 访问 [railway.app](https://railway.app) → 使用 GitHub 登录
2. 点击 **"New Project"**
3. 选择 **"Deploy from GitHub Repo"**
4. 选择你的仓库 → 自动开始部署

### 3️⃣ 配置环境变量

在 Railway 项目中：
1. 点击你的服务
2. 进入 **"Variables"** 标签
3. 添加以下变量：

```env
DEEPSEEK_API_KEY=sk-你的密钥
API_KEY=你的访问密钥（可选但推荐）
```

## ✅ 部署完成！

Railway 会自动分配公网 URL，格式如：
```
https://your-project.up.railway.app
```

## 📖 详细文档

- [完整部署指南](docs/RAILWAY_DEPLOY.md)
- [环境变量配置](.env.railway)

## 🎯 部署后验证

```bash
# 健康检查
curl https://your-project.up.railway.app/health

# 访问 Web UI
open https://your-project.up.railway.app

# API 测试
curl -H "X-API-Key: your-api-key" \
     https://your-project.up.railway.app/api/config
```

## ⚠️ 重要提示

1. **数据持久化**：Railway 需要手动配置 Volumes
   - Settings → Volumes → 添加 `/app/data`

2. **免费额度**：Railway 提供 $5/月免费额度，个人项目足够

3. **自动部署**：推送到 GitHub 后 Railway 自动重新部署

4. **自定义域名**：Settings → Networking → Custom Domain

## 🆘 遇到问题？

1. 查看 Railway 部署日志
2. 检查环境变量是否正确
3. 参考 [常见问题](docs/RAILWAY_DEPLOY.md#常见问题)

---

**需要帮助？** 查看 [Railway 文档](https://docs.railway.app)

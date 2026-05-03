# 本地运行说明

## 1. 启动 API 服务

双击或在终端运行：

```powershell
F:\RPA\scripts\start_api.bat
```

保持窗口不要关闭。

浏览器打开：

```text
http://127.0.0.1:8010/
```

看到 `status: running` 就说明 API 服务正常。

## 2. 启动 Mock ERP

另开一个窗口，双击或运行：

```powershell
F:\RPA\scripts\start_mock_erp.bat
```

浏览器打开：

```text
http://127.0.0.1:8877/mock_erp/index.html
```

## 3. 跑 5 条样本演示并生成 Dashboard

双击或运行：

```powershell
F:\RPA\scripts\run_smoke_and_dashboard.bat
```

完成后打开：

```text
F:\RPA\dashboards\ap_dashboard.html
```

## 4. 推荐顺序

1. 先运行 `start_api.bat`
2. 浏览器打开 `http://127.0.0.1:8010/`
3. 再运行 `start_mock_erp.bat`
4. 打开 Mock ERP 页面
5. 运行 `run_smoke_and_dashboard.bat`


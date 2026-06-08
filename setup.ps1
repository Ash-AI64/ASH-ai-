# 一键安装脚本 - 在服务器 PowerShell 中运行
Write-Host "=== 飞书机器人部署 ===" -ForegroundColor Green

# 1. 下载 Python
Write-Host "[1/5] 下载 Python..." -ForegroundColor Yellow
$pythonUrl = if ([Environment]::Is64BitOperatingSystem) {
    "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
} else {
    "https://www.python.org/ftp/python/3.12.10/python-3.12.10.exe"
}
Invoke-WebRequest -Uri $pythonUrl -OutFile C:\python-setup.exe -UseBasicParsing

# 2. 安装 Python
Write-Host "[2/5] 安装 Python..." -ForegroundColor Yellow
Start-Process -FilePath C:\python-setup.exe -ArgumentList "/quiet","InstallAllUsers=1","PrependPath=1","Include_test=0" -Wait
$env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
python --version

# 3. 创建项目目录
Write-Host "[3/5] 创建项目..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path C:\feishu-bot | Out-Null

# 安装依赖
pip install lark-oapi anthropic -q

# 4. 下载机器人代码
Write-Host "[4/5] 下载代码..." -ForegroundColor Yellow
iwr -Uri "https://raw.githubusercontent.com/Ash-AI64/ASH-ai-/main/bot.py" -OutFile C:\feishu-bot\bot.py -UseBasicParsing

# 5. 创建启动任务
Write-Host "[5/5] 创建自启动任务..." -ForegroundColor Yellow
$action = New-ScheduledTaskAction -Execute "python" -Argument "C:\feishu-bot\bot.py" -WorkingDirectory "C:\feishu-bot"
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "FeishuBot" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "FeishuBot"

Write-Host "=== 部署完成! ===" -ForegroundColor Green
Write-Host "机器人在飞书中随时可用。任何问题输入以下命令查看:"
Write-Host "  Get-ScheduledTaskInfo -TaskName FeishuBot"

# AU_PBS_XML - 配置定时任务（PowerShell 版本）
# 支持错过时间后补运行

$TaskName = "AutoUpdate_AU_PBS_XML"
$ScriptPath = "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\AU_PBS_XML\run_check.bat"
$Description = "AU_PBS_XML - 每日检查并下载澳大利亚 PBS XML V3 文件更新。如果错过执行时间，开机后会自动补运行。"

Write-Host "=" * 80
Write-Host "配置定时任务: $TaskName"
Write-Host "=" * 80

# 删除已存在的任务
try {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "✓ 已删除旧任务（如果存在）"
} catch {
    Write-Host "旧任务不存在，继续创建新任务"
}

# 创建触发器（每天 9:00）
$Trigger = New-ScheduledTaskTrigger -Daily -At 9:00AM

# 创建操作
$Action = New-ScheduledTaskAction -Execute $ScriptPath

# 创建设置（关键：StartWhenAvailable 允许错过时间后补运行）
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)

# 注册任务
Register-ScheduledTask `
    -TaskName $TaskName `
    -Trigger $Trigger `
    -Action $Action `
    -Settings $Settings `
    -Description $Description `
    -RunLevel Highest

Write-Host ""
Write-Host "✓ 任务创建成功！"
Write-Host ""
Write-Host "任务配置:"
Write-Host "  • 每天 9:00 自动执行"
Write-Host "  • 如果错过执行时间，开机后会自动补运行"
Write-Host "  • 使用电池时也会运行"
Write-Host "  • 自动下载并解压 PBS XML V3 文件"
Write-Host ""
Write-Host "管理命令:"
Write-Host "  查看任务: Get-ScheduledTask -TaskName '$TaskName'"
Write-Host "  手动运行: Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "  禁用任务: Disable-ScheduledTask -TaskName '$TaskName'"
Write-Host "  启用任务: Enable-ScheduledTask -TaskName '$TaskName'"
Write-Host "  删除任务: Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"
Write-Host ""
Write-Host "=" * 80

# 验证任务
Write-Host ""
Write-Host "验证任务配置..."
$Task = Get-ScheduledTask -TaskName $TaskName
Write-Host "  任务状态: $($Task.State)"
Write-Host "  下次运行: $(Get-ScheduledTaskInfo -TaskName $TaskName | Select-Object -ExpandProperty NextRunTime)"
Write-Host ""
Write-Host "✓ 配置完成！"

# NHS Drug Tariff Scraper - Installation Script
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "NHS Drug Tariff 爬虫 - 快速安装" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

Set-Location $PSScriptRoot

Write-Host "[1/3] 检查Python环境..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host "✓ $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Python未安装或未添加到PATH" -ForegroundColor Red
    pause
    exit 1
}
Write-Host ""

Write-Host "[2/3] 安装依赖包..." -ForegroundColor Yellow
pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ 依赖安装失败" -ForegroundColor Red
    pause
    exit 1
}
Write-Host "✓ 依赖安装完成" -ForegroundColor Green
Write-Host ""

Write-Host "[3/3] 运行配置测试..." -ForegroundColor Yellow
python test_config.py
Write-Host ""

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "安装完成！" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "下一步操作:" -ForegroundColor Yellow
Write-Host "  1. 运行 run_scraper.ps1 测试爬虫" -ForegroundColor White
Write-Host "  2. 以管理员运行 setup_scheduler.py 配置定时任务" -ForegroundColor White
Write-Host ""
Write-Host "按任意键退出..."
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")

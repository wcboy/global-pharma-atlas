# NHS Drug Tariff Scraper - Run Script
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "NHS Drug Tariff 数据爬虫" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

Set-Location $PSScriptRoot

Write-Host "正在运行爬虫..." -ForegroundColor Yellow
python scraper.py

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "执行完成" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "按任意键退出..."
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")

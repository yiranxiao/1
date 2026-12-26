@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

echo ==========================================
echo 企业生产库存管理系统 - Windows 独立版构建
echo ==========================================
echo 本脚本只在构建电脑运行；最终用户只需运行 EXE。
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo [失败] 未找到 Python Launcher。构建电脑需要安装 Python 3.10 或更高版本。
  goto :failed
)

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo [失败] Python 版本低于 3.10，请安装 Python 3.10 或更高版本。
  goto :failed
)

echo [1/4] 安装构建依赖...
py -3 -m pip install --upgrade pip
if errorlevel 1 goto :failed
py -3 -m pip install -r requirements-build.txt
if errorlevel 1 goto :failed

echo.
echo [2/4] 运行核心业务自动化测试...
py -3 -m unittest -v test_production_core.py
if errorlevel 1 goto :failed

echo.
echo [3/4] 构建 Windows 单文件 EXE...
py -3 -m PyInstaller --noconfirm --clean business_manager.spec
if errorlevel 1 goto :failed

echo.
echo [4/4] 检查构建产物...
if not exist "dist\企业生产库存管理系统.exe" goto :failed
for %%F in ("dist\企业生产库存管理系统.exe") do set EXE_SIZE=%%~zF
echo [成功] Windows 独立版已生成。
echo 文件：%CD%\dist\企业生产库存管理系统.exe
echo 大小：%EXE_SIZE% 字节
echo 请在目标 Windows 电脑验证首次启动、数据保存和备份恢复后再正式使用。
echo.
pause
exit /b 0

:failed
echo.
echo [失败] 构建或测试未完成。请检查上方错误信息；不要分发 dist 中的旧文件。
pause
exit /b 1

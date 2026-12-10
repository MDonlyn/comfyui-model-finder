@echo off
REM ============================================
REM ComfyUI Model Finder - Windows 打包脚本
REM 生成单个 .exe 文件
REM ============================================

echo.
echo ============================================
REM 检查 Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 未找到 Python，请先安装 Python 3.8+
    pause
    exit /b 1
)

python --version
echo.

REM 安装 PyInstaller
echo [1/3] 安装 PyInstaller...
python -m pip install pyinstaller --quiet
if errorlevel 1 (
    echo [ERROR] PyInstaller 安装失败
    pause
    exit /b 1
)

REM 进入项目目录
cd /d "%~dp0"

REM 清理旧构建
echo [2/3] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist *.spec del /q *.spec

REM 打包（单个 exe，无控制台窗口）
echo [3/3] 打包中...
python -m PyInstaller ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "ComfyUIModelFinder" ^
    --add-data "scanner.py;." ^
    --add-data "searcher.py;." ^
    --add-data "github_search.py;." ^
    --add-data "app.py;." ^
    gui.py

if errorlevel 1 (
    echo [ERROR] 打包失败
    pause
    exit /b 1
)

echo.
echo ============================================
echo 打包完成！
echo 可执行文件位置: dist\ComfyUIModelFinder.exe
echo ============================================

if exist "dist\ComfyUIModelFinder.exe" (
    echo.
    echo 文件大小:
    dir "dist\ComfyUIModelFinder.exe" | find "ComfyUIModelFinder.exe"
)

pause

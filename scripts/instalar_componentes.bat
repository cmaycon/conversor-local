@echo off
chcp 65001 >nul
rem Baixa os componentes do Conversor Local para dentro desta pasta (uma única vez).
cd /d "%~dp0"

echo.
echo  Conversor Local - instalar componentes
echo  --------------------------------------
echo  1. LibreOffice (gerar PDFs)        ~370 MB  - necessario
echo  2. OCR (ler PDFs escaneados)       ~23 MB   - recomendado
echo  3. IA do Assistente                ~3 GB    - opcional
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_libreoffice.ps1
if errorlevel 1 goto erro
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ocr.ps1
if errorlevel 1 goto erro

echo.
choice /c SN /m "Baixar tambem a IA do Assistente (~3 GB)"
if errorlevel 2 goto fim
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_ia.ps1
if errorlevel 1 goto erro

:fim
echo.
echo  Pronto! Abra o "Conversor Local.exe".
pause
exit /b 0

:erro
echo.
echo  Algo deu errado. Confira sua internet e rode de novo.
pause
exit /b 1

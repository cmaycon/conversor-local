@echo off
rem Abre o Conversor Local. Na primeira vez, cria o ambiente e instala as dependências.
cd /d "%~dp0"

rem Pasta copiada de outro computador: o ambiente antigo aponta para um Python
rem que não existe aqui. Nesse caso, apaga e prepara de novo.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import PySide6" >nul 2>&1 || rmdir /s /q .venv
)

if not exist ".venv\Scripts\pythonw.exe" (
    echo Preparando o ambiente pela primeira vez, aguarde...
    py -3 -m venv .venv || python -m venv .venv || (
        echo Python nao encontrado. Instale o Python 3.11 ou mais novo.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || (
        echo Falha ao instalar as dependencias.
        pause
        exit /b 1
    )
)

start "" ".venv\Scripts\pythonw.exe" -m conversor

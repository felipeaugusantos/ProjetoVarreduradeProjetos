@echo off
echo Instalando dependencias...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo Erro ao instalar dependencias.
    pause
    exit /b 1
)
echo.
echo Iniciando Varredura de Projetos...
python main.py
pause

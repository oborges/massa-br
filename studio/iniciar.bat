@echo off
rem Windows: de duplo clique neste arquivo para iniciar o massa-br Studio.
rem Tambem funciona no Prompt de Comando:  studio\iniciar.bat --porta 9000
setlocal
cd /d "%~dp0.."
set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo E preciso Python 3.10 ou mais novo.
  echo Instale em https://www.python.org/downloads/ ^(marque "Add python.exe to PATH"^)
  echo ou rode:  winget install Python.Python.3.12
  echo.
  pause
  exit /b 1
)
%PY% -X utf8 studio\iniciar.py %*
if errorlevel 1 pause

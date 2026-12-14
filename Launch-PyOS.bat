@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

set "accel=whpx:tcg"
if /i "%~1"=="--tcg" set "accel=tcg"
set "version="
if exist VERSION set /p "version="<VERSION
if not defined version (
    echo Missing VERSION. Extract the entire PyOS package before launching.
    goto failed
)
set "image=dist\PyOS-%version%-x86_64.img"
if not exist "%image%" (
    echo Missing "%image%".
    echo Extract the Windows release ZIP, or put the matching disk image in dist.
    goto failed
)

set "qemu=%ProgramFiles%\qemu\qemu-system-x86_64.exe"
if not exist "%qemu%" for %%Q in (qemu-system-x86_64.exe) do set "qemu=%%~$PATH:Q"
if not exist "%qemu%" (
    echo Install QEMU for Windows with x86_64 emulation and UEFI firmware.
    echo Use the default installation folder or add QEMU to PATH.
    goto failed
)
for %%Q in ("%qemu%") do set "firmware=%%~dpQshare"
if not exist "%firmware%\edk2-x86_64-code.fd" goto missingFirmware
if not exist "%firmware%\edk2-i386-vars.fd" goto missingFirmware

rem Keep each VM's writable firmware state separate from the original files.
set "run=%TEMP%\PyOS-%RANDOM%-%RANDOM%"
mkdir "%run%" || goto failed
copy /b "%firmware%\edk2-i386-vars.fd" "%run%\vars.fd" >nul || goto failed
echo Starting PyOS %version%. Use System - Shut down to exit the VM.
"%qemu%" -name "PyOS %version%" -machine q35,accel=%accel% -m 512M -smp 1 ^
    -drive "if=pflash,format=raw,readonly=on,file=%firmware%\edk2-x86_64-code.fd" ^
    -drive "if=pflash,format=raw,file=%run%\vars.fd" ^
    -drive "format=raw,if=virtio,readonly=on,file=%image%" ^
    -fw_cfg name=opt/pyos,string=G1024x768 -display sdl ^
    -serial stdio -monitor none -net none -no-reboot
set "result=%errorlevel%"
del /q "%run%\vars.fd"
rmdir "%run%"
if not "%result%"=="0" (
    echo QEMU exited with code %result%. For software emulation try Launch-PyOS.bat --tcg
    goto failed
)
popd
exit /b 0

:missingFirmware
echo Missing QEMU UEFI firmware in "%firmware%".
:failed
popd
pause
exit /b 1

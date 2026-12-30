@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
rem WHPX can pause on Q35 guest resets. TCG completes the full UEFI reboot.
set "accel=tcg"
set "online=-netdev user,id=n -device virtio-net-pci,disable-legacy=on,netdev=n"
set "network=%online%"
set "data="
set "bus=virtio"
set "ro=off"
rem R asks PyOS for a guest root desktop on the X desktop.
set "mode=R"
set "resolution=1024x768"
set "installed="
set "create="
set "blank="
set "nodata="
set "display=sdl"
set "cpus=2"
set "version="
if exist VERSION set /p "version="<VERSION
if not defined version (
    echo Extract the entire PyOS package, including VERSION.
    goto failed
)
:args
if "%~1"=="" goto launch
if /i "%~1"=="--tcg" (
    set "accel=tcg"
) else if /i "%~1"=="--network" (
    set "network=%online%"
) else if /i "%~1"=="--offline" (
    set "network=-net none"
) else if /i "%~1"=="--whpx" (
    set "accel=whpx"
) else if /i "%~1"=="--cpus" (
    set "cpus="
    for %%C in (1 2 3 4 5 6 7 8) do if "%~2"=="%%C" set "cpus=%%C"
    if not defined cpus goto usage
    shift
) else if /i "%~1"=="--resolution" (
    set "resolution="
    for %%R in (800x600 1024x768 1280x720 1280x800 1920x1080) do if /i "%~2"=="%%R" set "resolution=%%R"
    if not defined resolution goto usage
    shift
) else if /i "%~1"=="--user" (
    if "%mode%"=="R" set "mode=G"
) else if /i "%~1"=="--legacy" (
    set "mode=L"
) else if /i "%~1"=="--text" (
    set "mode=T"
) else if /i "%~1"=="--serial" (
    set "mode=T"
    set "display=none"
) else if /i "%~1"=="--menu" (
    set "mode=M"
) else if /i "%~1"=="--install-disk" (
    set "blank=1"
) else if /i "%~1"=="--installed" (
    set "installed=1"
) else if /i "%~1"=="--create-data" (
    set "create=1"
) else if /i "%~1"=="--no-data" (
    set "nodata=1"
) else if /i "%~1"=="--ahci" (
    set "bus=ahci"
) else if /i "%~1"=="--virtio" (
    set "bus=virtio"
) else if /i "%~1"=="--readonly" (
    set "ro=on"
) else if /i "%~1"=="--data" (
    if "%~2"=="" goto usage
    set "data=%~2"
    shift
) else (
    goto usage
)
shift
goto args

:launch
set "image=dist\PyOS-%version%-x86_64.iso"

set "media=ISO"
if defined installed (
    if defined create goto usage
    if defined blank goto usage
    if defined nodata goto usage
    if "%ro%"=="on" goto usage
    if "%bus%"=="ahci" goto usage
    set "media=installed disk"
    if not defined data set "data=data\installed.img"
    goto locateQEMU
)
if not exist "%image%" (
    echo Missing "%image%". Run make on a build host and copy the ISO to dist.
    goto failed
)
:locateQEMU
set "qemu=%ProgramFiles%\qemu\qemu-system-x86_64.exe"
if not exist "%qemu%" for %%Q in (qemu-system-x86_64.exe) do set "qemu=%%~$PATH:Q"
if not exist "%qemu%" (
    echo Install QEMU for Windows with x86_64 emulation, SDL and EDK2.
    goto failed
)
for %%Q in ("%qemu%") do set "firmware=%%~dpQshare"
if not exist "%firmware%\edk2-x86_64-code.fd" goto missingFirmware
if not exist "%firmware%\edk2-i386-vars.fd" goto missingFirmware

set storage=
set live=-drive "if=none,id=live,media=cdrom,format=raw,readonly=on,file=%image%" -device ide-cd,bus=ide.5,drive=live,bootindex=1
if defined installed (
    set "live="
    if not exist "%data%" (
        echo Missing installed disk. Use --install-disk for a new guest installation.
        goto failed
    )
)
if defined blank (
    if defined create goto usage
    if defined nodata goto usage
    if defined data goto usage
    if "%ro%"=="on" goto usage
    set "data=data\installed.img"
    powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; [void][IO.Directory]::CreateDirectory('data'); $f=[IO.File]::Open('data\installed.img',[IO.FileMode]::CreateNew); try{$f.SetLength(1GB)}finally{$f.Dispose()}"
    if errorlevel 1 goto failed
)
if defined nodata if defined data goto usage
if defined nodata if defined create goto usage
if defined nodata goto boot
if defined create if defined data goto usage
if defined create (
    powershell.exe -NoProfile -NonInteractive -File "tools\New-PyOSHome.ps1"
    if errorlevel 1 goto failed
)
if not defined data if exist "data\home.img" set "data=data\home.img"
if not defined data goto boot
if "%bus%"=="ahci" if "%ro%"=="on" goto usage
rem Allow regular local image files only. Exclude device paths, links and release media.
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $p=$env:data; if($p.StartsWith('\') -or $p.Contains(',') -or $p.Substring([Math]::Min(2,$p.Length)).Contains(':')){exit 1}; $f=Get-Item -LiteralPath $p; if($f -isnot [IO.FileInfo] -or $f.Extension -ne '.img' -or $f.Name -like 'PyOS-*.img' -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $f.Length -lt 512){exit 1}"
if errorlevel 1 (
    echo Supply a dedicated local data .img file. Relative paths start beside the launcher.
    goto failed
)
set "device=virtio-blk-pci,disable-legacy=on,drive=home"
if "%bus%"=="ahci" set "device=ide-hd,bus=ide.0,drive=home"
set storage=-drive "if=none,id=home,format=raw,readonly=%ro%,file=%data%" -device %device%
echo Data disk "%data%" via %bus%, read-only=%ro%

:boot
set "run=%TEMP%\PyOS-%RANDOM%-%RANDOM%"
mkdir "%run%" || goto failed
copy /b "%firmware%\edk2-i386-vars.fd" "%run%\vars.fd" >nul || goto failed
echo Starting PyOS %version% from %media% with %accel%. Reboot restarts the VM. Shut down exits QEMU.
set "restartdevice="
set "restartflag="
if "%accel%"=="whpx" (
    echo WHPX reboot restarts the QEMU process. Use --tcg if acceleration fails.
    set "restartdevice=-device isa-debug-exit,iobase=0x501,iosize=1"
    set "restartflag=W"
)
:launchvm
if "%mode%"=="R" echo All X apps run as guest root for testing. Use --user for a regular desktop.
"%qemu%" -name "PyOS %version%" -machine q35,accel=%accel% -rtc base=utc -cpu max -m 2816M -smp %cpus% ^
    -drive "if=pflash,format=raw,readonly=on,file=%firmware%\edk2-x86_64-code.fd" ^
    -drive "if=pflash,format=raw,file=%run%\vars.fd" ^
    %live% %storage% %restartdevice% ^
    -fw_cfg name=opt/pyos,string=%mode%%restartflag%%resolution% -display %display% ^
    -serial stdio -monitor none %network%
set "result=%errorlevel%"
if "%accel%"=="whpx" if "%result%"=="85" goto launchvm
del /q "%run%\vars.fd"
rmdir "%run%"
if not "%result%"=="0" (
    echo QEMU exited with code %result%. Check the QEMU output above.
    goto failed
)
popd
exit /b 0

:usage
echo Launch-PyOS.bat [--user] [--network ^| --offline] [--cpus 1-8] [--menu] [--installed ^| --install-disk ^| --create-data ^| --data file.img ^| --no-data] [--virtio ^| --ahci] [--readonly] [--tcg ^| --whpx] [--text ^| --serial ^| --legacy] [--resolution WIDTHxHEIGHT]
echo Modes: 800x600 1024x768 1280x720 1280x800 1920x1080
echo Read-only data requires VirtIO. Create-data always uses a new data\home.img.
goto failed
:missingFirmware
echo Missing QEMU UEFI firmware in "%firmware%".
:failed
popd
pause
exit /b 1

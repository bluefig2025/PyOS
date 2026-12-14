$ErrorActionPreference = 'Stop'
wsl -d Debian --exec bash -lc 'mkdir -p /home/wsl/PyOS; rsync -rt --exclude=.git --exclude=runtime/micropython --exclude=build --exclude=dist --exclude=runtime/ports/pyos/build /mnt/e/Code/PyOS/ /home/wsl/PyOS/'
if ($LASTEXITCODE -ne 0) { throw 'Source sync failed' }

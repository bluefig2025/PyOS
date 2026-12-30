# Create a regular 80 MiB FAT32 guest volume. Never open an existing image for writing.
$ErrorActionPreference = 'Stop'
$dir = [IO.Directory]::CreateDirectory([IO.Path]::Combine([Environment]::CurrentDirectory,'data'))
if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Use a regular data directory.' }
$path = [IO.Path]::Combine($dir.FullName,'home.img')
$stream = [IO.File]::Open($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try {
    $stream.SetLength(80MB)
    $fatWidth = 1261
    $first = 32 + 2*$fatWidth
    $config = "PYOS-DATA-1`nmount=/home`n"
    function Write-PyOSField([int]$Offset,$Value) {
        if ($Value -is [string]) { $bytes = [Text.Encoding]::ASCII.GetBytes($Value) }
        elseif ($Value -is [byte[]]) { $bytes = $Value }
        else { $bytes = [BitConverter]::GetBytes($Value) }
        $stream.Position = $Offset
        $stream.Write($bytes,0,$bytes.Length)
    }
    foreach ($b in @(0,3072)) {
        Write-PyOSField $b ([byte[]](235,88,144))
        Write-PyOSField ($b+3) 'PYOS    '
        Write-PyOSField ($b+11) ([byte[]](0,2,1,32,0,2))
        Write-PyOSField ($b+21) ([byte[]](248,0,0,63,0,255,0))
        Write-PyOSField ($b+32) 163840
        Write-PyOSField ($b+36) $fatWidth
        Write-PyOSField ($b+44) 2
        Write-PyOSField ($b+48) ([byte[]](1,0,6,0))
        Write-PyOSField ($b+64) ([byte[]](128,0,41,80,89,79,83))
        Write-PyOSField ($b+71) 'PYOSDATA   FAT32   '
        Write-PyOSField ($b+510) ([byte[]](85,170))
        Write-PyOSField ($b+512) 'RRaA'
        Write-PyOSField ($b+996) 'rrAa'
        Write-PyOSField ($b+1000) (163840-$first-3)
        Write-PyOSField ($b+1004) 5
        Write-PyOSField ($b+1022) ([byte[]](85,170))
    }
    foreach ($b in @(32,(32+$fatWidth))) {
        Write-PyOSField ($b*512) 0x0ffffff8
        foreach ($i in 1..4) { Write-PyOSField ($b*512+4*$i) 0x0fffffff }
    }
    $root = $first*512
    Write-PyOSField $root 'PYOSDATA   '
    Write-PyOSField ($root+11) ([byte[]](8))
    Write-PyOSField ($root+32) 'USER       '
    Write-PyOSField ($root+43) ([byte[]](16,8))
    Write-PyOSField ($root+58) ([int16]3)
    Write-PyOSField ($root+64) 'PYOS    CFG'
    Write-PyOSField ($root+75) ([byte[]](32))
    Write-PyOSField ($root+90) ([int16]4)
    Write-PyOSField ($root+92) $config.Length
    Write-PyOSField ($root+512) '.          '
    Write-PyOSField ($root+523) ([byte[]](16))
    Write-PyOSField ($root+538) ([int16]3)
    Write-PyOSField ($root+544) '..         '
    Write-PyOSField ($root+555) ([byte[]](16))
    Write-PyOSField ($root+1024) $config
} finally { $stream.Dispose() }

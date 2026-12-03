# Starts the Sage screen helper at login (hidden, no console window). Run once in PowerShell from this folder.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $here 'sage-screen.conf'))) {
    Copy-Item (Join-Path $here 'sage-screen.conf.example') (Join-Path $here 'sage-screen.conf')
    Write-Host "Created sage-screen.conf. Fill in 'server' and 'token', then run this script again."
    exit 0
}
$pythonw = (Get-Command pythonw.exe -ErrorAction Stop).Source
$shortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'Sage screen.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
$link.TargetPath = $pythonw
$link.Arguments = '"' + (Join-Path $here 'sage_screen.py') + '"'
$link.WorkingDirectory = $here
$link.Save()
Start-Process $pythonw -ArgumentList ('"' + (Join-Path $here 'sage_screen.py') + '"') -WorkingDirectory $here
Write-Host "Installed. The helper starts at login and is running now. Log: $here\sage-screen.log"

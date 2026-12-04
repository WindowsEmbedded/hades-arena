const { spawn } = require('node:child_process');
const fs = require('node:fs');
const fsp = fs.promises;
const path = require('node:path');

async function launchCommand(command, args = []) {
  const child = spawn(command, args, {
    detached: true,
    stdio: 'ignore',
    env: process.env,
  });
  await new Promise((resolve, reject) => {
    child.once('spawn', resolve);
    child.once('error', reject);
  });
  child.unref();
}

async function launchWindowsPortable(downloadedFile, processId) {
  const currentExecutable = process.env.PORTABLE_EXECUTABLE_FILE;
  if (!currentExecutable || !fs.existsSync(currentExecutable)) {
    await launchCommand(downloadedFile);
    return;
  }

  const encode = (value) => Buffer.from(value, 'utf8').toString('base64');
  const source = encode(downloadedFile);
  const target = encode(currentExecutable);
  const scriptPath = path.join(path.dirname(downloadedFile), 'apply-update.ps1');
  const script = `$ErrorActionPreference = 'SilentlyContinue'
$source = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${source}'))
$target = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${target}'))
while (Get-Process -Id ${processId} -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 500 }
Start-Sleep -Milliseconds 750
$copied = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
  try {
    Copy-Item -LiteralPath $source -Destination $target -Force -ErrorAction Stop
    $copied = $true
    break
  } catch {
    Start-Sleep -Milliseconds 500
  }
}
if ($copied) {
  Start-Process -FilePath $target
  Remove-Item -LiteralPath $source -Force
} else {
  Start-Process -FilePath $source
}
Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force
`;
  await fsp.writeFile(scriptPath, script, 'utf8');
  await launchCommand('powershell.exe', [
    '-NoProfile',
    '-ExecutionPolicy', 'Bypass',
    '-WindowStyle', 'Hidden',
    '-File', scriptPath,
  ]);
}

module.exports = { launchWindowsPortable };

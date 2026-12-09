$ErrorActionPreference='SilentlyContinue'
$host.UI.RawUI.WindowTitle = 'WOR GM 图标卡顿修复 - 安装'
Write-Host '============================================'
Write-Host '  WOR GM 控制台 图标卡顿修复  安装程序'
Write-Host '============================================'
Write-Host ''

function Test-Root([string]$p){
  if(-not $p){ return $false }
  if(-not (Test-Path -LiteralPath $p)){ return $false }
  return ((Test-Path (Join-Path $p 'Watcher of Realms.exe')) -and (Test-Path (Join-Path $p 'WOR_Offline')))
}

# ---- 1) 定位游戏安装目录 ----
$root = $null
$uiLog = Join-Path $env:TEMP 'wor_launcher_ui.log'
$cands = @($PSScriptRoot, (Split-Path -Parent $PSScriptRoot))
foreach($dr in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object { $_.Used -ne $null })){
  $cands += (Join-Path $dr.Root 'WOR')
}
foreach($c in $cands){ if(Test-Root $c){ $root = (Resolve-Path $c).Path; break } }

if(-not $root){
  $proc = Get-Process -Name 'Watcher of Realms' -ErrorAction SilentlyContinue | Select-Object -First 1
  if($proc -and $proc.Path){
    $d = Split-Path -Parent $proc.Path
    if(Test-Root $d){ $root = $d }
  }
}

if(-not $root -and (Test-Path $uiLog)){
  $hit = Select-String -Path $uiLog -Pattern '([A-Za-z]:.*?)\saves\save\.json' | Select-Object -Last 1
  if($hit -and $hit.Matches.Count -gt 0){
    $d = $hit.Matches[0].Groups[1].Value.TrimEnd('\')
    if(Test-Root $d){ $root = $d }
  }
}

if(-not $root){
  foreach($dr in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue | Where-Object { $_.Used -ne $null })){
    $hits = Get-ChildItem -LiteralPath $dr.Root -Filter 'Watcher of Realms.exe' -Recurse -Depth 2 -File -ErrorAction SilentlyContinue | Select-Object -First 5
    foreach($h in $hits){
      $d = Split-Path -Parent $h.FullName
      if(Test-Root $d){ $root = $d; break }
    }
    if($root){ break }
  }
}

if(-not $root){
  Write-Host '[X] 没找到游戏安装目录。'
  Write-Host ''
  Write-Host '    游戏目录里要有 Watcher of Realms.exe 和 WOR_Offline 文件夹。'
  Write-Host '    请把本补丁包解压到那个目录里，再双击 安装.cmd。'
  Write-Host ''
  Read-Host '按回车退出'
  exit 1
}

Write-Host ('游戏目录: ' + $root)
Write-Host ''

# ---- 2) 关掉这个目录里正在跑的游戏 ----
#   只关 exe 路径在本目录下的进程：机器上若在别处还装了 WOR，不能顺手杀掉。
$basePath = (Resolve-Path -LiteralPath $root).Path
$killed = 0
foreach($name in 'Watcher of Realms','WORServer'){
  foreach($p in (Get-Process -Name $name -ErrorAction SilentlyContinue)){
    $pp = $null
    try { $pp = $p.Path } catch { $pp = $null }
    if($pp -and $pp.StartsWith($basePath, [StringComparison]::OrdinalIgnoreCase)){
      Write-Host ('[!] 关闭 ' + $name + ' (pid ' + $p.Id + ')')
      try { $p.CloseMainWindow() | Out-Null } catch {}
      Start-Sleep -Milliseconds 800
      try { if(-not $p.HasExited){ $p.Kill() } } catch {}
      $killed++
    }
  }
}
if($killed -gt 0){
  Start-Sleep -Seconds 2
  Write-Host '    已关闭，继续安装。'
  Write-Host ''
}

# ---- 3) 备份 + 覆盖 ----
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$bak = Join-Path $root ('_docs\bak_gmfix_' + $stamp)
New-Item -ItemType Directory -Force -Path $bak | Out-Null

$map = @(
  @('_gm\gm_service.py',         'gm_service.py'),
  @('_gm\gm_icons.py',           'gm_icons.py'),
  @('_gm\gm_web\app.js',        'app.js'),
  @('_tools\gm_icon_prewarm.py', 'gm_icon_prewarm.py')
)

$fail = 0
foreach($m in $map){
  $rel = $m[0]; $flat = $m[1]
  $src = Join-Path $PSScriptRoot $rel
  $dst = Join-Path $root $rel
  if(-not (Test-Path -LiteralPath $src)){ Write-Host ('[X] 补丁包缺文件: ' + $rel); $fail++; continue }
  if(Test-Path -LiteralPath $dst){ Copy-Item $dst (Join-Path $bak $flat) -Force }
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
  Copy-Item $src $dst -Force
  if((Test-Path -LiteralPath $dst) -and ((Get-FileHash $dst).Hash -eq (Get-FileHash $src).Hash)){
    Write-Host ('[OK] ' + $rel)
  } else {
    Write-Host ('[X] ' + $rel + ' 写入失败（文件被占用？请彻底退出游戏后重跑）')
    $fail++
  }
}

$archSrc = Join-Path $PSScriptRoot '_portable\python\Lib\site-packages\archspec'
$archDst = Join-Path $root '_portable\python\Lib\site-packages\archspec'
if(Test-Path -LiteralPath $archSrc){
  if(Test-Path -LiteralPath $archDst){
    Copy-Item $archDst (Join-Path $bak 'archspec') -Recurse -Force
    Remove-Item $archDst -Recurse -Force
  }
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $archDst) | Out-Null
  Copy-Item $archSrc $archDst -Recurse -Force
  Write-Host '[OK] archspec 依赖（图标抽取必需）'
} else {
  Write-Host '[X] 补丁包缺 archspec 目录'
  $fail++
}

Write-Host ''
Write-Host ('备份在: ' + $bak)
Write-Host ''

# ---- 4) 自检依赖 ----
#   路径用环境变量传给 Python：Windows 路径的反斜杠拼进双引号字符串会被
#   PowerShell 吃掉，实测会把写出的 .py 截断在 r" 处。
#   再加 90 秒硬超时：客户机上任何卡死都不该把安装窗口焊住。
$py = Join-Path $root '_portable\python\python.exe'
if(Test-Path $py){
  Write-Host '正在自检依赖（约 10 秒）...'
  $chk = Join-Path $env:TEMP ('wor_gmfix_check_' + $stamp + '.py')
  $oF = Join-Path $env:TEMP ('wor_gmfix_o_' + $stamp + '.txt')
  $eF = Join-Path $env:TEMP ('wor_gmfix_e_' + $stamp + '.txt')
  $gmPath = Join-Path $root '_gm'
  $pyLines = @(
    'import os, sys',
    'sys.path.insert(0, os.environ["WOR_GM_DIR"])',
    'import archspec; print("archspec OK")',
    'import astc_encoder; print("astc_encoder OK")',
    'import gm_icons; print("gm_icons OK")',
    'print("ALL DEPS OK")'
  )
  [System.IO.File]::WriteAllLines($chk, $pyLines, (New-Object System.Text.UTF8Encoding($false)))

  $oldEnv = $env:WOR_GM_DIR
  $env:WOR_GM_DIR = $gmPath
  $proc = Start-Process -FilePath $py -ArgumentList ('"' + $chk + '"') -NoNewWindow -PassThru -RedirectStandardOutput $oF -RedirectStandardError $eF
  if($null -eq $oldEnv){ Remove-Item Env:\WOR_GM_DIR -ErrorAction SilentlyContinue } else { $env:WOR_GM_DIR = $oldEnv }

  $exited = $proc.WaitForExit(90000)
  if(-not $exited){
    try { $proc.Kill() } catch {}
    Write-Host '[!] 自检超时（90 秒），已跳过。不影响游戏启动。'
  } else {
    $o = Get-Content $oF -Raw -ErrorAction SilentlyContinue
    $e = Get-Content $eF -Raw -ErrorAction SilentlyContinue
    if($o){ Write-Host $o.Trim() }
    # 判据用输出标记，不认 ExitCode：Start-Process 的退出码在 WaitForExit 后
    # 拿到的可能是 -1/null（实测日志全绿却也走失败分支）。
    if($o -and ($o -like '*ALL DEPS OK*')){
      Write-Host ''
      Write-Host '[OK] 依赖自检通过'
    } else {
      if($e){ Write-Host $e.Trim() }
      Write-Host ''
      Write-Host '[!] 自检没通过，请把上面的报错发回给管理员'
      $fail++
    }
  }
  Remove-Item $chk,$oF,$eF -Force -ErrorAction SilentlyContinue
} else {
  Write-Host '[!] 没找到 _portable\python\python.exe，跳过自检'
}

Write-Host ''
if($fail -eq 0){
  Write-Host '============================================'
  Write-Host '  修复已装上，现在正常启动游戏即可。'
  Write-Host ''
  Write-Host '  第一次打开 GM 控制台时会在后台补图标缓存，约 1 分钟。'
  Write-Host '  这期间面板能正常用，个别图标先显示灰框，补完刷新即真图。'
  Write-Host '============================================'
} else {
  Write-Host '============================================'
  Write-Host ('  有 ' + $fail + ' 项没装上，请把本窗口截图发回给管理员')
  Write-Host ('  备份在: ' + $bak)
  Write-Host '============================================'
}
Write-Host ''
Read-Host '按回车退出'

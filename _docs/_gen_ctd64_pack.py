# -*- coding: utf-8 -*-
import os, zipfile, io, json, hashlib, time
ROOT = r'D:\Yx\WOR'
OUT = os.path.join(ROOT, '卡64修复包_20261207.zip')
STAMP = (2026,12,7,18,0,0)

# 改动文件：工作区 -> 包内修复文件目录
FILES = [
    '_tools/stage366.py',
    '_tools/wor_migrated.py',
    '_tools/ctd_safe_patch.lua',
    '_tools/ctd_early_guard.js',
]

# 安装脚本：覆盖 4 个文件 + 内联重算 dlc-delivery.json 中被改文件的哈希
PS1 = r'''# WOR 卡64%修复安装脚本
# 用法：把本目录所有文件解压到游戏根目录（能看到 Watcher of Realms.exe 那层），
#       双击 应用卡64修复.cmd
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Write-Host "安装目录：$root" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $root 'Watcher of Realms.exe'))) {
    Write-Host "[X] 这里不是游戏目录，找不到 Watcher of Realms.exe。" -ForegroundColor Red
    Write-Host "    请把本包所有文件解压到游戏根目录再运行。" -ForegroundColor Yellow
    exit 1
}
$busy = Get-Process -Name 'Watcher of Realms','WORServer' -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "[!] 游戏还在运行，先关掉它。" -ForegroundColor Yellow
    $busy | ForEach-Object { $_.CloseMainWindow() | Out-Null }
    Start-Sleep -Seconds 3
    $busy = Get-Process -Name 'Watcher of Realms','WORServer' -ErrorAction SilentlyContinue
    if ($busy) { Write-Host "[X] 进程没退出，请手动关掉后重试。" -ForegroundColor Red; exit 1 }
}

$files = @(
    '_tools\stage366.py',
    '_tools\wor_migrated.py',
    '_tools\ctd_safe_patch.lua',
    '_tools\ctd_early_guard.js'
)
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
foreach ($rel in $files) {
    $src = Join-Path $root (Join-Path '修复文件' $rel)
    $dst = Join-Path $root $rel
    if (-not (Test-Path $src)) { Write-Host "[X] 补丁缺文件：$rel" -ForegroundColor Red; exit 1 }
    New-Item -ItemType Directory -Force -Path (Split-Path $dst -Parent) | Out-Null
    if (Test-Path $dst) { Copy-Item $dst "$dst.bak-ctd64-$stamp" -Force }
    Copy-Item $src $dst -Force
    Write-Host "  [OK] $rel" -ForegroundColor Green
}

# 重算 dlc-delivery.json 里被改文件的 sha256（内联 Python，不依赖完整包资源）
$py = Join-Path $root '_portable\python\python.exe'
$marker = Join-Path $root 'dlc-delivery.json'
if ((Test-Path $py) -and (Test-Path $marker)) {
    Write-Host "重算 dlc-delivery.json ..." -ForegroundColor Cyan
    $code = @'
import json,hashlib,sys,os
root=os.getcwd(); m=os.path.join(root,'dlc-delivery.json')
d=json.load(open(m,encoding='utf-8')); f=d.get('files') or {}
targets=['_tools/stage366.py','_tools/wor_migrated.py','_tools/ctd_safe_patch.lua','_tools/ctd_early_guard.js']
for rel in targets:
    p=os.path.join(root,rel.replace('/',os.sep))
    if os.path.isfile(p):
        f[rel]=hashlib.sha256(open(p,'rb').read()).hexdigest()
d['files']=f
json.dump(d,open(m,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
print('restamped')
'@
    $tmp = Join-Path $root '_docs\_ctd_restamp_tmp.py'
    New-Item -ItemType Directory -Force -Path (Split-Path $tmp -Parent) | Out-Null
    [System.IO.File]::WriteAllText($tmp, $code, (New-Object System.Text.UTF8Encoding($false)))
    & $py $tmp
    if ($LASTEXITCODE -ne 0) { Write-Host "[X] dlc-delivery 重算失败" -ForegroundColor Red; exit 1 }
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
} else {
    Write-Host "[!] 没找到 python 或 dlc-delivery.json，请确认是完整游戏目录。" -ForegroundColor Yellow
}

# 清 pyc
foreach ($c in @('_tools\__pycache__')) {
    $p = Join-Path $root $c
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
}
Write-Host "完成：已更新 $($files.Count) 个文件。" -ForegroundColor Green
Write-Host "现在双击 一键启动.cmd 进游戏。原文件备份为 *.bak-ctd64-$stamp。" -ForegroundColor Green
'''

CMD = '@echo off\r\nchcp 65001 >nul\r\ntitle WOR 64%% Fix\r\ncd /d "%~dp0"\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0apply_ctd64_fix.ps1"\r\npause\r\n'

README = """Watcher of Realms 卡64%修复包 20261207
================================================
【症状】卡在「正在为您构建泰亚魔幻大陆 64%」进不去。

【原因】客户 dump 里两次 Lua traceback 指向同一处：
  main.lua:108 -> UIStatic.ShowUI:380 -> mtCTDData
  -> CTDData.ctor:38 -> SetMatchState:331 -> 0xC0000005
  协作房间(CTD)模块在离线私服没有对应协议，构造时打到 nil 直接崩进程。
  之前的 CTD 安全桩没有进到客户包 / 立桩太晚。

【这个包做了什么】
  1. 换上含 CTD 安全桩的最新 stage366.py（桩在补丁第一段）。
  2. 新增 ctd_safe_patch.lua（协作房间安全桩）。
  3. 新增 ctd_early_guard.js：游戏一启动就装桩，抢在 main.lua 之前，
     彻底不靠握手后投喂（这是本机好使、客户机反复卡的根因）。
  4. 换上配套 wor_migrated.py，在 spawn 阶段挂载早期桩。
  5. 自动重算 dlc-delivery.json 哈希，避免启动器校验失败。

【用法】
  1. 关掉游戏和 WORServer.exe。
  2. 把本包【全部文件】解压到游戏根目录（能看到 Watcher of Realms.exe 那层）。
  3. 双击 应用卡64修复.cmd，等提示完成。
  4. 双击 一键启动.cmd 进游戏。
  5. 如果还是卡，双击 收日志.cmd，把 _docs\\bugreport_*.zip 发回。

【回滚】原文件备份为 *.bak-ctd64-时间戳，覆盖回去即可。
"""

with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as z:
    for rel in FILES:
        p = os.path.join(ROOT, rel)
        zi = zipfile.ZipInfo.from_file(p, '修复文件/' + rel.replace('/', '\\'))
        zi.compress_type = zipfile.ZIP_DEFLATED; zi.date_time = STAMP
        z.writestr(zi, open(p, 'rb').read())
    # ps1 UTF-8 BOM
    zi = zipfile.ZipInfo('apply_ctd64_fix.ps1'); zi.compress_type = zipfile.ZIP_DEFLATED; zi.date_time = STAMP
    z.writestr(zi, b'\xef\xbb\xbf' + PS1.replace('\n','\r\n').encode('utf-8'))
    zi = zipfile.ZipInfo('应用卡64修复.cmd'); zi.compress_type = zipfile.ZIP_DEFLATED; zi.date_time = STAMP
    z.writestr(zi, CMD.encode('ascii'))
    zi = zipfile.ZipInfo('看我.txt'); zi.compress_type = zipfile.ZIP_DEFLATED; zi.date_time = STAMP
    z.writestr(zi, b'\xef\xbb\xbf' + README.replace('\n','\r\n').encode('utf-8'))

with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    names = z.namelist()
print('OUT:', OUT, os.path.getsize(OUT), 'bytes')
print('testzip:', bad or 'OK')
for n in names: print('  ', n)

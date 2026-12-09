# -*- coding: utf-8 -*-
"""首次安装：把客户端要连的域名全部指向本机，并禁掉统计上报。

只改 hosts（可回滚，自动备份）；不需要网络。
用法：右键盘「以管理员身份运行」本脚本，或由 首次安装.cmd 调起。
"""
import io
import os
import subprocess
import sys

# 客户端真正会连的域名（顺序即 netfix.REQUIRED 的完整回落链）
GAME = {
    'login.ztdheros.com': '127.0.0.1',
    'report.ztdheros.com': '127.0.0.1',
    'report.zgame-ap.moontontech.com': '127.0.0.1',
    'wor-us.games.skystone.games': '127.0.0.1',
    'wor-us-sandbox.games.skystone.games': '127.0.0.1',
    'compliance-vn.games.skystone.games': '127.0.0.1',
    'compliance-vn-backup.games.skystone.games': '127.0.0.1',
    'compliance-vn-sandbox.games.skystone.games': '127.0.0.1',
    'track-us.mproject.skystone.games': '127.0.0.1',
    'track.mproject.skystone.games': '127.0.0.1',
    'mproject.skystone.games': '127.0.0.1',
    'gsdk-va.bytegsdk.com': '127.0.0.1',
    'gsdk.bytegsdk.com': '127.0.0.1',
}
# 统计/归因上报：指到 0.0.0.0 直接失败，不外发
BLOCK = ['s2s.adjust.com', 'app.adjust.com', 'adjust.com', 'adjust.world',
         'ulink.adjust.com', 's2s.adjust.cn']


def hosts_path():
    root = os.environ.get('SystemRoot') or r'C:\Windows'
    return os.path.join(root, 'System32', 'drivers', 'etc', 'hosts')


def main():
    path = hosts_path()
    if not os.path.isfile(path):
        print('[失败] 找不到 hosts：%s' % path)
        return 1
    backup = path + '.wor_offline.bak'
    if not os.path.isfile(backup):
        io.open(backup, 'wb').write(io.open(path, 'rb').read())
        print('[备份] %s' % backup)

    text = io.open(path, 'rb').read().decode('utf-8-sig', 'replace')
    have = {}
    for line in text.splitlines():
        s = line.split('#', 1)[0].strip()
        if not s:
            continue
        parts = s.split()
        if len(parts) >= 2:
            have[parts[1].lower()] = parts[0]

    need = []
    for dom, ip in GAME.items():
        if have.get(dom) != ip:
            need.append('%s %s' % (ip, dom))
    for dom in BLOCK:
        if have.get(dom) != '0.0.0.0':
            need.append('0.0.0.0 %s' % dom)

    if not need:
        print('[跳过] hosts 已经是离线配置')
    else:
        block = ('\r\n# ==== WOR 单机离线：域名重定向（本文件由首次安装脚本追加）====\r\n'
                 + '\r\n'.join(need) + '\r\n')
        try:
            io.open(path, 'a', encoding='utf-8', newline='').write(block)
        except PermissionError:
            print('[失败] 无权写 hosts，请用管理员身份运行')
            return 2
        print('[写入] %d 条' % len(need))
        for n in need:
            print('        ' + n)

    subprocess.run(['ipconfig', '/flushdns'], capture_output=True)
    print('[完成] DNS 缓存已刷新')
    return 0


if __name__ == '__main__':
    sys.exit(main())

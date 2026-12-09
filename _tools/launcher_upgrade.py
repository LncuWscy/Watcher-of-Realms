"""单机模式：不使用远端更新通道，保留入口符号供启动链调用。"""


def upgrade_from_channel(root):
    # 纯离线：本包内容即最终版本，不做任何远端比对
    return None


def restore_baseline(root):
    return None


def refresh_session(root):
    return None

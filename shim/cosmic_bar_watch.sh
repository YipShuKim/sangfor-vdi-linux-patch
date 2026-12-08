#!/bin/bash
# 2026-12-08  Pop!_OS / COSMIC
# 由 ~/.config/autostart/vdi-bar-no-shape.desktop 在图形登录时启动。
# 常驻轮询，发现深信服顶部控制栏 vdi_bar 的 XShape 遮罩就清除，
# 让 COSMIC/Xwayland 按 32 位 alpha 合成，避免底部透明区变成黑带。
#
# 守护循环：Python 内部已忽略窗口销毁导致的 X BadWindow；若仍因其它原因
# 退出，这里 2 秒后重启，避免 systemd autostart 单元变成 failed 后整个
# 登录期间都没人清 shape。flock 防止 apply 与 autostart 同时启两个实例。
set -u

SELF_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

if [ -z "${DISPLAY:-}" ]; then
    for sock in /tmp/.X11-unix/X*; do
        [ -e "$sock" ] && export DISPLAY=":${sock##*/X}"
    done
fi
export DISPLAY="${DISPLAY:-:1}"

if command -v flock >/dev/null 2>&1; then
    lock="${XDG_RUNTIME_DIR:-/tmp}/sangfor-vdi-bar-${UID}.lock"
    if exec 9>"$lock" 2>/dev/null; then
        flock -n 9 || exit 0
    fi
fi

while true; do
    python3 -u "$SELF_DIR/cosmic_bar_noshape.py"
    rc=$?
    echo "vdi_bar watcher exited rc=$rc; restarting in 2s" >&2
    sleep 2
done
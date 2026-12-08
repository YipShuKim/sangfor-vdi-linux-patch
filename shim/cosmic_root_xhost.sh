#!/bin/bash
# 2026-12-08  Pop!_OS / Xwayland
#
# vdi_session / rapp_session 是 setuid root 程序；Xwayland 每次图形登录都会
# 重置访问控制，只放行当前本地用户，导致 root 身份连 X 被拒：
#   Authorization required, but no authorization protocol specified
# 打开云桌面时表现为“检测到客户端组件连接超时”。
#
# 本脚本在图形登录后补上 root 的 X 访问（最多重试 30 秒）。
set -u

if [ -z "${DISPLAY:-}" ]; then
    for sock in /tmp/.X11-unix/X*; do
        [ -e "$sock" ] && export DISPLAY=":${sock##*/X}"
    done
fi
export DISPLAY="${DISPLAY:-:1}"

for _ in $(seq 1 30); do
    if xhost +SI:localuser:root >/dev/null 2>&1; then
        exit 0
    fi
    sleep 1
done
exit 1
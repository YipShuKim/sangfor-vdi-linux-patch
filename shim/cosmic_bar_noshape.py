#!/usr/bin/env python3
# 2026-12-08  Pop!_OS / COSMIC / Xwayland
#
# 问题：深信服会话顶部控制栏 vdi_bar 是 depth-32 (ARGB) 的 override-redirect
# 窗口，Qt4 又给它设了 XShape 遮罩。COSMIC/Xwayland 在窗口带 shape 时按不透明
# 表面合成，导致底部透明区域被画成一条黑带（贴图错误）。去掉 XShape 后
# 合成器改用逐像素 alpha，圆角与透明都恢复正常，且应用不会重新加回 shape。
#
# 本脚本轮询 X 窗口树，找到 WM_CLASS 为 vdi_bar.real 的窗口，若带 bounding
# shape 就清除。常驻开销极小（2 秒一次窗口树遍历）。
#
# --check：只检查并打印，不修改；有带 shape 的窗口时返回 1，供 verify 使用。
import ctypes
import sys
import time

x11 = ctypes.CDLL("libX11.so.6")
xext = ctypes.CDLL("libXext.so.6")

# 会话切换/窗口销毁时，Xlib 默认会因 BadWindow 直接退出；安装忽略处理器，
# 让轮询继续，下一轮窗口树里自然就没有旧窗口了。
XErrorHandler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def ignore_x_error(display, event):
    print("ignored X error (window disappeared?)", flush=True)
    return 0


_error_handler = XErrorHandler(ignore_x_error)

x11.XOpenDisplay.restype = ctypes.c_void_p
x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
x11.XDefaultRootWindow.restype = ctypes.c_ulong
x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
x11.XQueryTree.restype = ctypes.c_int
x11.XQueryTree.argtypes = [
    ctypes.c_void_p, ctypes.c_ulong,
    ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
    ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)), ctypes.POINTER(ctypes.c_uint),
]
x11.XFree.restype = ctypes.c_int
x11.XFree.argtypes = [ctypes.c_void_p]
x11.XFlush.restype = ctypes.c_int
x11.XFlush.argtypes = [ctypes.c_void_p]
x11.XSetErrorHandler.restype = ctypes.c_void_p
x11.XSetErrorHandler.argtypes = [XErrorHandler]


class XClassHint(ctypes.Structure):
    # 必须保存原始指针：若用 c_char_p，读取字段会得到 Python bytes，
    # 之后 XFree 会把 Python 缓冲区当成 X 内存释放（glibc: free(): invalid size）。
    _fields_ = [("res_name", ctypes.c_void_p),
                ("res_class", ctypes.c_void_p)]


x11.XGetClassHint.restype = ctypes.c_int
x11.XGetClassHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong,
                              ctypes.POINTER(XClassHint)]

xext.XShapeQueryExtents.restype = ctypes.c_int
xext.XShapeQueryExtents.argtypes = [
    ctypes.c_void_p, ctypes.c_ulong,
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint),
    ctypes.POINTER(ctypes.c_uint),
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint),
    ctypes.POINTER(ctypes.c_uint),
]
xext.XShapeCombineMask.restype = None
xext.XShapeCombineMask.argtypes = [
    ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_ulong, ctypes.c_int,
]

SHAPE_BOUNDING = 0
SHAPE_SET = 0
INTERVAL = 2.0


def collect_windows(display, win, out):
    root = ctypes.c_ulong()
    parent = ctypes.c_ulong()
    children = ctypes.POINTER(ctypes.c_ulong)()
    count = ctypes.c_uint()
    if not x11.XQueryTree(display, win, ctypes.byref(root),
                          ctypes.byref(parent), ctypes.byref(children),
                          ctypes.byref(count)):
        return
    try:
        for i in range(count.value):
            child = children[i]
            out.append(child)
            collect_windows(display, child, out)
    finally:
        if children:
            x11.XFree(children)


def is_vdi_bar(display, win):
    hint = XClassHint()
    if not x11.XGetClassHint(display, win, ctypes.byref(hint)):
        return False
    try:
        name = (ctypes.cast(hint.res_name, ctypes.c_char_p).value
                if hint.res_name else b"")
        cls = (ctypes.cast(hint.res_class, ctypes.c_char_p).value
               if hint.res_class else b"")
        return (b"vdi_bar" in name) or (b"Vdi_bar" in cls)
    finally:
        if hint.res_name:
            x11.XFree(hint.res_name)
        if hint.res_class:
            x11.XFree(hint.res_class)


def has_bounding_shape(display, win):
    shaped = ctypes.c_int()
    xb = ctypes.c_int()
    yb = ctypes.c_int()
    wb = ctypes.c_uint()
    hb = ctypes.c_uint()
    clip = ctypes.c_int()
    xc = ctypes.c_int()
    yc = ctypes.c_int()
    wc = ctypes.c_uint()
    hc = ctypes.c_uint()
    ok = xext.XShapeQueryExtents(
        display, win,
        ctypes.byref(shaped), ctypes.byref(xb), ctypes.byref(yb),
        ctypes.byref(wb), ctypes.byref(hb),
        ctypes.byref(clip), ctypes.byref(xc), ctypes.byref(yc),
        ctypes.byref(wc), ctypes.byref(hc),
    )
    return bool(ok and shaped.value)


def strip_shape(display, win):
    if not has_bounding_shape(display, win):
        return False
    xext.XShapeCombineMask(display, win, SHAPE_BOUNDING, 0, 0, 0, SHAPE_SET)
    print("stripped bounding shape from 0x%x" % win, flush=True)
    return True


def vdi_bar_windows(display, root):
    wins = []
    collect_windows(display, root, wins)
    return [w for w in wins if is_vdi_bar(display, w)]


def main():
    check_only = "--check" in sys.argv[1:]
    display = x11.XOpenDisplay(None)
    if not display:
        print("cannot open X display", file=sys.stderr)
        return 2
    x11.XSetErrorHandler(_error_handler)
    root = x11.XDefaultRootWindow(display)

    if check_only:
        shaped = 0
        bars = 0
        for win in vdi_bar_windows(display, root):
            bars += 1
            if has_bounding_shape(display, win):
                print("vdi_bar 0x%x is shaped" % win, flush=True)
                shaped += 1
        x11.XFlush(display)
        print("vdi_bar windows: %d, shaped: %d" % (bars, shaped), flush=True)
        return 1 if shaped else 0

    print("watching vdi_bar windows on $DISPLAY", flush=True)
    while True:
        for win in vdi_bar_windows(display, root):
            try:
                strip_shape(display, win)
            except Exception as exc:  # 单个窗口异常不拖垮整个监听
                print("window 0x%x skipped: %s" % (win, exc), flush=True)
        x11.XFlush(display)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
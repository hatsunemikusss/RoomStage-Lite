"""SyncWave entry point."""

from __future__ import annotations

import argparse

from syncwave.desktop.app import run_desktop_app


def main() -> None:
    parser = argparse.ArgumentParser(description="SyncWave 多设备声学同步与实时网络校验软件")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="以系统默认浏览器打开控制台（不启动 PyWebView 窗口）",
    )
    args = parser.parse_args()
    run_desktop_app(browser_only=args.browser)


if __name__ == "__main__":
    main()

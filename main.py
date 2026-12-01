"""RoomStage Lite (全屋声场青春版) entry point."""

from __future__ import annotations

import argparse
import multiprocessing

from roomstage.desktop.app import run_desktop_app


def main() -> None:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description="RoomStage Lite（全屋声场青春版）— 多设备声学同步与空间声场")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="以系统默认浏览器打开控制台（不启动 PyWebView 窗口）",
    )
    args = parser.parse_args()
    run_desktop_app(browser_only=args.browser)


if __name__ == "__main__":
    main()

"""CLI for the same manual login and profile verification used by the desktop app."""

import argparse
from getpass import getpass

from cli import run_cli, show_batches
from login import (
    capture_login,
    collect_token_candidates,
    extract_student_code_from_page,
    login_browser,
)


def main():
    argparse.ArgumentParser(description="手动登录并验证教务系统会话").parse_args()
    with login_browser() as driver:
        input("请在 Chrome 手动登录并进入选课系统，完成后按回车。")
        code = extract_student_code_from_page(driver) or input("请输入十位学号：").strip()
        token = "" if collect_token_candidates(driver) else getpass("无法自动识别，请输入选课系统 token：")
        profile = capture_login(driver, code, token)
    print("登录已验证，已保存学生资料和会话。")
    show_batches(profile)


if __name__ == "__main__":
    run_cli(main)

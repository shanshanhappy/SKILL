# -*- coding: utf-8 -*-
"""一键入口：依次生成「渠道维度」和「系列维度」两份三源对数报告。
用法：python scripts/run.py [config.json 路径]
换文件时只需改 config.json（路径/品牌/文件名/期间/状态段），无需改代码。"""
import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
cfg = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "config.json")


def run(script, *args):
    print("\n" + "=" * 60)
    print("RUN", script, " ".join(args))
    print("=" * 60)
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                       cwd=HERE)
    if r.returncode != 0:
        raise SystemExit(f"FAILED: {script} (exit {r.returncode})")


def main():
    # 系列维度：先提取数据，再生成报告
    run("extract_series.py", cfg)
    run("recon_series.py", cfg)
    # 渠道维度：自提取预算 + 生成报告（一步）
    run("recon_channel.py", cfg)
    print("\nALL DONE. 两份报告已写入 config.json 的 output 路径。")


if __name__ == "__main__":
    main()

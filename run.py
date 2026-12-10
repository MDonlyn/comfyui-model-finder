#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
快速启动脚本 - 双击运行或在命令行用 python run.py
"""

import sys
import os

# 确保项目目录在路径中
project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from gui import main

if __name__ == '__main__':
    main()

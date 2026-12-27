#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引擎封装层 —— 把三方库的具体调用细节关在这里。"""

import sys

# ⚠️ 禁止写 .pyc —— 必须在导入子模块之前设置。
#    .pyc 里存着编译时的源码绝对路径, 进了 Skill 本体会嵌入本机路径。
#    放这里是为了不依赖调用入口 —— 无论从 analyze.py 进, 还是被别人
#    直接 import engines 进, 都不会留下 .pyc 残骸。
sys.dont_write_bytecode = True

from engines import jdeps_engine, lizard_engine, pydeps_engine, radon_engine  # noqa: F401,E402

__all__ = ["lizard_engine", "radon_engine", "pydeps_engine", "jdeps_engine"]

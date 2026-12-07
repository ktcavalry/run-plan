# -*- coding: utf-8 -*-
"""彻底去掉所有 emoji：删 KIND_ICON 定义与相关说明。"""
import io, re

B = 'build.py'
b = io.open(B, encoding='utf-8').read()

# 删除 KIND_ICON 字典定义
b = re.sub(r"KIND_ICON = \{\n.*?\n\}\n\n", "", b, flags=re.S)

io.open(B, 'w', encoding='utf-8').write(b)
left = re.findall(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', b)
print('build.py 残留符号:', left if left else '无')

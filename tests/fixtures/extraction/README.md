**简体中文** · [English](README.en.md)

# 抽取校验样例

`valid-sysu.json` 根据公开文本 `data/samples/001_SYSU_1697/source.txt` 手工整理成契约格式，仅用于离线回归。它并非模型输出或新的真实记录，也不替换原有的 `expected.json` 标注。

`synthetic-unknown-source.txt` 与 `synthetic-unknown.json` 为虚构样例，用来检查信息缺失和段落边界。反例测试只修改临时副本，不会创建新的真实机会记录。

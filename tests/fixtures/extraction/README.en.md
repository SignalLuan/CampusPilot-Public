[简体中文](README.md) · **English**

# Extraction validator fixtures

`valid-sysu.json` is a manually assembled contract-format derivative of the public text in `data/samples/001_SYSU_1697/source.txt`, for offline validator regression only. It is not model output, a new real source record, or a replacement for the immutable `expected.json` annotation.

`synthetic-unknown-source.txt` and `synthetic-unknown.json` are deliberately synthetic fixtures. They test missing information and paragraph boundaries. They do not describe a real opportunity. Negative cases in the test script mutate temporary copies of these fixtures; no additional real records are fabricated.

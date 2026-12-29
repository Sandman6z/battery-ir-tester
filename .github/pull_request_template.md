## 变更说明
-

## 验证清单
- [ ] `uv run --no-dev python -m unittest discover -s tests -v` 通过
- [ ] 涉及测试流程或安全断载时，确认 `INP 0` 在 `finally` 中必执行、通电 ≤ 2.0 s
- [ ] 未提交本地日志、CSV、临时文件或 `.venv/`

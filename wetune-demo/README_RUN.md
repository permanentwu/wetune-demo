```markdown
WeTune - 复现实验与标定快速指南

1. 环境准备
- Python 3.8+
- 安装依赖:
  pip install -r requirements.txt

2. 启动后端（演示）
- 在项目根:
  python mock_backend_serve.py

3. 运行优化器样例（LP）
- 准备 users.json (格式见 API)
- 运行:
  python optimize_lp.py --users users.json --out candidates.json

4. 保存一次结果到 results/（供标定用）
- 使用前端提交或模拟调用 /save_result 把 optimize/simulate 结果写入 results/

5. 能耗标定
- python calibrate_energy.py --results_dir results --out energy_model.json

6. 统计分析
- python stats_analysis.py --results_dir results --model energy_model.json --out stats_report.json

7. 生成 Word 报告
- 将本说明书的 Markdown 用 pandoc 转为 docx 并插入图片:
  pandoc WeTune_Final.md -o WeTune_Final.docx --reference-doc=reference.docx
```
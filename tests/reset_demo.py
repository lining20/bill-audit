"""一键重置演示数据（S6）。

运行：PYTHONPATH=. .venv/bin/python tests/reset_demo.py --mode ready
  ready  全部重建，场景一已提交并评估（页面打开即可演示工作台，默认）
  fresh  全部重建，场景一保持草稿（供人工从「新建单据」开始演示）
  bare   不建场景一，供 demo_scenario1.py 从零回放
"""
import argparse

from demo_data import reset


def main() -> None:
    parser = argparse.ArgumentParser(description="重置财务风控演示数据")
    parser.add_argument("--mode", choices=["ready", "fresh", "bare"], default="ready")
    args = parser.parse_args()

    result = reset(args.mode)
    print(f"演示数据已重置（mode={result['mode']}）")
    print(f"  单据总数      : {result['documents']}")
    print(f"  场景一        : {result['scenario1']} "
          f"({result['scenario1_status']})" if result["scenario1"] else "  场景一        : 未创建（bare）")
    print(f"  场景二        : {result['scenario2']} (风险 {result['scenario2_risk']})")
    print("  配置库        : 费用标准 / 市场基准价 / 供应商名录已保留并补齐")


if __name__ == "__main__":
    main()

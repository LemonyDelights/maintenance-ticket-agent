"""Bounded command-line demo for the V4.2 integrated session."""
import argparse
import json

from agent42.integrated import IntegratedSession


def main():
    parser = argparse.ArgumentParser(description="V4.2 合成工单本地演示")
    parser.add_argument("action", choices=("chat", "demo", "ask"))
    parser.add_argument("text", nargs="?")
    args = parser.parse_args()

    if args.action == "demo":
        session = IntegratedSession()
        turns = [
            "2号泵启动后异响，出口压力下降，怀疑叶轮堵塞，尚未拆检。",
            "A线",
            "刚才说错了，正确设备是B线2号泵。",
            "现象更正为出口压力下降。",
        ]
        for text in turns:
            result = session.turn(text)
            print(json.dumps({"input": text, "draft": result["draft"],
                              "observations": result["observations"],
                              "invalidated_refs": result["invalidated_refs"],
                              "reference": result["reference"]}, ensure_ascii=False, indent=2))
        return

    if args.action == "chat":
        session = IntegratedSession()
        print("合成工单演示。输入 /new 重置会话，/quit 退出。资料仅供人工复核。")
        while True:
            try:
                text = input("> ").strip()
            except EOFError:
                break
            if text == "/quit":
                break
            if text == "/new":
                session = IntegratedSession()
                print("新会话已创建。")
                continue
            try:
                result = session.turn(text)
                print(json.dumps({"draft": result["draft"], "observations": result["observations"],
                                  "invalidated_refs": result["invalidated_refs"],
                                  "reference": result["reference"]}, ensure_ascii=False, indent=2))
            except ValueError as exc:
                print(f"输入错误：{exc}")
        return

    if not args.text:
        parser.error("ask 需要问题文本")
    print(json.dumps(IntegratedSession().ask(args.text), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

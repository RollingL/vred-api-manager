"""macOS launcher with native list dialogs, plus an interactive terminal fallback."""
import argparse
import json
import subprocess
import sys
import traceback
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import manager
from compare import versions, compare, write_atomic
from tools.online import validate_year

PICKER = '''
on run argv
    set dialogTitle to item 1 of argv
    set optionList to items 2 thru -1 of argv
    set firstOption to item 1 of optionList
    activate
    set choice to choose from list optionList with title "VRED API Manager" with prompt dialogTitle default items {firstOption} OK button name "继续" cancel button name "返回"
    if choice is false then return ""
    return item 1 of choice
end run
'''

YEAR_DIALOG = '''
activate
try
    set reply to display dialog "输入 VRED 年份（2021 起）" default answer "" buttons {"返回", "下载"} default button "下载" cancel button "返回" with title "VRED API Manager"
    return text returned of reply
on error number -128
    return ""
end try
'''


class Menu:
    def __init__(self, terminal):
        self.terminal = terminal or sys.platform != "darwin"

    def year(self):
        if not self.terminal:
            try:
                return subprocess.run(["/usr/bin/osascript","-e",YEAR_DIALOG],
                                      capture_output=True,text=True,check=True).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                self.terminal = True
        return input("请在终端输入四位年份 > ").strip()

    def choose(self, prompt, options):
        if not self.terminal:
            try:
                result = subprocess.run(["/usr/bin/osascript","-e",PICKER,prompt,*options],
                                        capture_output=True, text=True, check=True)
                answer = result.stdout.strip()
                if not answer:
                    return None
                return options.index(answer)
            except (OSError, ValueError, subprocess.SubprocessError):
                print("系统选择窗口不可用，改用终端菜单。")
                self.terminal = True
        print("\n" + prompt)
        for number, text in enumerate(options,1):
            print(f"  {number}  {text}")
        while True:
            choice = input("输入序号，回车返回 > ").strip()
            if choice in ("","0","q","Q"):
                return None
            if choice.isdecimal() and 1 <= int(choice) <= len(options):
                return int(choice)-1
            print("请选择菜单中的序号。")


def reveal(path):
    print("位置　" + str(path))
    if sys.platform == "darwin":
        args = [] if path.is_dir() else ["-R"]
        subprocess.run(["/usr/bin/open",*args,str(path)],check=False)


def choose_version(menu, title, entries):
    keys = list(reversed(entries))
    selected = menu.choose(title,keys)
    return keys[selected] if selected is not None else None


def run(root, menu):
    while True:
        names = versions(root)
        default = manager.config(root).get("target_version","latest")
        active = names[-1] if default=="latest" and names else default
        current = f"已收录 {len(names)} 份资料，默认 {active}" if names else "选择 VRED 年份开始下载"
        options = ["下载或更新 VRED 2027","下载或更新 VRED 2026","输入其他年度…","在 Finder 中打开资料库"]
        if names:
            options.extend(["设置默认开发版本","重建目录与离线包"])
        if len(names)>1:
            options.append("对比两个版本")
        options.append("退出")
        pick = menu.choose(current,options)
        if pick is None or pick==len(options)-1:
            return
        try:
            if pick<=2:
                year = ["2027","2026"][pick] if pick<2 else menu.year()
                if not year:
                    continue
                manager.online_update(root,validate_year(year),default)
                reveal(root)
            elif pick==3:
                reveal(root)
            elif pick==4:
                target = choose_version(menu,"选择 Codex 和 Claude Code 默认使用的版本",names+["latest"])
                if target:
                    cfg = manager.config(root)
                    cfg["target_version"] = target
                    manager.publish(root,target)
                    write_atomic(root/"config.json",json.dumps(cfg,ensure_ascii=False,indent=2)+"\n")
            elif pick==5:
                manager.publish(root,default)
                reveal(root/"INDEX.md")
            else:
                old = choose_version(menu,"选择起始版本",names)
                if old:
                    new = choose_version(menu,"选择目标版本",[v for v in names if v!=old])
                    if new:
                        compare(root,old,new)
                        reveal(root/"changes"/f"{old}_to_{new}.md")
        except Exception as exc:
            traceback.print_exc()
            print(f"\n操作失败　{exc}\n详情见 {root/'update.log'}")
            input("按回车返回菜单…")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal",action="store_true",help="use only the text menu")
    args = parser.parse_args()
    root = manager.ROOT
    root.mkdir(parents=True,exist_ok=True)
    with (root/"update.log").open("a",encoding="utf8") as log:
        tee = manager.Tee(log)
        with redirect_stdout(tee), redirect_stderr(tee):
            print("\nVRED API Manager  ·  "+datetime.now().isoformat(timespec="seconds"))
            print("本地资料库　"+str(root))
            try:
                run(root,Menu(args.terminal))
            except (KeyboardInterrupt,EOFError):
                print("\n已退出。未完成的下载可在 24 小时内继续。")


if __name__=="__main__":
    main()

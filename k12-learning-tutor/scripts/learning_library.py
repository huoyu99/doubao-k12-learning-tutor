#!/usr/bin/env python3
"""Local learning library for the K12 learning tutor skill.

Stores one JSON file per student plus human-readable Markdown views.
No network access. Student codes should be nicknames, not real names.
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

DEFAULT_ROOT = Path.cwd() / "k12-learning"
REVIEW_INTERVALS = [1, 3, 7, 15]


def student_dir(root: Path, code: str) -> Path:
    if code in {".", ".."} or not re.fullmatch(r"[^\s/\\]{1,40}", code):
        raise SystemExit("学生代号不能含空格和路径符号，1 到 40 位。不要用真实姓名。")
    return root / code


def load(root: Path, code: str) -> dict:
    path = student_dir(root, code) / "data.json"
    if not path.exists():
        raise SystemExit(f"还没有这个学生的档案：{code}。先运行 init。")
    return json.loads(path.read_text(encoding="utf-8"))


def save(root: Path, data: dict) -> Path:
    folder = student_dir(root, data["student"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "data.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    render(folder, data)
    return folder


def render(folder: Path, data: dict) -> None:
    profile = data["profile"]
    lines = [
        f"# {data['student']} 学习档案",
        "",
        f"- 年级：{profile.get('grade') or '未填写'}",
        f"- 科目：{'、'.join(profile.get('subjects') or []) or '未填写'}",
        f"- 教材版本：{profile.get('textbook') or '未填写'}",
        f"- 建档日期：{profile.get('created_at')}",
        "",
        "## 薄弱点（按记录统计）",
        "",
    ]
    weak = weak_points(data)
    if weak:
        for item in weak:
            lines.append(
                f"- {item['subject']} / {item['knowledge']}：错题 {item['wrong']} 道，"
                f"练习记录 {item['sessions']} 次，答对 {item['correct']} 次"
            )
    else:
        lines.append("- 记录还不够，先积累错题和练习记录再判断。")
    (folder / "profile.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = [f"# {data['student']} 错题本", ""]
    if not data["wrong_questions"]:
        lines.append("暂无错题。")
    for q in data["wrong_questions"]:
        lines += [
            f"## {q['id']} {q['subject']} / {q['knowledge']}",
            "",
            f"- 日期：{q['date']}",
            f"- 题目：{q['question']}",
            f"- 错因：{q['error_type']}",
            f"- 正确思路：{q['correct_idea']}",
            f"- 复习日期：{'、'.join(q['review_dates'])}",
            f"- 掌握状态：{q['status']}（连续答对 {q['streak']} 次）",
            "",
        ]
    (folder / "wrong-notebook.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines = [f"# {data['student']} 学习资料库", ""]
    if not data["materials"]:
        lines.append("暂无资料。")
    for m in data["materials"]:
        lines += [
            f"## {m['title']}",
            "",
            f"- 类型：{m['type']}",
            f"- 科目：{m['subject']}",
            f"- 章节或范围：{m.get('scope') or '未填写'}",
            f"- 来源：{m['source']}",
            f"- 知识点：{'、'.join(m.get('knowledge_points') or []) or '未提取'}",
            f"- 摘要：{m.get('summary') or '未填写'}",
            f"- 入库日期：{m['date']}",
            "",
        ]
    (folder / "materials.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def weak_points(data: dict) -> list[dict]:
    stats = {}
    for q in data["wrong_questions"]:
        if q["status"] == "已掌握":
            continue
        key = (q["subject"], q["knowledge"])
        stats.setdefault(key, {"subject": key[0], "knowledge": key[1], "wrong": 0, "sessions": 0, "correct": 0})
        stats[key]["wrong"] += 1
    for s in data["sessions"]:
        key = (s["subject"], s["knowledge"])
        stats.setdefault(key, {"subject": key[0], "knowledge": key[1], "wrong": 0, "sessions": 0, "correct": 0})
        stats[key]["sessions"] += 1
        if s["result"] == "correct":
            stats[key]["correct"] += 1
    ranked = [v for v in stats.values() if v["wrong"] > 0]
    ranked.sort(key=lambda v: (-v["wrong"], v["correct"], v["subject"], v["knowledge"]))
    return ranked


def cmd_init(args):
    folder = student_dir(args.root, args.student)
    if (folder / "data.json").exists() and not args.force:
        raise SystemExit("档案已存在。如确认重建，加 --force，原记录会被覆盖。")
    data = {
        "student": args.student,
        "profile": {
            "grade": args.grade,
            "subjects": [s.strip() for s in args.subjects.split(",") if s.strip()] if args.subjects else [],
            "textbook": args.textbook,
            "created_at": date.today().isoformat(),
        },
        "wrong_questions": [],
        "sessions": [],
        "materials": [],
    }
    save(args.root, data)
    print(f"已建档：{folder}")


def cmd_add_wrong(args):
    data = load(args.root, args.student)
    today = date.today()
    qid = f"W{len(data['wrong_questions']) + 1:04d}"
    data["wrong_questions"].append({
        "id": qid,
        "date": today.isoformat(),
        "subject": args.subject,
        "knowledge": args.knowledge,
        "question": args.question,
        "error_type": args.error_type,
        "correct_idea": args.correct_idea,
        "review_dates": [(today + timedelta(days=d)).isoformat() for d in REVIEW_INTERVALS],
        "next_review": (today + timedelta(days=REVIEW_INTERVALS[0])).isoformat(),
        "status": "待复习",
        "streak": 0,
    })
    folder = save(args.root, data)
    print(f"已加入错题本：{qid}，文件：{folder / 'wrong-notebook.md'}")


def cmd_review(args):
    data = load(args.root, args.student)
    for q in data["wrong_questions"]:
        if q["id"] == args.id:
            if args.result == "correct":
                q["streak"] += 1
                q["status"] = "已掌握" if q["streak"] >= 2 else "复习中"
                upcoming = [d for d in q["review_dates"] if d > date.today().isoformat()]
                q["next_review"] = upcoming[0] if upcoming else ""
            else:
                q["streak"] = 0
                q["status"] = "待复习"
                today = date.today()
                q["review_dates"] = [(today + timedelta(days=d)).isoformat() for d in REVIEW_INTERVALS]
                q["next_review"] = q["review_dates"][0]
            data["sessions"].append({
                "date": date.today().isoformat(),
                "subject": q["subject"],
                "knowledge": q["knowledge"],
                "result": args.result,
                "note": f"错题复习 {q['id']}",
            })
            save(args.root, data)
            print(f"{q['id']} 已记录：{args.result}，状态：{q['status']}，连续答对 {q['streak']} 次")
            return
    raise SystemExit(f"找不到错题：{args.id}")


def cmd_add_session(args):
    data = load(args.root, args.student)
    data["sessions"].append({
        "date": date.today().isoformat(),
        "subject": args.subject,
        "knowledge": args.knowledge,
        "result": args.result,
        "note": args.note or "",
    })
    save(args.root, data)
    print("已记录本次练习。")


def cmd_add_material(args):
    data = load(args.root, args.student)
    data["materials"].append({
        "date": date.today().isoformat(),
        "title": args.title,
        "type": args.type,
        "subject": args.subject,
        "scope": args.scope,
        "source": args.source,
        "knowledge_points": [s.strip() for s in args.knowledge_points.split(",") if s.strip()] if args.knowledge_points else [],
        "summary": args.summary,
    })
    folder = save(args.root, data)
    print(f"已入库：{args.title}，索引：{folder / 'materials.md'}")


def cmd_due(args):
    data = load(args.root, args.student)
    today = date.today().isoformat()
    due = [q for q in data["wrong_questions"] if q["status"] != "已掌握" and q.get("next_review") and q["next_review"] <= today]
    if not due:
        print("今天没有到期的错题复习。")
        return
    for q in due:
        print(f"{q['id']}\t{q['subject']}\t{q['knowledge']}\t{q['question']}")


def cmd_report(args):
    data = load(args.root, args.student)
    total_wrong = len(data["wrong_questions"])
    mastered = sum(1 for q in data["wrong_questions"] if q["status"] == "已掌握")
    sessions = data["sessions"]
    correct = sum(1 for s in sessions if s["result"] == "correct")
    error_types = Counter(q["error_type"] for q in data["wrong_questions"])
    print(f"学生：{data['student']}（{data['profile'].get('grade') or '年级未填写'}）")
    print(f"错题：共 {total_wrong} 道，已掌握 {mastered} 道，待巩固 {total_wrong - mastered} 道")
    print(f"练习记录：{len(sessions)} 次，答对 {correct} 次")
    print(f"资料库：{len(data['materials'])} 份")
    print("主要错因：" + ("、".join(f"{k} {v} 次" for k, v in error_types.most_common()) or "暂无记录"))
    print("薄弱点排序：")
    weak = weak_points(data)
    if not weak:
        print("- 记录不足，不能判断薄弱点。")
    for item in weak:
        print(f"- {item['subject']} / {item['knowledge']}：未掌握错题 {item['wrong']} 道，练习 {item['sessions']} 次，答对 {item['correct']} 次")
    if total_wrong + len(sessions) < 10:
        print("提醒：样本少于 10 条，结论只能作参考，不要给孩子贴标签。")


def main():
    parser = argparse.ArgumentParser(description="K12 学习资料库与错题本")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="数据根目录")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="新建学生档案")
    p.add_argument("--student", required=True, help="学生代号，不要用真实姓名")
    p.add_argument("--grade", default="")
    p.add_argument("--subjects", default="", help="逗号分隔，如 数学,语文,英语")
    p.add_argument("--textbook", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("add-wrong", help="加入错题")
    p.add_argument("--student", required=True)
    p.add_argument("--subject", required=True)
    p.add_argument("--knowledge", required=True)
    p.add_argument("--question", required=True)
    p.add_argument("--error-type", required=True, help="如 概念不清、审题错误、计算错误、方法不会、书写规范")
    p.add_argument("--correct-idea", required=True)
    p.set_defaults(func=cmd_add_wrong)

    p = sub.add_parser("review", help="记录错题复习结果")
    p.add_argument("--student", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--result", choices=["correct", "wrong", "partial"], required=True)
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("add-session", help="记录一次练习")
    p.add_argument("--student", required=True)
    p.add_argument("--subject", required=True)
    p.add_argument("--knowledge", required=True)
    p.add_argument("--result", choices=["correct", "wrong", "partial"], required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_add_session)

    p = sub.add_parser("add-material", help="资料入库")
    p.add_argument("--student", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--type", required=True, help="课本、试卷、练习册、讲义、错题照片等")
    p.add_argument("--subject", required=True)
    p.add_argument("--scope", default="", help="章节或范围")
    p.add_argument("--source", required=True, help="本地文件路径或来源说明")
    p.add_argument("--knowledge-points", default="", help="逗号分隔")
    p.add_argument("--summary", default="")
    p.set_defaults(func=cmd_add_material)

    p = sub.add_parser("due", help="查看到期复习")
    p.add_argument("--student", required=True)
    p.set_defaults(func=cmd_due)

    p = sub.add_parser("report", help="学情统计")
    p.add_argument("--student", required=True)
    p.set_defaults(func=cmd_report)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

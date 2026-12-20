"""Daily, read-only GitHub inventory. Only build this checkout, never remote code."""
import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".fork-watch"
UP = "pzfreo/quiddity"
SELF = "jack2948/quiddity"
UTC = dt.timezone.utc


def run(*args, timeout=120):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout,
                       env={**os.environ, "GH_PROMPT_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0"})
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf8", "replace")[-900:] or str(args[0]))
    return p.stdout.decode("utf8")


def api(path):
    for attempt in range(3):
        try:
            return json.loads(run("gh", "api", "--method", "GET", "repos/" + path))
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            if attempt == 2 or "404" in str(exc):
                raise
            time.sleep(2 ** attempt)


def pages(path):
    for i in range(1, 10001):
        batch = api(path + ("&" if "?" in path else "?") + f"per_page=100&page={i}")
        yield from batch
        if len(batch) < 100:
            return
    raise RuntimeError("分页超限")


def clean(s):
    return re.sub(r"[\[\]<>|`*_]", " ", " ".join(s.split()))[:190]


def classify(title, files):
    words = title.lower()
    if words.startswith(("docs:", "changelog", "group the coverage note")):
        return "低", "文档与变更记录"
    if files and all(f.endswith((".md", ".rst")) for f in files):
        return "低", "仅文档"
    if files and all(f.startswith(("tests/", "reproducers/", ".github/", "tools/"))
                     or "/tests/" in f for f in files):
        return "参考", "测试或复现资料，可纳入样件库"
    if any(k in words for k in ("schema", "format change", "breaking", "recognition/7")):
        return "兼容性", "接口或格式变化，先测试下游读取"
    for keys, tag in [
        ("thread helix", "螺纹识别"), ("sheet bend flange", "钣金展开"),
        ("recess pocket passage slot", "型腔、槽与通道"), ("hole bore", "孔识别"),
        ("mesh triangulat", "网格生成"), ("volume solid_mass cavity revolv", "实体体积"),
        ("closed_shell", "STEP 实体容错"),
        ("spline face_mass integrat surface", "曲面测量"), ("plate", "板件识别"),
        ("step assembly manifest", "STEP 解析与装配"), ("project section hlr", "投影与剖面"),
        ("ray edge interval", "几何边界查询"), ("pattern radial", "阵列识别"),
        ("pmi datum", "制造标注")]:
        if any(re.search(r"(?<![a-z])" + k, words) for k in keys.split()):
            return "值得评估", tag
    return "待审", "需核查功能与适用范围"


def regression():
    target = Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target"))
    run("cargo", "+stable", "build", "--locked", "--bin", "quiddity", timeout=3600)
    exe = target / "debug" / ("quiddity.exe" if os.name == "nt" else "quiddity")
    results = []
    for fixture, family, expected in [
        ("golden_counterbored_and_countersunk_holes.step", "holes", [(6, 14, 14), (8, 14, 16)]),
        ("sheet-metal/coaxial-flanges.step.gz", "sheet_metal_bodies", [(1, 4, 5, "checked")]),
        ("sheet-metal/overlapping-flanges.step.gz", "sheet_metal_bodies", [(1, 2, 3, "overlap")]),
        ("radial_fin_housing.step.gz", "repeating_radial_profiles", [(64, 256)])]:
        try:
            records = json.loads(run(exe, ROOT / "tests/fixtures" / fixture))["document"]["records"]
            actual = []
            for r in records:
                if r["family"] != family:
                    continue
                if r["evidence_status"] != "verified":
                    raise ValueError("证据未验证")
                p = r["parameters"]
                if family == "holes":
                    actual.append((p["diameter"], p["depth"], p["cbore"]["diameter"]
                                   if p["cbore"] else p["csink"]["major_diameter"]))
                elif family == "sheet_metal_bodies":
                    actual.append((round(p["thickness"], 5), len(p["bends"]),
                                   len(p["flanges"]), p["flat_pattern_status"]))
                else:
                    actual.append((p["repeat_count"], p["edge_count"]))
            ok = sorted(actual) == expected
            results.append((ok, f"{fixture} 实际 {actual}" + ("" if ok else f" 预期 {expected}")))
        except Exception as exc:
            results.append((False, fixture + " " + clean(str(exc))))
    return results


def branches(repo):
    return {b["name"]: b["commit"]["sha"] for b in pages(repo + "/branches")}


def collect(old, warnings):
    names = [UP] + [x["full_name"] for x in pages(UP + "/forks") if x["full_name"] != SELF]
    refs = {}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        tasks = {name: pool.submit(branches, name) for name in names}
        for name, task in tasks.items():
            try:
                refs[name] = task.result()
            except Exception as exc:
                if name == UP:
                    raise
                warnings.append(name + (" 不可访问（404）" if "404" in str(exc) else " 分支读取失败"))
                if name in old:
                    refs[name] = old[name]
    return refs


def change_list(old, refs):
    known = {sha for repo in old.values() for sha in repo.values()}
    seen = set()
    for repo in sorted(refs, key=lambda name: name != UP):
        heads = refs[repo]
        for branch, sha in heads.items():
            before = old.get(repo, {}).get(branch)
            if before == sha or (repo != UP and (sha in known or sha in seen)):
                continue
            seen.add(sha)
            yield repo, branch, before, sha


def write(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data, encoding="utf8")
    tmp.replace(path)


def scan(state, lines, warnings):
    old = state.get("refs", {})
    refs = collect(old, warnings)
    tip = refs[UP]["main"]
    local = run("git", "rev-parse", "HEAD").strip()
    included = set(run("git", "rev-list", local).splitlines())
    base = old.get(UP, {}).get("main", local)
    lines.extend([f"上游 {tip[:10]} · 本地 {local[:10]} · 监测 {len(refs)-1} 个外部 Fork，"
                  f"共 {sum(map(len, refs.values()))} 个分支（含上游及上次保留记录）。",
                  "首次按本地版本对比上游，外部分支建立基线。后续比较上次成功快照。"])
    if local != tip:
        lines.append(f"[本地与上游差异](https://github.com/{UP}/compare/{local}...{tip})")
    if base != tip:
        diff = api(f"{UP}/compare/{base}...{tip}")
        lines.append(f"\n## 上游主线新增 {diff['ahead_by']} 个提交")
        if diff["behind_by"]:
            lines.append("两侧历史分叉，请人工核对。")
        for c in diff["commits"]:
            title = c["commit"]["message"].splitlines()[0]
            if title.startswith("Merge "):
                continue
            rank, tag = classify(title, [])
            lines.append(f"- **{rank}** · {tag} · [{clean(title)}](https://github.com/{UP}/commit/{c['sha']})")
        if diff["ahead_by"] > len(diff["commits"]):
            lines.append(f"[完整提交列表](https://github.com/{UP}/compare/{base}...{tip})")
    else:
        lines.append("\n上游主线无新增提交。")

    lines.append("\n## 近期 PR 与状态变化")
    cutoff = state.get("since", (dt.datetime.now(UTC)-dt.timedelta(days=7)).isoformat())
    pulls = dict(state.get("pulls", {}))
    rows = []
    for pr in pages(UP + "/pulls?state=all&sort=updated&direction=desc"):
        if dt.datetime.fromisoformat(pr["updated_at"].replace("Z", "+00:00")) < dt.datetime.fromisoformat(cutoff):
            break
        n = str(pr["number"])
        status = "已合并" if pr["merged_at"] else "已关闭" if pr["state"] == "closed" else "待合并"
        key = status + pr["head"]["sha"]
        if pulls.get(n) != key:
            rank, tag = classify(pr["title"], [])
            if pr["merged_at"] and pr.get("merge_commit_sha") in included:
                rank = "本地已有"
            if status == "已关闭":
                rank = "暂缓"
            rows.append(f"- {status} · **{rank}** · {tag} · [#{n} {clean(pr['title'])}]({pr['html_url']})")
        pulls[n] = key
    lines.extend(rows or ["无新增或状态变化。"])

    changes = list(change_list(old, refs))
    lines.append("\n## 外部 Fork 和上游开发分支")
    details = []
    if old:
        for repo, branch, before, sha in changes:
            if repo == UP and branch == "main":
                continue
            try:
                delta = api(f"{repo}/compare/{before or tip}...{sha}")
                if not delta["ahead_by"]:
                    continue
                if repo != UP and before and not api(f"{repo}/compare/{tip}...{sha}")["ahead_by"]:
                    continue
                titles = [c["commit"]["message"].splitlines()[0] for c in delta["commits"]
                          if not c["commit"]["message"].startswith("Merge ")]
                files = [f["filename"] for f in delta.get("files", [])]
                summary = " / ".join(titles[-4:]) or "合并提交"
                rank, tag = classify(summary, files)
                url = f"https://github.com/{repo}/compare/{before or tip}...{sha}"
                details.append(f"- **{rank}** · {tag} · [{clean(repo)} / {clean(branch)}]({url}) "
                               f"新增 {delta['ahead_by']} 提交 · {clean(summary)}")
            except Exception:
                warnings.append(f"{clean(repo)} {clean(branch)} 差异读取失败，保留旧基线重试")
                if before:
                    refs[repo][branch] = before
                else:
                    refs[repo].pop(branch)
    lines.extend(details or ["本次建立基线。" if not old else "无可确认的独立新增提交。"])
    picks = [row for row in rows + details if "**值得评估**" in row or "**兼容性**" in row]
    if picks:
        lines[3:3] = ["## 引入建议", "优先验证已合并项。尚未合并的改动先观察，格式变化需另做兼容性测试。",
                      *sorted(picks, key=lambda r: "已合并" not in r)[:8], ""]
    lines.append("\n## 分支索引")
    for repo, heads in sorted(refs.items(), key=lambda x: -len(x[1])):
        lines.append(f"- [{repo}](https://github.com/{repo}/branches/all) · {len(heads)} 个分支")
    return {"refs": refs, "pulls": pulls}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    start = dt.datetime.now(UTC)
    stamp = start.astimezone().strftime("%Y-%m-%d_%H%M%S")
    lines = [f"# Quiddity 每日跟踪 · {stamp}", "",
             "建议按提交标题与文件类型初筛。仅本地版本运行回归，外部代码未执行、未合并。", ""]
    warnings = []
    path = OUT / "state.json"
    updated = None
    try:
        updated = scan(json.loads(path.read_text("utf8")) if path.exists() else {}, lines, warnings)
    except Exception as exc:
        warnings.append("监测失败，未推进基线 " + clean(str(exc)))
    lines.append("\n## 本地 STEP 回归")
    try:
        tests = regression()
    except Exception as exc:
        tests = [(False, "构建失败 " + clean(str(exc)))]
    lines.extend("- " + ("通过 " if ok else "失败 ") + msg for ok, msg in tests)
    if warnings:
        lines[2:2] = ["## 覆盖缺口", *["- " + w for w in warnings], ""]
    report = "\n".join(lines) + "\n"
    write(OUT / (stamp + ".md"), report)
    write(OUT / "latest.md", report)
    if updated is not None:
        updated["since"] = start.isoformat()
        write(path, json.dumps(updated, ensure_ascii=False, indent=2))
    print(OUT / "latest.md")
    return int(not updated or not all(ok for ok, _ in tests) or
               any("404" not in w for w in warnings))


if __name__ == "__main__":
    sys.exit(main())

# Quiddity 每日跟踪

在 Windows 登录用户环境中使用 Git、已登录的 GitHub CLI、Python 3.10 和 Rust stable。默认监测 pzfreo/quiddity 以及其公开 Fork，排除 jack2948/quiddity。只使用 GitHub GET 查询，不写远端、不拉取执行外部代码、不合并。任务会编译当前工作区，包括未提交的 Rust 代码，请只在可信的本地分支使用。

在仓库根目录执行以下命令。

```powershell
# 安装或更新每日 09:00 任务（本机时区，交互登录，错过后补跑）
./tools/fork_watch/install.ps1
# 手动运行一次，也会推进基线
py -3.10 tools/fork_watch/watch.py
# 离线验证跟踪逻辑
py -3.10 -m unittest discover -s tools/fork_watch -v
# 查看状态或停用
Get-ScheduledTaskInfo -TaskName Quiddity-ForkWatch
Disable-ScheduledTask -TaskName Quiddity-ForkWatch
```

报告在 .fork-watch/latest.md，另保存带时间戳的历史文件和 state.json。首次扫描比较本地 HEAD 与上游 main、最近七天更新的 PR，并记录各分支指针。重命名 state.json 可重建基线。后续按两次快照比较，不会捕获期间已删除的短命分支。相同提交和纯同步会过滤，变基或等价重写仍可能重复。不可访问的 Fork 会标注，比较失败保留原指针。GitHub 比较接口可能截断大改动，分支摘要最多取最后四条非合并提交，请打开差异链接复核。

引入建议基于标题和文件路径筛选，不能替代人工审核。回归使用 cargo +stable build --locked 及四个仓库样件，检查孔、折弯、展开干涉和径向阵列。首次编译可能较慢。回归失败或扫描异常返回非零，单个 Fork 404 只警告。回归与远端扫描独立，回归失败不回滚扫描基线。没有自动测试未受信任的分支，也没有自动推送。报告仅保存到本机。

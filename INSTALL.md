# 安装、更新和冲突处理

## 安装

在装有 Git 和 Python 3.9 或更高版本的电脑上，找一个空目录，依次运行下面两行。部分系统需要把 `python` 换成 `python3` 或 `py -3`。

```sh
git clone --depth 1 --branch main https://github.com/sjs000/sjs-skills.git
python sjs-skills/install.py
```

安装器读取克隆中已经提交的 `main` 版本。请核对输出的 `status` 是 `installed` 或 `current`，`repo` 是本公开仓库，`skills` 包含 README 中的四个名称。安装目录由 `CODEX_HOME` 指定，默认为用户主目录下的 `.codex`。技能在其中的 `skills/`，状态和备份在 `sjs-suite/`。安装完成后可以移走临时克隆，重启 Codex 以发现新技能。

## 更新

每个入口都带更新脚本。通过本仓库的安装器安装后，使用任一技能时，Codex 根据技能说明调用 `auto`。成功检查后的 24 小时内直接复用本地版本。Git 连接失败时保留现有文件，15 分钟后再次使用时可重试。这个过程需要允许 Codex 运行本地脚本和访问 GitHub，没有常驻后台任务。仅复制技能目录会缺少更新器和版本记录。

如需立即检查，在任一已安装的 SJS 技能目录中运行以下命令。第一条显示状态，第二条立即拉取和应用公开仓库的版本。

```sh
python scripts/_sjs_suite/sjs_suite.py status
python scripts/_sjs_suite/sjs_suite.py update
```

## 已有同名技能时

- 初次接管未受本套装管理的同名目录时，安装器先备份原目录，并输出备份位置。遇到目录链接会备份链接本身，原目标目录保持原样。
- 若已有关联其他仓库的套装，安装器会停止。要并行试用，可将当前会话的 `CODEX_HOME` 指向独立空目录，安装和调用时使用同一目录。
- 自己新增的文件会保留。若本地和上游改动了同一文件且结果不同，整次更新会停止并指出冲突路径。将本地改动另存，核对并合并后再运行 `update`。多个进程同时更新时，只有一个进程可以写入。
- 公开版只管理列出的四个技能。若上游缺少入口、增加未知目录或丢失更新说明，更新器会在改动本机技能前停止。

## 开发验收

在仓库根目录运行 `python -B -m unittest discover -s tests -v`。测试仅使用临时目录和本地 Git 数据。

# SJS Skills

四个面向中文写作和中译英的 Codex 技能。可以整篇审阅，也可以只改你圈出的那一句。

## 一次安装四个技能

把下面这句话发给能操作本机文件的 Codex。

> 请按 https://github.com/sjs000/sjs-skills 的 README 运行仓库根目录的 install.py，安装全部四个技能并启用随使用自动更新。

需要 Git 和 Python 3.9 以上版本（含 3.9）。仓库可以匿名读取。安装后重新启动 Codex，再用下表中的名称调用。浏览器打开链接只会显示本页。

## 选哪个技能

| 技能 | 适合做什么 | 可以直接这样说 |
| --- | --- | --- |
| [`$natural-writing-workflow`](skills/natural-writing-workflow/SKILL.md) | 通读中文成稿，按需要调整论证、语言或个别句子 | 先列出最值得改的三句，给出原句、建议和理由，暂时别改全文。 |
| [`$anti-defensive-writing`](skills/anti-defensive-writing/SKILL.md) | 梳理论文论证，删去没有依据的自我否定，保留影响结论的限制 | 检查结论段最后两句。把已经得到的结果说清楚，保留样本范围。 |
| [`$humanizer-zh`](skills/humanizer-zh/SKILL.md) | 清理中文套话、重复和空泛修饰 | 把这段说明写得像平常说话，保留所有数字和我的语气。 |
| [`$sjs-translation-workflow`](skills/sjs-translation-workflow/SKILL.md) | 逐句中译英、对照校订、统一术语和保留文档版式 | 按原文逐句翻译，使用美式拼写。保留表格和编号，不增加评价。 |

## 更新和隐私

按上面的方法安装后，调用任一技能时，Codex 会运行套装更新器。四个技能共用一次检查结果，每 24 小时最多成功检查一次。有新版本就一起更新，离线时沿用本地版本。需要立即更新时，可以说“现在更新 SJS Skills 并显示版本”。

更新器只从这个仓库的 `main` 拉取版本，不上传你的稿件或偏好。写作偏好保存在使用者的工作区，想停用时可以说“这次不记录偏好”。研究资料检索可按需使用另装的 ARS，四个技能本身不依赖它。

详细步骤见[安装、更新和冲突处理](INSTALL.md)。第三方规则的出处、许可和改动见[来源与署名](THIRD_PARTY.md)。

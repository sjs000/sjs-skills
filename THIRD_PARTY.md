# 第三方组件与许可

下表列出随包分发的四项写作组件。每项均保留所列版本的 MIT 许可全文。复制或再分发这些组件或其实质性部分时，请一并保留相应的版权声明和许可文本。表中许可只适用于对应组件，不为整个仓库另行授予许可。

## 随包分发的写作组件

| 上游项目与来源提交 | 版权声明 | 本仓库中的 MIT 许可全文 |
| --- | --- | --- |
| [op7418/Humanizer-zh · f4518a8](https://github.com/op7418/Humanizer-zh/tree/f4518a8eab97b8bfebc66a89d34320a89bef6930) | Copyright (c) 2026 歸藏 | [独立技能](skills/humanizer-zh/LICENSE) · [内嵌组件](skills/natural-writing-workflow/references/components/humanizer-zh/LICENSE) |
| [Adkid-Zephyr/anti-defensive-writing-Skill · 82d3140](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill/tree/82d31402caa0db1790026824399044538483171b) | Copyright (c) 2026 Adkid-Zephyr | [独立技能](skills/anti-defensive-writing/LICENSE) · [内嵌组件](skills/natural-writing-workflow/references/components/anti-defensive-writing/LICENSE) |
| [larashero3-dotcom/lieflat-less-ai-tone · 27d2923](https://github.com/larashero3-dotcom/lieflat-less-ai-tone/tree/27d29232f10124db904ca9c0536d0b67cb3b2833) | Copyright (c) 2026 shiujan | [内嵌组件](skills/natural-writing-workflow/references/components/lieflat-less-ai-tone/LICENSE) |
| [hardikpandya/stop-slop · 8da1f03](https://github.com/hardikpandya/stop-slop/tree/8da1f030185bdfe8471220585162991eaeb970e9) | Copyright (c) 2025 Hardik Pandya | [内嵌组件](skills/natural-writing-workflow/references/components/stop-slop/LICENSE) |

## 收录和修改范围

中文写作工作流按需读取内嵌组件。内嵌入口统一命名为 `RULES.md`，避免重复注册同名技能。

- **Humanizer-zh** 保留中文编辑规则及来源说明。独立技能增加套装更新说明，内嵌版由中文写作工作流调用。
- **anti-defensive-writing** 针对中文学术写作调整论证组织、段尾判断和修改范围，要求保留影响结论的反证和限制。独立技能增加套装更新说明。可对照[上游原文](skills/anti-defensive-writing/references/upstream-original.md)、[学术适配说明](skills/anti-defensive-writing/references/academic-adaptation.md)和[来源记录](skills/anti-defensive-writing/UPSTREAM.json)。
- **lieflat-less-ai-tone** 仅收录规则与许可，研究说明链接指向对应的上游提交。该提交的[许可为 MIT](https://github.com/larashero3-dotcom/lieflat-less-ai-tone/blob/27d29232f10124db904ca9c0536d0b67cb3b2833/LICENSE)。上游后来改用 [CC BY-NC 4.0](https://github.com/larashero3-dotcom/lieflat-less-ai-tone/blob/main/LICENSE)，引入新版前须重新核对许可。
- **stop-slop** 收录英文规则及词语、句式、示例三份参考材料。中文语境中的取舍另见[适配说明](skills/natural-writing-workflow/references/stop-slop-use.md)。

## 可选的研究工具

[Academic Research Skills for Codex](https://github.com/Imbad0202/academic-research-skills-codex) 由 Cheng-I Wu 发布，版权声明为 Copyright (c) 2026 Cheng-I Wu。本仓库不分发该工具，安装套装时也不会安装它。如需另行使用，请查阅[上游许可](https://github.com/Imbad0202/academic-research-skills-codex/blob/main/LICENSE)及 [CC BY-NC 4.0 的署名和非商业性使用条款](https://creativecommons.org/licenses/by-nc/4.0/)。

## 中译英工作流的设计参考

中译英工作流在信息核对、语境判断和长文分节方面参考了 [HoraceLuBFA/zh-en-translation-polish](https://github.com/HoraceLuBFA/zh-en-translation-polish)、[xzdeyg/translator](https://github.com/xzdeyg/translator) 和 [JimLiu/baoyu-translate](https://github.com/JimLiu/baoyu-skills/tree/main/skills/baoyu-translate)。这三个项目仅作设计参考，无需安装。具体分工见[翻译设计参考](skills/sjs-translation-workflow/references/sources.md)。

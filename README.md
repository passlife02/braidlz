# BRAID/LZ · 编织无损压缩实验室

把 LZ77、RLE 与规范 Huffman 织进同一条码流，再把每个 0 和 1 拆开给你看。

[在线打开离线工作台](https://passlife02.github.io/braidlz/) · [GitHub 仓库](https://github.com/passlife02/braidlz) · [交叉融合记录](docs/FUSION.md) · [MIT License](LICENSE)

![BRAID/LZ 工作台首页：不是一句“已经压到 66%”，而是每个字节去了哪里](docs/screenshots/desktop-home.png)

**BRAID/LZ 是一个纯 Python 标准库实现的无损压缩器 + 可审计工作台 v0.1.0。** 它不调用 zlib/lzma 来压缩自己的正文，不用 C 扩展，也没有运行时依赖。每个块都会真实运行四种候选方案（STORE、规范 Huffman、RLE、融合 LZ77 与 Huffman 的 LZ），把块头与负载一起称重，最小者才进入正文。

> 先说实话：它不是“最强压缩器”。在下面这组自选教学样本、默认 32 KiB 块下，它比 `zlib level 9` 的输出大 **3.8%**，比 `lzma preset 6` 也大 **1.4%**。它赢在透明、可读、可改、可验证，而不是刷榜。

## 目录

- [一眼看懂](#一眼看懂)
- [快速开始](#快速开始)
- [CLI：打包、校验、解包](#cli打包校验解包)
- [Python API](#python-api)
- [离线可视化工作台](#离线可视化工作台)
- [四种织机如何交叉](#四种织机如何交叉)
- [二进制格式](#二进制格式)
- [实测：包括不好看的数字](#实测包括不好看的数字)
- [项目结构与测试](#项目结构与测试)
- [边界与后续](#边界与后续)
- [参考与许可](#参考与许可)

## 一眼看懂

| 能力 | 你可以得到什么 |
| --- | --- |
| 自适应分块压缩 | 每块独立比较四种方案，选择包含头部的真实最小总成本 |
| 无损与完整性 | 每块 CRC32 + 每文件 CRC32；`verify` 全量解码校验；`unpack` 每个文件先解码校验，再经临时文件原子替换落盘 |
| `.braid` 多文件归档 | 保留目录结构、确定性排序、跨平台安全路径检查、符号链接拒绝 |
| 编码追踪 | `trace=True` 直接返回编码器写进码流的每个 token 与字段位串 |
| 离线交互工作台 | 单文件 `index.html`：原文织带、位流解剖、token 轨道、候选赛马、码本、可排序分块账本 |
| 零依赖 | Python ≥ 3.10 标准库；前端无 CDN、无外部字体、无遥测、无 npm 运行时依赖 |

## 快速开始

需要 Python 3.10 或更新版本。仓库根目录已经包含可双击打开的 `index.html`，不需要先安装任何东西就能看工作台。

```powershell
# 在仓库根目录
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
python -m pip install -e .
braidlz --version
braidlz demo --open                 # 重新生成 index.html 并交给默认浏览器
```

macOS / Linux 只需把激活命令换成 `source .venv/bin/activate`。不安装也可以从仓库根目录直接运行 `python -m braidlz --help`。

验证环境：

```powershell
braidlz bench                       # 默认 32 KiB 块、balanced
braidlz bench --block-size 2048 --json
python -m unittest discover -s tests -v
```

## CLI：打包、校验、解包

```powershell
# 1) 把目录或文件打成 .braid；目录会保留自身名称作为归档根
braidlz pack braidlz tests -o release.braid --block-size 2048 --effort balanced

# 2) 不解压正文，只读目录结构
braidlz list release.braid

# 3) 读块头与大小账本：方法、原始/输出字节、头开销、候选成本、CRC32
braidlz inspect release.braid

# 4) 完整解码所有块并校验块与文件的 CRC32
braidlz verify release.braid

# 5) 校验后解包到新目录；已有普通文件默认不覆盖，--force 才覆盖
braidlz unpack release.braid -d restored

# 需要机器可读输出时，list / inspect / verify / bench 都支持 --json
```

参数速查：

| 子命令 | 作用 | 关键参数 |
| --- | --- | --- |
| `pack paths... -o OUTPUT` | 文件/目录 → `.braid` | `--block-size` 默认 32768，最大 4 MiB；`--effort fast\|balanced\|intense` |
| `unpack archive -d DEST` | 校验并解包 | `--force`；`archive` 可为 `-` 从标准输入读 |
| `list archive` | 列条目，不扫描正文 | `--json` |
| `inspect archive` | 看块决策与 CRC 账本 | `--json` |
| `verify archive` | 完整解码校验 | `--json` |
| `bench` | 内置五样本对比 zlib9 / lzma6 | `--block-size`、`--effort`、`--json` |
| `demo` | 写离线工作台 | `-o/--output` 默认 `./index.html`；`--open` |

归档入口会拒绝绝对路径、`..`、反斜杠、Windows 保留名、重名（忽略大小写）、文件与目录前缀冲突；不跟随符号链接。它只保存文件内容和相对路径，不保存权限位、时间戳、空目录或硬链接。

## Python API

```python
from braidlz import compress, decompress

data = (b"braid-" * 300) + b"tail"
result = compress(data, block_size=2048, effort="balanced", trace=True)

assert decompress(result.payload) == data
print(result.original_size, result.compressed_size, result.ratio)
print(result.blocks[0].method, result.blocks[0].candidate_sizes)
print(result.traces[0]["tokens"][0]["fields"])   # 实际写入位流的字段与位串
```

- `compress(data, *, block_size=32768, effort="balanced", trace=False) -> CompressionResult`：`data` 为 bytes-like；`payload` 是可直接交给 `decompress` 的原始压缩流。
- `decompress(payload) -> bytes`：逐块解码并校验块 CRC32，尾部多余字节、截断、未知方法或损坏都会抛 `CodecError`。
- `compress_bytes(...) -> bytes`：只要原始压缩流时的便捷入口。
- 归档层还提供 `create_archive`、`pack_paths`、`parse_archive`、`verify_archive`、`inspect_archive`、`list_archive`、`extract_archive`（见 [braidlz/archive.py](braidlz/archive.py)）。
- 错误类型统一导出为 `BraidError`、`CodecError`、`ArchiveError`。

## 离线可视化工作台

打开 [index.html](index.html)（或在线访问 GitHub Pages）即可。页面把五份样本交给真正的 `compress(..., block_size=2048, effort="balanced", trace=True)`，所以看到的总字节、块选择、token、字段位串、码字长度都来自编码器，不是手绘示意。

![桌面端工作台：原文织带与回指复制位流解剖](docs/screenshots/desktop-lab.png)

| 五份样本 | 看什么 |
| --- | --- |
| 引擎源码 | `lz.py` 自画像：字面量、短游程、回指复制同时出现 |
| 经纬长文 | 中文 UTF-8 重复措辞，LZ 匹配与字面量混排 |
| 随机碱基 | Base64-like 小字母表，规范 Huffman 的主场 |
| 游程绷带 | 大量重复字节，看 RLE 如何用长度符号 + 重复字节 + 余数表示 |
| 噪声原石 | 纯随机二进数据，STORE 诚实认输，界面明确显示“没有码字，没有余数” |

可以做的事：

- 点原文里的任意 token 或底部 token 轨道：左侧高亮实际字节范围，右侧展开每个字段的标签、位宽、数值和真实 bit 串。
- `播放 / 暂停`、`上一步 / 下一步`、`.5× / 1× / 2×`：逐 token 走完当前块；STORE 只有一个整块 token，播放按钮自动禁用。
- 切换原始块：看四个候选方案各自多少字节、谁赢、差多少；看实际使用的符号码本（STORE 会明确显示无需码本）。
- 点分块账本表头：在 `aria-sort=none → ascending → descending` 间切换，行用 300 ms FLIP 位移动画重排；点击或键盘 Enter/Space 选行会切回该块的织带。窄屏下同一份排序状态映射为卡片流、下拉框和方向按钮。
- 整个页面没有外部网络请求；系统开启“减少动态效果”时自动关闭平滑滚动、动画与 FLIP。

<p align="center">
  <img src="docs/screenshots/mobile-home.png" width="42%" alt="390px 移动端首页，无横向溢出" />
  <img src="docs/screenshots/mobile-detail.png" width="42%" alt="移动端回指复制的位流解剖与候选赛马" />
</p>

<details>
<summary>更多截图（存储原样、RLE 游程、分块账本）</summary>

| STORE 的诚实退路 | RLE 的游程重复 |
| --- | --- |
| ![STORE 详情](docs/screenshots/desktop-store.png) | ![RLE 详情](docs/screenshots/desktop-run.png) |

![分块账本与设计注脚](docs/screenshots/desktop-ledger.png)

</details>

## 四种织机如何交叉

核心不是“把四个压缩器依次套一遍”，而是让它们在**同一层的块级竞争中协作**：

| 候选 | 做法 | 何时赢 |
| --- | --- | --- |
| `STORE` | 一字不改，原样存入 | 随机/已压缩数据，任何编码模型的成本都高于直接存 |
| `HUFF` | 256 个字节符号建规范 Huffman，码长限 15 bit | 小字母表、高频集中、没有长重复 |
| `RLE` | 连续 ≥4 的同字节合并为 run token，再对字面量/长度符号做规范 Huffman；重复字节与长度余数按实际位写入 | 长串相同字节 |
| `LZ` | 32 KiB 窗口、3–258 字节匹配、哈希链 + 懒匹配；同一棵规范 Huffman 模型同时编码字面量、短游程、匹配长度/距离符号与余数位 | 重复短语、源码、自然语言、混合结构 |

- **先算全成本，再选赢家。** 每块都从同一原始字节独立运行四个候选；比较的是 `header + payload`，所以不会出现“压缩后变小、加上头反而变大”还硬选压缩方法的情况。
- **同一趟熵编码，不叠盒子。** LZ 的 literals、run、match-length、match-distance 属于同一个符号字母表，共用一次 Huffman 建模；不是先 LZ 再套一层 zlib。RLE 同样只做一次自己的 token 化 + Huffman。
- **努力档位可调。** `fast` 链深 8、不懒匹配、nice_len 24；`balanced` 链深 48、懒匹配、nice_len 64；`intense` 链深 256、懒匹配、nice_len 258。档位只影响 LZ 解析搜索，熵编码与无损语义不变。
- **编码器自带取证能力。** 同一套 token 既写进真实 payload，也能生成 trace；界面展示的 token 顺序、bit 长度与 CRC 账本一致，因此可以拿来教学、调试与回归验证。
- **容器层独立负责确定性。** 文件按路径排序后逐文件压缩；路径规则、符号链接检查、CRC 账本与块编解码解耦。

更完整的上游拆解、借鉴边界（只借思想/交互，不复制代码）与设计决定见 [docs/FUSION.md](docs/FUSION.md)。

## 二进制格式

**原始流**：按 `block_size` 切块，每块格式为

```
[1 byte 方法 ID][uvarint 原始长度][uvarint 负载长度][4 byte 小端 CRC32][负载]
```

方法 ID：`0=STORE, 1=HUFF, 2=RLE, 3=LZ`。uvarint 为 LEB128 风格无符号变长整数。块头固定贡献 1 + 两个 uvarint 的长度 + 4 字节；每块单独可解码，解压时逐块核对 CRC32。输出的 payload 恰好由块组成，不依赖尾随索引；因此尾部垃圾会在解压时报错，而不是被忽略。空输入产生空流。

**`.braid` 归档**（v1）：

```
magic "BRAID1\0\1" (8 B)
uvarint block_size
重复若干文件条目，直到 0x00 结束：
  0x01 | uvarint path_len | UTF-8 path | uvarint data_len | 4 B 小端文件 CRC32 | 该文件的原始压缩流
```

不变量：同一目录下条目按路径 casefold 排序；路径经规范化且跨平台安全；同名不区分大小写或“文件同时充当目录”直接拒绝。`list/inspect` 只解析框架不展开正文，`verify/unpack` 展开并同时核对块级与文件级 CRC32。格式 v1 是自描述的轻量研究/教学格式，尚未承诺长期格式兼容性；生产环境的长期归档请同时保留通用压缩副本。

## 实测：包括不好看的数字

环境：Windows，Python 标准库；`python -m braidlz bench --json`，`block_size=32768`、`effort=balanced`。对照是每次对整份样本直接调用 `zlib.compress(data, 9)` 与 `lzma.compress(data, preset=6)`（不是 CLI/gzip 的时间口径）。

| 样本 | 原始字节 | BRAID/LZ | zlib9 | lzma6 | 入选方案 | BRAID 相对 zlib9 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| 引擎源码 | 4,600 | 1,851 | 1,730 | 1,772 | LZ ×1 | +121 B（+7.0%） |
| 经纬长文 | 6,104 | 3,426 | 3,331 | 3,300 | LZ ×1 | +95 B（+2.9%） |
| 随机碱基 | 4,000 | 3,137 | 3,048 | 3,252 | HUFF ×1 | +89 B（+2.9%） |
| 游程绷带 | 1,849 | 399 | 286 | 284 | RLE ×1 | +113 B（+39.5%） |
| 噪声原石 | 2,600 | 2,609 | 2,611 | 2,660 | STORE ×1 | **−2 B（−0.1%）** |
| **合计** | **19,153** | **11,422** | **11,006** | **11,268** | 覆盖全部四种 | **+416 B（+3.8%）** |

- 默认 32 KiB 块时，BRAID/LZ 保留率 **59.64%**；比 zlib9 的输出大 3.8%，比 lzma6 也大 **1.4%**（+154 B）。这一次运行的纯压缩计时合计约 0.080 s（仅作本机记录，不作性能承诺）。
- 工作台为了展示多块决策，把这个基准的块大小固定为 **2 KiB**。同样的五份数据、同样的真实编码器，合计变为 **19,153 → 12,754 B**（66.59%），此时比 zlib9 的 11,006 B 大 **15.9%**。页面上的“差 15.9%”就是在这个明确口径下得出的。
- 为什么 2 KiB 更差？块越多，每块重新建表的头开销和“看不到上一个块历史”的匹配损失越多；换来的是每块独立可解、错误隔离和更丰富的块级/方法级账本。
- 这五份是**自选教学样本**（源码自画像、中文文本、小字母表、RLE 主场、随机噪声），不代表任意语料或通用压缩排名。zlib/lzma 是几十年工程打磨的原生实现；这里没有声称速度或压缩率超过它们。
- 噪声样本两块的完整成本都是 STORE 胜出，总输出 2,618 B（2 KiB 块）或 2,609 B（32 KiB 块），确实比原始 2,600 B 大：它诚实地为“不值得压缩”付账，同时用 STORE 避免 Huffman/RLE/LZ 的头与表浪费。

可复现：`python -m braidlz bench`、`braidlz bench --block-size 2048 --json`；页面数据由 `braidlz demo` 重新生成。块头部、候选成本与 CRC 证据可在 `braidlz inspect` 或工作台分块账本中核对。

## 项目结构与测试

```text
braidlz/
├─ braidlz/
│  ├─ bitio.py       # MSB-first 位读写
│  ├─ huffman.py     # 规范 Huffman：建树、码长限 15 bit、码表打包/还原
│  ├─ lz.py          # RLE tokenizer、LZ77 哈希链/lazy、长度距离槽与努力档位
│  ├─ varint.py      # 无符号变长整数
│  ├─ codec.py       # 四候选编码、块头/CRC32、位流追踪、解码
│  ├─ archive.py     # BRAID1 容器、路径安全、列举/检验/解包
│  ├─ corpus.py      # 五份内置教学样本
│  ├─ cli.py         # pack/unpack/list/inspect/verify/bench/demo
│  ├─ workbench.py   # 单文件离线工作台生成器（模板 + 真实 trace 内联）
│  └─ errors.py
├─ tests/            # 56 个 unittest 用例
├─ tools/verify_workbench.mjs  # 可选真实 Chrome + CDP 验收（无 npm 依赖）
├─ docs/FUSION.md    # 上游调研、交叉映射、原创边界
├─ docs/screenshots/ # 桌面与 390px 移动端实拍
├─ index.html        # 离线工作台（已提交，可直接开）
├─ pyproject.toml
└─ LICENSE (MIT)
```

已执行的质量门：

```powershell
python -m unittest discover -s tests -v      # 56 tests OK
node tools/verify_workbench.mjs               # 真实 Chrome/CDP，34 项 OK
# 可选：加 --screenshots 会重写 docs/screenshots/（Node 22+，Chrome/Edge）
```

- Python 单测覆盖：定长/变长位读写、码表规范化与限长、RLE/LZ token 展开、重叠回指、三种 effort 与多块随机 bytes 往返、确定输出、每个方法单独往返、块/流截断/比特翻转/CRC 损坏/未知方法、非法 Huffman 表、归档路径穿越/绝对路径/保留名/前缀冲突、截断与文件 CRC 损坏、不解压列举/检验、解包覆盖策略，以及工作台内联数据与真实编码器一致、trace 位长恒等。
- 浏览器验收由 [tools/verify_workbench.mjs](tools/verify_workbench.mjs) 驱动真实 Chrome（Node 22+ 内置 WebSocket/CDP，无 Playwright/Puppeteer 依赖）：初始数据、点击回指/游程/STORE 解剖、长游程余数字段、播放/暂停/倍速、切块、表格三态排序与 300 ms FLIP 调用、移动端 390px 卡片流与同一排序状态、无横向溢出、无外部请求、无控制台异常，共 **34 项**。它会在 `index.html` 重新生成后重新验收。

## 边界与后续

- **定位**：可读、可测、可改的压缩教学/研究原型 v0.1.0，不是要替代 zlib / zstd / lzma 的生产压缩库。纯 Python 解压速度也明显慢于 C 实现。
- **尚未做**：跨块字典/重复偏移优化、迭代式代价最优解析（Zopfli 式）、多线程、压缩率优先于资源的大文件流式 API、加密、归档时间戳/权限/空目录、`.braid` 长期兼容性保证。
- **诚实比较**：上表只说明这组样本上现有实现的实际结果；换语料、块大小或 effort 会变。页面把“和 zlib 比还差 15.9%”直接写在注脚，不隐藏。
- **想继续变强**：优先尝试更优的 LZ 解析成本模型、动态块大小/合并小块、Huffman 码长表压缩与专门的距离编码；任何改动都必须继续通过位流往返、损坏检测与 trace 一致性测试。

## 参考与许可

本项目为原创实现，**没有复制**第三方仓库源码。设计与调研参考：

- [google/zopfli](https://github.com/google/zopfli)：LZ77 解析投入更多搜索、熵编码成本意识与确定性输出的启发；
- [ebiggers/libdeflate](https://github.com/ebiggers/libdeflate)：按块选择最划算表示、显式未压缩回退与工程可测性的启发；
- [190n/huffman-visualization](https://github.com/190n/huffman-visualization)：把 Huffman 码字与位串变成可观察界面的启发。

详见 [docs/FUSION.md](docs/FUSION.md)。代码与文档以 [MIT License](LICENSE) © 2026 passlife02 发布。欢迎带着新的 GitHub 仓库线索、块策略或位流优化来继续织。

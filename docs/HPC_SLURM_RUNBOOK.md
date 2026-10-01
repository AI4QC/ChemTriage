# ChemTriage HPC / Slurm 运行说明

这份说明记录 ChemTriage 补充实验在 AI4QC Slurm 集群上的接入方式、项目入口和结果回收要求。它是操作说明，不代表已经决定补做某项实验。只有当论文审查明确指出某个新增实验会改变结论或投稿判断时，才提交计算任务。

## 1. 集群入口和节点分工

集群教程给出的公开入口如下：

- SSH 登录地址：`login.thy.icu`
- SSH 端口：`9933`
- 用户管理和证书申请：`https://slurm-profile.thy.icu/`
- 作业面板：`https://slurm-dashboard.thy.icu/`
- 零信任入口：`https://ai4qc-hkust.cloudflareaccess.com/`

首次使用时，在用户管理页面通过 AI4QC 组织内的 GitHub 账号登录并下载 SSH 私钥和签名证书。私钥、证书、密码、API key 和含真实凭据的 `.env` 文件一律只保存在本机或集群账户中，不能提交到 Git。

建议在本机 `~/.ssh/config` 中保存连接别名：

```sshconfig
Host slurm-login
    HostName login.thy.icu
    User <your-username>
    Port 9933
    IdentityFile /absolute/path/to/private_key
    CertificateFile /absolute/path/to/certificate
    AddKeysToAgent yes
```

之后使用：

```bash
ssh slurm-login
```

登录节点只用于查看资源、准备文件和提交/管理作业。不要在登录节点编译大型依赖或运行评测。计算必须交给 Slurm 节点。

## 2. 分区和常用命令

教程记录了两个分区：

- `cpu`：纯 CPU 作业，也是默认分区。
- `gpu`：GPU 作业；默认分配一张 GPU，多卡时显式设置 `-G` 或 `--gres`。

集群配置可能变化。每次准备一批新实验前先运行下面三条命令；如果分区、模块或已有作业与预期不同，先修正提交脚本再运行。

```bash
sinfo
module avail
squeue -u "$USER"
```

通用提交方式：

```bash
# CPU 示例
sbatch -p cpu -c 8 your_job.sbatch

# 单 GPU 示例
sbatch -p gpu -c 4 your_job.sbatch

# 四 GPU 示例
sbatch -p gpu -G 4 --cpus-per-task=4 your_job.sbatch
```

常用管理命令：

```bash
squeue -u "$USER"       # 查看自己的排队和运行任务
scontrol show job JOBID  # 查看一个任务的资源和状态
scancel JOBID            # 取消任务
sacct -j JOBID           # 查看已结束任务及退出状态
```

文件传输优先使用 `rsync`，也可以使用 SFTP。大文件和结果目录不要反复整树复制；先核对需要回收的日志、预测、原始响应和汇总文件，再按目录增量同步。

## 3. ChemTriage 的现有入口

项目已有以下 Slurm 脚本：

- `scripts/matrix_cluster.sbatch`：在指定 cohort、重复次数和系统条件上运行评测、判分并生成比较结果。正式补充实验优先从这个入口派生。
- `scripts/cross_judge.sbatch`：用另一判分模型复判已有预测，用于检查判分模型敏感性。
- `scripts/matrix.sbatch`：较早的矩阵入口；使用前先确认它与当前正式协议一致。
- `scripts/finish_and_repair.sbatch`：历史恢复脚本，包含补缺、打补丁和强制切换提交等状态修改。它不能作为普通补实验入口，也不能未经逐行审查直接重跑。
- `scripts/judge_all.sh`：为已有预测补做判分和打分；它依赖登录节点上的模型代理。

例：

```bash
sbatch scripts/matrix_cluster.sbatch \
  --cohort <cohort> \
  --task goal \
  --repeats 3 \
  --jobs <bounded-concurrency> \
  --conditions <comma-separated-systems>
```

实际参数必须来自已写明的实验问题和冻结协议，不能为了“多跑一点”临时扩张条件。提交前至少写清：要检验的主张、比较对象、独立样本单位、重复次数、解码设置、主要指标，以及什么结果会改变论文。

### Prompt-matched router 对照

`scripts/prompt_matched_ablation_cluster.sbatch` 运行四个条件：Sol 短提示词、Terra ledger-only、Sol ledger-only 和完整 Ledger Router。正式 held-out 模式仍要求 34 篇最终人类签字数据和 3 次技术重复；当前锁未满足时，编译器会停止。

等待人类复核期间，可以运行预先冻结的开发集工程 pilot：

```bash
sbatch scripts/prompt_matched_ablation_cluster.sbatch \
  --protocol ideas/jcim_prompt_matched_development_pilot_20260928.json \
  --dataset-split development \
  --repeats 1 \
  --jobs 8
```

该 pilot 使用锁定的 10 篇开发论文、每篇三条记录，共 40 个按论文阻塞的 condition 单元。计划和评估文件会写明 `analysis_role=engineering_pilot`、`claim_eligible=false`。它只检查执行链、描述性方向、成本和正式实验资源需求，不能支持 held-out 能力或 router 优越性主张，也不能替代最终盲标后的正式实验。

## 4. 模型访问方式

本项目使用 OpenAI 官方订阅凭据经 CLIProxyAPI 反代。禁止将实验切到 OpenRouter，也不要用 OpenRouter 的折扣价替代项目冻结的官方价格。

计算节点不能直接访问外网。现有集群脚本的工作方式是：

1. CLIProxyAPI 运行在登录节点；同一凭据只保留一个代理实例。
2. Slurm 作业从计算节点通过 SSH 本地端口转发访问登录节点代理。
3. 正式任务启动前，先确认代理端口和模型列表可达，再对实验所需的模型做连续两轮完整探针。
4. 探针失败属于服务商或凭据状态问题，不得写成化学判断，也不能通过切换到 OpenRouter“补齐”结果。

`scripts/matrix_cluster.sbatch` 已实现登录节点转发和运行前检查。若新实验能复用它，不再另写一套代理启动逻辑。真实 key 只在运行时环境文件中出现，结果目录中的环境文件不得提交。

## 5. 提交前最小检查

这些检查各自会改变是否提交或怎样解释结果：

1. 确认本地和集群 checkout 的提交号；若不同，不提交。
2. 确认目标数据集、truth 和分析脚本属于同一冻结版本；若不同，先解决版本错配。
3. 确认 `sinfo` 中目标分区存在，资源请求没有超过分区限制；若不满足，调整资源申请。
4. 确认虚拟环境入口能运行项目的最小命令；若失败，单独修复环境，不在正式作业里临时安装。
5. 确认 CLIProxyAPI 只有预期实例且所需模型连续两轮探针通过；若失败，不发正式任务。
6. 先用一个样本验证命令、输出目录和判分链路；通过后再提交完整矩阵。

不要把时间花在与主张无关的覆盖率、格式化或无消费者的校验文件上。

## 6. 结果回收和论文证据

每个正式运行至少保留：

- 提交时的 Git commit、命令和 Slurm job ID；
- Slurm 标准输出/错误和实际退出码；
- 原始预测、provider failure 记录和判分输出；
- 每个系统/重复的 score 文件；
- 汇总比较表及其生成脚本；
- 运行期间实际使用的模型名、解码设置和冻结价格卡。

`results/` 中出现文件不等于实验完成。只有样本覆盖完整、provider failure 与化学决策分开、判分可复算、预定分析能从原始结果重建时，才可以把数值写进论文。

## 7. 来源和时效

- 集群教程：Ting Hiu Yu, “使用我们的 Slurm 集群”, 2026-03-01, `https://blog.thy.icu/posts/usingslurm/usingslurm/`（CC BY-NC-SA 4.0；本文件仅归纳与项目有关的操作信息）。
- Slurm 官方用户指南：`https://slurm.schedmd.com/quickstart.html`。

本说明记录的是 2026-09-28 能确认的状态。主机地址、分区、模块和账户政策若以后变化，以管理员和 `sinfo`/`module avail` 的当前输出为准；项目的实验定义与证据要求仍以仓库中的正式协议和当前论文为准。

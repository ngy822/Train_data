# 三轴原始数据采集

打开 TrainData.sln。源为 LNG1206/LNG0312 的本地副本，控制目标沿用源工程的 5.135.119.211.1.1、PLC 端口 851。交付的是可重建的源码及匹配的 TMC。本目录没有可自动部署的启动工程。已用 VS2019 + TwinCAT XAE 3.1.4024 对 Release / TwinCAT RT (x64) 离线重编译。控制器的实际平台、负载、驱动反馈刷新率和联锁动作仍需在设备上确认。

## 哪些量要记录

| CSV 列 | PLC 源 | 原始单位或含义 |
|---|---|---|
| time_s | F_GetTaskTime() 的周期计划起始时刻，减去第一行时刻 | s |
| pos_AC | axis2.NcToPlc.ActPos | AC 编码器工程坐标，deg |
| pos_AF | axis3.NcToPlc.ActPos | AF 编码器工程坐标，deg |
| pos_BD | axis1.NcToPlc.ActPos | 电缸编码器工程坐标，mm |
| current_AC / AF / BD | MAIN.TrainIqAC / TrainIqAF / TrainIqBD | 有符号 INT 原码；现场按实际电流 PDO 确认量纲和缩放 |
| torque_AC / AF / BD | 各轴 NcToPlc.ActTorque | 额定电机力矩的百分数，带符号。NC 已对 0x6077 应用 0.1 缩放，100 表示 100% |
| motor_torque_AC_Nm | torque_AC × 11.5 / 100 | AC 电机轴力矩，N·m |
| motor_torque_AF_Nm | torque_AF × 2.39 / 100 | AF 电机轴力矩，N·m |
| motor_torque_BD_Nm | torque_BD × 2.39 / 100 | BD 电机轴力矩，N·m |
| equiv_force_BD_N | motor_torque_BD_Nm × 2π / 0.0025 | BD 理想等效轴向力，N，沿用电机反馈符号 |
| equiv_torque_AC_Nm | motor_torque_AC_Nm × 800 | AC 输出端理想等效力矩，N·m，沿用电机反馈符号 |
| equiv_torque_AF_Nm | motor_torque_AF_Nm × 800 | AF 输出端理想等效力矩，N·m，沿用电机反馈符号 |

正式力矩采集使用默认值 `MAIN.Train.iqMapped=FALSE`。导出文件位于 `torque_raw`，共 13 列，依次为时间、三轴位置、三轴力矩百分数、三轴电机力矩、BD 等效轴向力、AC 等效输出力矩、AF 等效输出力矩。每组三轴的顺序均为 AC、AF、BD。额定力矩取自电机铭牌。现场可对照驱动器的电机配置及转矩监视值核验换算基准。

AC、AF 的减速比均为 800∶1，按效率 η=1 折算输出端等效驱动力矩。AC 的 100% 力矩对应电机轴 11.5 N·m 和输出端 9200 N·m，AF 的 100% 对应电机轴 2.39 N·m 和输出端 1912 N·m。三轴等效驱动力均包含传动损耗和旋转惯量对应的驱动需求，模型通过摩擦项和等效惯量描述这些影响。

BD 电机经 4∶1 减速箱驱动 10 mm 导程丝杠，电机每转对应 2.5 mm。按效率 η=1 和虚功关系折算，BD 的 100% 力矩对应 2.39 N·m 和约 6007 N。三轴等效驱动力均沿用电机反馈符号。现场记录正电机力矩与 AC、AF 编码器增大方向及 BD 伸长方向的对应关系，后续统一到模型广义力方向。

已确认 AC、AF 编码器工程坐标变化 1° 对应机构输出轴变化 1°，BD 工程坐标变化 1 对应长度变化 1 mm。CSV 按这些工程单位直接保存位置，后续求导得到 AC、AF 的 °/s 和 BD 的 mm/s，AC、AF 位置和速度的比例为 1。进入动力学预处理时将角度转为 rad、长度转为 m，同时应用坐标方向和固定偏置。源程序中 AC 角为 90° − (pos_AC − 21.5°)，BD 中心距为 pos_BD + 1010 mm，AF 杆绝对角仍需核对安装偏置。

若以后另行采集电流，三路 Iq 输入需按驱动器实际有符号 PDO 核对位宽、单位、缩放并完成映射。验证后在启动试次前令 `iqMapped=TRUE`，导出到 `current_raw`，保留原有电流列并追加相同的六列换算量，共 16 列。当前训练脚本按电流列读取，力矩 CSV 留给后续单独的数据处理。

## 时序与控制

本副本的 PLC、NC SAF 均配置为 1 ms，PLC 实例上下文及算法 Ts 同步改为 1 ms。原工程上述周期是 2 ms，NC SVB 的 10 ms 规划周期保持原配置。SAF 在周期开始处理 I/O。每个 PLC 扫描一次性复制三轴同一过程映像的反馈；F_GetTaskTime 为计划任务时标。CSV 的 1 ms 间距不能据此证明每台从站都有一组新的物理测量。现场需核对 EtherCAT 周期/同步配置、驱动反馈更新时间、任务执行余量和丢周期计数。采集期间时标跳变会使本次轨迹失效。原程序按周期运行的控制和滤波在 1 ms 下也需重新验收。

运动入口在 MAIN 的 T1 机构学限位之前。手动模式仍用于初始姿态定位，原力控模式在这个专用副本中提供外部给定许可。该模式下速度由试验轨迹产生，等待开始、完成和中止时目标速度为零。三轴继续经过原 CAF/CE-HI、限速、加减速、抱闸、软限位和最终给定检查。自动轨迹期间在原碰撞检测姿态、阈值和阀状态条件下也可触发碰撞保护，碰撞时自动命令保持。Yaw 的试验速度为零，外部给定仍按原四轴使能链处理；从试验开始底盘实际位置偏移超过 0.1° 将废弃该条数据。

## 一次试验的操作

若目标机已在运行这个 TrainData 采集版本，本次更新在上位机导出时生效，可以直接从第 1 步开始。首次使用这个采集工程时，在设备停机并具备现场切换条件后，用 VS2019 + TwinCAT XAE 打开 `TrainData.sln`，选择并核对实际目标 AMS Net ID，生成解决方案。首次部署按现场流程激活已核对的配置，进入 TwinCAT Run，登录 PLC（Login）、按需下载，再启动 PLC（Start）。在线 Watch 能看到 `MAIN.Train.state` 后开始准备试次。普通 PLC 运行与一条试验轨迹的启动分开操作。

1. 在 XAE 核对目标与映射，确认设备已完成原有的位置基准、抱闸、急停和限位检查。在手动模式把三轴移至这条轨迹的中心附近，避开奇异位形和联杆干涉，保持同一载荷和工具状态。记录载荷、标定、轴正向及采集通道定义，供每次试验追溯。
2. 在 Watch 展开 MAIN.Train。填 trial=1…12；acLow、acHigh 为已确认的 AC 编码器安全区间（deg）；amp[1..3] 分别是 AC 角、AF 角、BD 行程的正幅值上界（deg、deg、mm）。默认幅值为零，程序拒绝启动。选用经过机械工作空间核验的中心和幅值。预检校验各轴参考包络以及速度/加速度保守上界，实际运行逐周期使用原闭链保护。它不代表已经对完整工作空间或参数可辨识性做过优化。
3. 保持 iqMapped=FALSE、abortRun=FALSE、start=FALSE、acknowledge=FALSE。按设备原流程完成使能、力传感器清零，进入原力控模式，由原程序办理抱闸和外部给定许可。确认四轴已静止、MAIN.bRunForce=TRUE、MAIN.TrainPermit=TRUE、state=0。在 Watch 用“写入值”将 start 从 FALSE 改为 TRUE，观察 state 后再写回 FALSE。FB 锁存 trial、当时的给定中心、三轴幅值和 Iq 确认状态。请通过设备正常输入满足联锁。普通试验中止可写 abortRun=TRUE，紧急情况使用设备急停。
4. 三轴共用 0.1 Hz 基频，每轴叠加前五个谐波，幅值按 1/k² 归一化，编号与轴号确定不同相位。先用 10 s 余弦包络进入，然后采集一个完整的 10 s 周期，再用 10 s 退出，最后等待静止 200 ms。按实际反馈留样，不用设定值代替。每次只执行一条；十二条试验可分别选择不同的安全中心和幅值。
5. state=2 且 count=10000 时运行下列导出命令。采集时数据只写 PLC 内存。导出程序用本机 Beckhoff TcAdsDll 读取冻结后的缓冲，验证前后试次一致、时间连续，并在本机 NTFS 目录生成 CSV。要求路由已建立，Windows Python 3.10 即可。该命令不写 PLC 运动变量。
6. 确认文件后，令 start=FALSE，脉冲 acknowledge，再复位；将 abortRun 复位后设置下一条试验。新试验覆盖 PLC 内存，PLC 断电也会丢失未导出的数据。导出器拒绝重复覆盖同一条文件。

~~~powershell
Set-Location 'G:\Project_File\LNG\model\Train_data'
& 'F:\conda_envs\Python310\python.exe' .\export_trial.py --net-id 5.135.119.211.1.1 --out .\recordings
~~~

使用目标机实际的 AMS Net ID。命令成功后会打印文件路径，如 `recordings/torque_raw/trial_01_<启动时标>.csv`。首条核对 13 列、10,000 行数据、首末时间 0.000 s 和 9.999 s。抽取同一行，用 AC 百分数乘 0.115、AF 和 BD 各乘 0.0239，对照三个电机力矩列，再用 AC 百分数乘 92.0、AF 百分数乘 19.12 对照两个输出端力矩列。若导出失败，先保持 state=2，核对 ADS 路由、851 端口和目录，修复后重试。每条成功保存后再按第 6 步确认，依次进行 trial=2…12。

state：0 等待；1 轨迹运行；4 等待停稳；2 完整且缓冲冻结；3 已拒绝或试验失效。reason：1 初始联锁、静止或中止输入；2 编号；3 幅值或位置包络；4 运行许可失效或主动中止；5 任务时间不连续；6 底盘偏移；7 实际或给定位置超出试验区间；8 未按时停稳；9 名义速度/加速度包络超过轴参数。state=3 的部分缓冲不导出为训练试次。定位联锁可同时检查 MAIN.bRunForce、bValidJ、bCEHI_GeoOK、bCollisionLatched 和各轴抱闸状态。

导出器执行上述单位及传动比换算。滤波、微分、归一化、模型坐标和广义力方向统一及 TCN 切窗在后续处理阶段执行。[论文方法（式 29 与 IV-A）](https://doi.org/10.1109/TIE.2024.3476977) · [Beckhoff 任务时标说明](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_system/3623060619.html)


## AF 小速度起步修复（2026-12-10）

采集周期 1 ms 时，AF 加速度上限 15°/s² 对应每周期速度增量 0.015°/s。此前位于加速度限制之后的 0.02°/s 归零会逐周期清掉起步速度，造成 AF 全程不动。现改为仅在目标 AF_Vraw_enc_s 接近零且给定速度很小时归零，以便非零轨迹目标从静止逐步加速。已通过 AF 正反向起步、小目标速度、停车及第 6 条轨迹的隔离给定积分检查，并完成 VS2019/TwinCAT RT x64 离线编译。

更新 PLC 后，在现场确认许可有效的条件下核对 MAIN.Train.vel[2]、MAIN.AF_Vraw_enc_s、MAIN.AF_Vcmd_enc_s、MAIN.AF_PosCmd_Enc 和 MAIN.AF_ActEnc是否形成连续响应。首次可选更小幅值进行运动检查。此前 AF 位置全程不变的数据缺少 AF 激励，正式三轴建模应使用修复后重新采集的数据。

# 本地执行服务

C07维护本地服务协议和ExecutionLease，FR37维护目标操作，FR39维护安装、签名与设备认证。Python依赖由根目录uv.lock维护。

`senly_device.application.create_application`接收NativeProtocol及输入适配器，`senly_device.server.serve`通过当前用户拥有的Unix socket目录提供本地服务。socket权限为0600，目录权限为0700，已有socket阻止重复启动。Windows传输适配及真实OS能力需要ENV05认证。

`Coordinator.bind`仅由可信身份及OS入口调用，renderer和扩展没有建立身份或发放租约的方法。会话观察函数每次输入重新读取当前员工、OS会话及目标。`NativeProtocol.execute`使用登记的Ed25519公钥验证原始消息字节，再使用C02公共Schema验证DeviceCommand和ExecutionLease。参数摘要由senly.contracts.signing.parameter_digest使用RFC8785 JCS生成，服务端签发接口由C04及FR37集成。既有动作和摘要保持原记录，新命令使用当前公共规则并取得新授权。

执行服务在输入前保存Unknown和原Run/Step归属，SQLite保存动作、设备输入资格、fence、撤销租约、停止结果和原生事件。每次新增输入都检查本地停止、当前会话、目标、期限、参数及持久输入资格。发送结果不明及适配器错误保留Unknown，重复请求读取原动作。Succeeded表示本地适配器取得原结果引用，源业务结果由FR37另行核查。

`SimulatedInputAdapter`明确标识SIMULATED，仅记录本地模拟输入次数和结果引用。生产采集、语音、输入、签名安装及设备认证保持NOT_RUN。当前固定IPC具有七项方法，getSessionStatus、stopInput及subscribeDeviceEvents已具备本地服务实现；采集及语音方法在对应能力尚未提供时明确拒绝，FR35/36负责接入获准适配器。

Native Messaging使用nativemessaging-ng1.3.3编码。安装程序登记固定host `com.senly.executor`，配置准确的扩展origin白名单。`python -m senly_device.native_host`由浏览器传入origin，安装环境提供SENLY_NATIVE_SOCKET及SENLY_NATIVE_ORIGINS。host通过本地socket使用单次HTTP请求，错误直接传播。浏览器安装和origin认证由FR39认证清单执行。

开发记录见[全程记录](../../docs/development/S008-C07.md)，针对性检查使用`uv run --frozen pytest tests/device --basetemp=.research_work/verification/S008-C07/pytest-final`。TMPDIR必须指向项目专用中间目录。

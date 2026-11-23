import type { ApplicationView } from "@senly/contracts/catalog";
import { Link } from "react-router";

export function WorkflowConfigurationBoundary({
  application,
  historyUrl,
}: {
  application: ApplicationView;
  historyUrl: string;
}) {
  return (
    <section className="panel panel-pad section-space">
      <div className="panel-head">
        <h2>运行边界与配置版本</h2>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>配置</th>
              <th>值 / 约束</th>
              <th>记录</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>流程文档</td>
              <td>
                {application.definition.workflow_revision_ref ?? "尚未保存"}
              </td>
              <td>应用版本 {application.version}</td>
            </tr>
            <tr>
              <td>业务幂等键</td>
              <td>由执行业务动作时登记</td>
              <td>不同 Attempt 沿用同一业务对象</td>
            </tr>
            <tr>
              <td>环境与凭证</td>
              <td>企业凭证引用</td>
              <td>应用包仅保存变量声明</td>
            </tr>
            <tr>
              <td>人工输入</td>
              <td>产物版本、接收人、有效期</td>
              <td>改写产物生成新版本</td>
            </tr>
            <tr>
              <td>追踪字段</td>
              <td>Run → Node → Tool Call → Attempt</td>
              <td>失败、降级与人工等待分别显示</td>
            </tr>
            <tr>
              <td>敏感内容</td>
              <td>按字段脱敏，仅授权组织读取</td>
              <td>历史记录保留发生时权限上下文</td>
            </tr>
          </tbody>
        </table>
      </div>
      <Link className="button" to={historyUrl}>
        查看运行与人工记录
      </Link>
    </section>
  );
}

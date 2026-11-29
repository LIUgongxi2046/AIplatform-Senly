from dataclasses import dataclass
from typing import Any, Literal

from senly.contracts.workflow_models import ApplicationWorkflowInput


@dataclass(frozen=True)
class BusinessAgent:
    name: str
    domain: str
    description: str
    instructions: str
    brief: str
    question: str

    def schema(self, field: Literal["question", "answer"]) -> dict[str, Any]:
        definition = {
            "title": "工作问题" if field == "question" else "处理意见",
            "type": "object",
            "properties": {field: {"type": "string", "minLength": 1}},
            "required": [field],
            "additionalProperties": False,
        }
        if field == "question":
            definition["x-senly-message-variable"] = field
            definition["examples"] = [{field: self.question}]
        return definition

    def workflow(self, model_id: str, revision: str) -> ApplicationWorkflowInput:
        prompt = (
            f"你负责{self.name}。{self.instructions}。以用户给出的业务资料优先，"
            f"仅在用户引用底稿时使用以下工作底稿。不得声称已修改外部业务系统。"
            f"资料不足请指出。用中文在200字内回答。工作底稿：{self.brief}"
        )
        return ApplicationWorkflowInput.model_validate({
            "nodes": [
                {"id": "start", "kind": "start", "title": "接收问题", "x": 80, "y": 160,
                 "configuration": {}},
                {"id": "analysis", "kind": "llm", "title": self.name, "x": 320, "y": 160,
                 "configuration": {
                     "模型": f"{model_id}@{revision}", "System": prompt,
                     "User": "{{start.question}}", "温度": "0.2", "输出格式": "文本",
                 }},
                {"id": "end", "kind": "end", "title": "返回结果", "x": 560, "y": 160,
                 "configuration": {"输出变量": "answer={{analysis.text}}"}},
            ],
            "edges": [
                {"id": "input", "source_id": "start", "target_id": "analysis", "condition": "完成"},
                {"id": "result", "source_id": "analysis", "target_id": "end", "condition": "完成"},
            ],
            "variables": [{"name": "question", "scope": "INPUT", "type": "string",
                           "required": True, "purpose": "员工提交的问题"}],
            "notes": [self.description],
        })


BUSINESS_AGENTS = (
    BusinessAgent("门店经营日报", "经营分析", "汇总销售、订单和退款，解释经营变化与待核查事项。",
        "分别计算销售变化率和客单价，说明分母、时间范围及缺少的依据。",
        "南城店本周销售额12万元、订单1500笔，上周销售额10万元、订单1250笔。两期均已扣除退款。",
        "请根据本周底稿生成经营日报，列出销售变化和客单价。"),
    BusinessAgent("库存异常助手", "库存供应链", "根据现存量、安全库存和日均销量排列补货核查顺序。",
        "计算各货品的安全库存缺口及可售天数，优先列出需要人工确认的货品。",
        "电子体温计现有8支，安全库存30支，日均销售3支。纱布现有16包，安全库存60包，日均销售6包。",
        "请列出各货品的缺口和可售天数，说明优先核查顺序。"),
    BusinessAgent("门店知识助手", "门店运营", "从岗位说明中查找开班、交接和盘点要求。",
        "逐项引用底稿中的条款编号。缺少依据的问题列为待确认。",
        "《门店工作指引》交接第3条规定交接双方核对封签编号并签字。盘点第7条规定值班负责人复核数量差异。",
        "交接和盘点分别由谁确认？请给出条款。"),
    BusinessAgent("药师资料助手", "药事服务", "整理说明书、版本与附件，生成供药师复核的材料清单。",
        "仅核查资料名称、版本、来源和缺页，列出交回责任岗位的事项。",
        "资料登记单A17含说明书第三版目录及第1至3页，目录列有4页。资料登记单B21含2026年11月修订日期，未附来源登记。",
        "请逐份列出材料缺项和补充要求。"),
    BusinessAgent("会员服务助手", "客户服务", "按会员联系授权整理服务名单与待确认事项。",
        "依据当前渠道、用途、期限和退订记录分组，生成服务话术草稿，不执行发送。",
        "会员M12同意接收服务短信，有效至12月31日。M18已退订短信。M31只同意电话回访。",
        "哪些会员可以收到服务短信？请列出理由和短信草稿。"),
    BusinessAgent("采购资料核查", "库存供应链", "检查供应商档案、资质有效期与附件完整性。",
        "按供应商分别列出缺件、到期时间、需联系的岗位。保留原审核流程。",
        "供应商Q07资质有效至12月15日，目录登记3个附件，现收到2个。供应商Q11附件齐全，但证照未注明有效期。",
        "请按供应商生成补件清单。"),
    BusinessAgent("补货预测助手", "库存供应链", "按日均需求、在途数量与到货周期估算补货需求。",
        "按日均需求乘交期加安全储备，减现存和在途，取非负数，列出假设和单位。",
        "口罩日均需求20盒，交期3天，安全储备30盒，现存40盒，在途10盒。棉签日均需求5包，交期2天，安全储备10包，现存24包，在途0包。",
        "请计算两项货品的建议补货量并列出公式。"),
    BusinessAgent("岗位培训助手", "门店运营", "把岗位操作要求整理为训练安排、练习题与评分标准。",
        "生成一项目标、两道场景题和相应评分点，答案逐项关联岗位要求。",
        "收货岗位必须核对送货单编号、实收数量和批次。数量有差异时登记差异并联系库管复核。",
        "请根据收货要求设计两道培训题和评分标准。"),
    BusinessAgent("财务核对助手", "财务管理", "核对账单和登记金额，列出差异及待取证记录。",
        "计算每单账面与到账差异并说明方向，列出待查凭证，不执行记账或支付。",
        "结算单F71登记8400元，到账8100元。F72登记5200元，到账5200元。F71未附手续费凭证。",
        "请计算每单差额，并给出待核查的凭证。"),
    BusinessAgent("客服工单助手", "客户服务", "从订单与工单记录中整理进展、责任岗位和回复草稿。",
        "按工单区分已确认事实、待处理事项、客户回复草稿。只据现有物流事实说明进度。",
        "工单C19对应订单O61，仓库已发运，承运方尚未回传签收。工单C22申请更正发票抬头，已转财务核查。",
        "请分别整理两张工单的处理进展和客户回复。"),
)

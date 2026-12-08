Feature: 企业 Harness 控制与质量评估

  Scenario: BDD-FR40-A / BR31
    Given 应用已有 Active 修订且原运行已经固定该修订
    When 审核后的新修订以百分之十灰度启用并随后回滚
    Then 灰度中的新运行在第七轮前被终止
    And 原运行固定原修订且回滚后的新运行适用原 Active 修订

  Scenario: BDD-FR40-B / E8 / BR32 / BR33 / NFR18
    Given 未获得审批的写工具意图同时命中企业强制 Deny 和应用模板 Allow
    When 运行经过 PreToolUse
    Then 只产生一个拒绝裁决并保留对应 Run、Step 与不可变审计事件
    And 原参数没有变化且没有执行工具或再次调用模型

  Scenario: BDD-FR40-C / E7
    Given 草稿使用固定历史样本和工具观察执行离线回归
    When 回归含有阻断结果，或者应用尝试绑定空配置
    Then 发布被拒绝且可查询失败依据
    And 回归通过后提交人仍无法审核自己的修订

  Scenario: BDD-FR40-D / BR34
    Given 已终态运行命中在线评估规则但含有结构化凭据和联系方式
    When 在线任务异步评分、触及当日预算并由质量负责人审核低分样本
    Then 原运行终态保持一致且超限规则暂停抽样
    And 脱敏候选批复后生成新草稿且原数据集保持完整

  Scenario: BDD-FR40-UI01
    Given 开发者和管理员分别进入 J09 至 J11
    When 遇到版本冲突、强制规则及清理失败记录
    Then 保留草稿输入、展示强制标识与回收回执，并拒绝无权员工

  Scenario: BDD-FR40-UI02
    Given 开发者打开 J12 且质量负责人打开 J13
    When 固定观察回放并审批脱敏候选
    Then 显示步骤变化和数据集新草稿链接且刷新后可回读

async(originalPage)=>{
  const context=await originalPage.context().browser().newContext(),page=await context.newPage(),errors=[],checks=[];
  page.on('pageerror',error=>errors.push(error.message));
  const assert=(condition,message)=>{if(!condition)throw new Error(message);checks.push(message);};
  const visit=async id=>{await page.goto('http://127.0.0.1:4173/#'+id);await page.locator('#content[data-page="'+id+'"]').waitFor();};
  await page.setViewportSize({width:1440,height:1000});await visit('H01');
  assert(await page.locator('.brand-head .brand-character').count()===1,'侧栏使用角色头部裁切容器');
  assert(await page.locator('.brand-wordmark').getAttribute('alt')==='Senly','Logo 名称使用 Senly');
  const styles=await page.locator('.nav-link').evaluateAll(items=>items.slice(0,3).map(item=>{const s=getComputedStyle(item);return {border:s.borderWidth,radius:s.borderRadius,height:s.height};}));
  assert(styles[0].border===styles[2].border&&styles[0].height===styles[2].height,'新对话入口采用相同导航按钮规格');
  await visit('W02');assert(!(await page.locator('main').innerText()).includes('senly'),'对话品牌统一为 Senly');
  for(const id of ['Y16','Y17','Y18','Y19']){
    await visit(id);await page.locator('#lab-consent').check();await page.getByRole('button',{name:'授权并开始指导'}).click();
    assert(await page.locator('.desktop-annotation').count()===1,id+'提供屏幕标注');
    for(const width of [1440,960,390]){
      await page.setViewportSize({width,height:1000});
      await page.waitForFunction(()=>{const ring=document.querySelector('.annotation-ring');return ring&&Number(ring.getAttribute('width'))>0;});
      const geometry=await page.evaluate(()=>{const t=document.querySelector('.guide-highlight').getBoundingClientRect(),r=document.querySelector('.annotation-ring').getBoundingClientRect(),a=document.querySelector('.annotation-label').getBoundingClientRect(),p=document.querySelector('.simulated-app').getBoundingClientRect();return {target:Math.abs(t.top-r.top)<5&&Math.abs(t.left-r.left)<5,label:a.left>=p.left&&a.right<=p.right+1,overflow:document.documentElement.scrollWidth>innerWidth+1};});
      assert(geometry.target&&geometry.label&&!geometry.overflow,id+' 标注定位 '+width);
    }
    await page.getByRole('button',{name:'我已完成，继续'}).click();assert(await page.locator('.annotation-number').innerText()==='2',id+'标注随步骤更新');
    await page.getByRole('button',{name:'停止指导',exact:true}).click();assert(await page.locator('.desktop-annotation').count()===0,id+'停止后移除标注');
  }
  await page.setViewportSize({width:1440,height:1000});await visit('K11');
  assert(await page.locator('#note-backlinks button').count()>=2,'反向链接来源正确');
  await page.locator('#note-reading .note-link').first().click();assert((await page.locator('.vault-tabs').innerText()).includes('经营指标口径'),'知识双链打开目标文件');
  await page.locator('#note-editor .cm-content').fill('# 指标说明\n\n## 统计范围\n\n按门店自然日核对。\n\n[[门店运营手册]]');
  assert((await page.locator('#note-reading').innerText()).includes('按门店自然日核对'),'Markdown 分栏同步更新');
  await page.getByRole('button',{name:'保存版本',exact:true}).click();await page.reload();await page.locator('#note-editor').waitFor();
  await page.locator('[data-note-id="metrics"]').first().click();assert((await page.locator('#note-editor').innerText()).includes('按门店自然日核对'),'知识文件刷新后保留');
  await page.getByRole('button',{name:'阅读',exact:true}).click();assert(!await page.locator('#note-editor').isVisible(),'阅读模式隐藏编辑面板');
  await page.getByRole('button',{name:'分栏',exact:true}).click();await page.getByRole('button',{name:'新建',exact:true}).click();await page.locator('#note-title-form input').fill('运营检查记录');await page.locator('#note-title-form button').click();assert((await page.locator('.vault-tabs').innerText()).includes('运营检查记录'),'创建知识文件');
  await page.getByRole('button',{name:'移至回收站',exact:true}).click();await page.getByRole('button',{name:'确认移动'}).click();await page.getByRole('button',{name:'回收站',exact:true}).click();await page.locator('[data-note-untrash]').click();assert(await page.locator('.vault-tree').getByText('运营检查记录',{exact:true}).count()===1,'回收站恢复知识文件');
  await visit('F02');assert(await page.locator('[data-wf-add]').count()===29,'节点库提供 29 种可配置节点');
  await page.locator('[data-wf-add="http-request"]').click();await page.locator('#wf-node-config input[name="URL"]').fill('https://erp.example.com/api/inventory');await page.getByRole('button',{name:'应用配置',exact:true}).click();
  assert(await page.evaluate(()=>WorkflowStudio.node().properties.config.URL)==='https://erp.example.com/api/inventory','节点专属配置生效');
  await page.getByRole('button',{name:'运行调试',exact:true}).click();assert((await page.locator('#wf-debug-output').innerText()).includes('尚未连接'),'未连接节点阻止全流程调试');
  await page.getByRole('button',{name:'删除',exact:true}).click();await page.getByRole('button',{name:'运行调试',exact:true}).click();assert((await page.locator('#wf-debug-output').innerText()).includes('等待人工输入'),'流程调试呈现人工等待');
  await visit('F13');await page.locator('#wf-human-form textarea[name="reason"]').fill('经营口径与资料版本一致');await page.getByRole('button',{name:'确认处理',exact:true}).click();await page.locator('#content[data-page="F10"]').waitFor();assert((await page.locator('main').innerText()).includes('调试完成'),'人工确认关联原 Run');
  await visit('F06');await page.getByRole('button',{name:'保存命名版本'}).click();await page.locator('#wf-version-form input').fill('v2.6.0');await page.locator('#wf-version-form button').click();assert((await page.locator('.version-card').innerText()).includes('v2.6.0'),'流程命名版本保存');
  await page.locator('[data-wf-version-edit]').click();await page.locator('#wf-version-edit-form textarea').fill('已复核经营指标引用');await page.locator('#wf-version-edit-form button').click();assert((await page.locator('.version-card').innerText()).includes('已复核经营指标引用'),'流程版本说明可编辑');
  await page.locator('[data-wf-version-compare]').click();assert(await page.locator('dialog pre').count()===2,'流程版本比较展示两份图数据');await page.getByRole('button',{name:'关闭',exact:true}).click();
  await visit('F11');await page.getByRole('button',{name:'导入 DSL',exact:true}).click();assert((await page.locator('#wf-dsl-status').innerText()).includes('已导入'),'YAML DSL 读取并导入');
  await visit('F09');await page.locator('#studio-config-form input[name="变量名称"]').fill('region');await page.locator('#studio-config-form button').click();await page.reload();await page.locator('#studio-config-form').waitFor();assert(await page.locator('input[name="变量名称"]').inputValue()==='region','变量配置持久保存');
  assert((await page.locator('#studio-table').innerText()).includes('region'),'变量配置同步目录记录');
  await visit('T05');await page.locator('.swagger-ui .opblock').first().waitFor();assert(await page.locator('.swagger-ui .opblock').count()===3,'OpenAPI 文档展示三个接口');
  await visit('T02');assert(await page.locator('#api-schema-editor .cm-editor').count()===1,'接口定义提供 JSON 编辑器');await page.getByRole('button',{name:'保存定义',exact:true}).click();assert((await page.locator('#api-schema-status').innerText()).includes('已保存'),'OpenAPI 定义保存');
  await visit('T06');await page.getByRole('button',{name:'发送请求'}).click();assert((await page.locator('#api-response').innerText()).includes('86420'),'接口调试展示响应字段');
  await page.locator('select[name="condition"]').selectOption('权限拒绝');await page.getByRole('button',{name:'发送请求'}).click();assert((await page.locator('#api-response').innerText()).includes('403'),'接口权限拒绝状态');
  await visit('T08');await page.locator('[data-mcp-tab="Resources"]').click();await page.locator('[data-mcp-use]').first().click();assert((await page.locator('dialog').innerText()).includes('GZ-TH-0248'),'MCP Resource 读取');await page.getByRole('button',{name:'关闭',exact:true}).click();
  await visit('T09');await page.getByRole('button',{name:'执行调用'}).click();assert((await page.locator('#mcp-response').innerText()).includes('tools/call'),'MCP JSON-RPC 请求与结果');
  await page.locator('#mcp-tool').selectOption('create_replenishment_draft');await page.getByRole('button',{name:'执行调用'}).click();assert((await page.locator('#mcp-response').innerText()).includes('需要确认'),'写入工具需要确认范围');await page.locator('#mcp-write-consent').check();await page.getByRole('button',{name:'执行调用'}).click();assert((await page.locator('#mcp-response').innerText()).includes('DRAFT-1108'),'MCP 草稿结果展示');
  await visit('J07');const first=await page.locator('#studio-table tbody tr').first().innerText();await page.locator('[data-studio-page="2"]').click();assert(await page.locator('#studio-table tbody tr').first().innerText()!==first,'新增管理列表分页有效');await page.locator('[data-studio-row]').first().click();await page.locator('#studio-record-form input[name="field-4"]').fill('已标注');await page.locator('#studio-record-form button').click();assert((await page.locator('#studio-table tbody tr').first().innerText()).includes('已标注'),'列表记录可编辑');
  await visit('N13');assert(await page.locator('#lineage-graph svg').count()>0,'对象关系图可渲染');
  await visit('B25');assert(await page.locator('input[name="原始断言总数"]').getAttribute('readonly')!==null,'验收原始分母保持只读');assert(await page.locator('[data-action="studio-add-row"]').count()===0,'验收样本固定范围');
  await visit('F02');await page.locator('[data-wf-add="code"]').click();assert(await page.locator('.node-code-editor .cm-editor').count()===1,'代码节点使用 CodeMirror 编辑器');
  await page.locator('.node-code-editor .cm-content').fill('function main() { return {count: 36}; }');await page.getByRole('button',{name:'应用配置',exact:true}).click();assert(await page.evaluate(()=>WorkflowStudio.node().properties.config.代码)==='function main() { return {count: 36}; }','代码节点正文保存');
  await visit('L09');await page.locator('#merged-body').fill('# 合并资料\n\n运营主管复核记录');await page.locator('#recovery-form button').click();await visit('K11');await page.locator('[data-note-id="operations"]').first().click();assert((await page.locator('#note-editor').innerText()).includes('运营主管复核记录'),'冲突合并写入知识正文');
  assert(errors.length===0,'浏览器交互没有错误：'+errors.join('；'));await context.close();return {checks,errors,visual_screenshot_review:false};
}

async (originalPage) => {
  const context=await originalPage.context().browser().newContext(),page=await context.newPage();
  const errors=[],checks=[];
  page.on('pageerror',error=>errors.push(error.message));
  const assert=(condition,message)=>{if(!condition)throw new Error(message);};
  await page.goto('http://127.0.0.1:4173/');await page.reload();
  const ids=['H01','E01','U01','V01','B06','B15','O05','I18','Q04','M11','J04','P02','W04'];
  for(const width of [1440,960,390]){
    await page.setViewportSize({width,height:1000});
    for(const id of ids){
      await page.goto('http://127.0.0.1:4173/#'+id);
      await page.locator('#content[data-page="'+id+'"]').waitFor();
      const result=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,charts:charts.map(c=>({type:c.config.type,label:c.data.datasets[0].label,values:c.data.datasets[0].data})),text:document.querySelector('main').innerText}));
      assert(!result.overflow,id+'横向尺寸');
      if(id==='U01')assert(result.charts[0].values.reduce((a,b)=>a+b,0)===12680,'日费用合计与总费用一致');
      if(id==='J04')assert(result.charts[0].values.reduce((a,b)=>a+b,0)===120,'评估样本合计一致');
      if(id==='Q04')assert(result.charts[0].values.reduce((a,b)=>a+b,0)===16,'召回门店合计一致');
      if(id==='P02')assert(result.text.includes('专业用途')&&!result.text.includes('净销售额'),'药师检索使用专业资料内容');
      if(id==='W04')assert(result.text.includes('每日营业结束后'),'引用原文可阅读');
      checks.push({id,width,overflow:result.overflow,charts:result.charts});
    }
  }
  await page.setViewportSize({width:1440,height:1000});
  await page.goto('http://127.0.0.1:4173/#R01');
  await page.getByRole('searchbox',{name:'搜索记录'}).fill('不存在的业务编号');
  assert(await page.locator('.empty').isVisible(),'搜索无匹配反馈');
  await page.getByRole('button',{name:'清除筛选'}).click();
  assert(await page.locator('tbody tr').count()===8,'清除后恢复列表');
  await page.goto('http://127.0.0.1:4173/#I07');
  await page.getByRole('button',{name:'提交单据',exact:true}).first().click();
  assert(!await page.locator('dialog').isVisible(),'没有依据时禁止提交');
  await page.goto('http://127.0.0.1:4173/#P02');
  await page.getByRole('button',{name:'查询资料',exact:true}).click();
  await page.getByRole('link',{name:'专业复核',exact:true}).click();
  await page.waitForURL('**/#P03');
  await page.locator('#content[data-page="P03"]').waitFor();
  assert((await page.locator('main').innerText()).includes('资料版本核查'),'专业用途传入复核');
  await page.goto('http://127.0.0.1:4173/#H01');
  assert(errors.length===0,'浏览器脚本错误');
  await context.close();return {viewport_checks:checks,interactions:['图表业务单位与合计','原文阅读','专业检索与复核用途传递','搜索无匹配与清除','必填依据检查'],errors};
}

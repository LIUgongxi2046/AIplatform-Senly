async originalPage => {
  const context=await originalPage.context().browser().newContext();
  const page=await context.newPage(),checks=[],errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const assert=(condition,message)=>{if(!condition)throw new Error(message);checks.push(message);};
  await page.goto('http://127.0.0.1:4173/#K11');
  await page.locator('.vault-layout').waitFor();
  assert(await page.locator('.vault-tree [data-note-id]').count()===25,'新会话显示 25 份资料');
  assert((await page.locator('#note-reading').innerText()).includes('ERP-20261108-0845'),'未编辑的预置手册采用完整正文');
  await page.locator('[data-action="note-rename"]').click();
  await page.locator('#note-title-form [name="title"]').fill('门店运营手册 · 区域审阅');
  await page.locator('#note-title-form button[type="submit"]').click();
  await page.locator('#note-editor .cm-content').fill('# 门店运营手册 · 区域审阅\n\n区域负责人已完成 11 月工作资料复核。');
  await page.locator('#note-properties-form [name="folder"]').fill('区域审阅');
  await page.locator('#note-properties-form button[type="submit"]').click();
  await page.reload();await page.locator('.vault-layout').waitFor();
  assert((await page.locator('.vault-tabs').innerText()).includes('区域审阅'),'用户重命名刷新后保留');
  assert((await page.locator('#note-reading').innerText()).includes('区域负责人已完成'),'用户正文刷新后保留');
  assert(await page.locator('#note-properties-form [name="folder"]').inputValue()==='区域审阅','用户文件夹属性刷新后保留');
  await page.locator('[data-action="note-delete"]').click();
  await page.locator('[data-action="note-delete-confirm"]').click();
  await page.reload();await page.locator('.vault-layout').waitFor();
  assert(await page.locator('.vault-tree [data-note-id="operations"]').count()===0,'回收站文件没有重新加入目录');
  await page.locator('[data-action="note-trash"]').click();
  assert((await page.locator('#dialog-content').innerText()).includes('区域审阅'),'回收站保留用户修改');
  assert(errors.length===0,'知识编辑没有脚本错误');
  await context.close();return {checks,errors};
}

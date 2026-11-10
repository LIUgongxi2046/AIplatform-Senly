import argparse
import base64
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup
from markdown import Markdown
from PIL import Image


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_reference(root, document, value):
    url = urlsplit(value)
    if url.scheme or url.netloc or not url.path:
        return
    file = (document.parent / unquote(url.path)).resolve()
    require(file.is_relative_to(root), '引用超出项目目录 ' + value)
    require(file.is_file(), '引用文件不存在 ' + value)


def main():
    parser = argparse.ArgumentParser(description='核查当前PRD、页面映射、源码及截图')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--scope', choices=['prd', 'all'], default='all')
    args = parser.parse_args()
    root = args.root.resolve()
    design = root / 'design'
    baseline = json.loads((design / 'prd-prototype-baseline.json').read_text())
    capture = json.loads((design / 'ui-v10-capture.json').read_text())
    prd = design / 'PRD.md'
    text = prd.read_text()
    with (design / 'prd-prototype-map.csv').open(encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    pages = {page['screen_id']: page for page in capture['pages']}
    ids = [row['screen_id'] for row in rows]
    require(len(set(ids)) == len(rows), '页面编号重复')
    require(set(ids) == set(pages), '页面映射与截图目录不一致')
    require(len(rows) == baseline['page_count'] == capture['page_count'], '页面数量不一致')
    require(len({row['module'] for row in rows}) == baseline['module_count'], '目录分类数量不一致')
    frs = {'FR' + str(number).zfill(2) for number in range(1, 40)}
    headings = set(re.findall(r'^### 8\.\d+ (FR\d{2}) ', text, re.MULTILINE))
    require(headings == frs, '功能章节缺失或编号不一致')
    active = frs - set(baseline['inactive_frs'])
    require({row['primary_fr'] for row in rows} == active, '主责功能覆盖不一致')
    associations = 0
    for row in rows:
        page = pages[row['screen_id']]
        refs = {row['primary_fr']} | {item for item in row['supporting_frs'].split(';') if item}
        require(refs <= frs, '需求编号无效 ' + row['screen_id'])
        require(row['primary_fr'] == page['primary_fr'], '主责功能不一致 ' + row['screen_id'])
        require(refs == {page['primary_fr']} | set(page['supporting_frs']), '协同功能不一致 ' + row['screen_id'])
        require(row['route'] == page['route'], '对象地址不一致 ' + row['screen_id'])
        require(row['screenshot'] == page['screenshot']['path'], '截图路径不一致 ' + row['screen_id'])
        for key in ['ui_bdd', 'production_bdd']:
            require(row[key] and all(item in text for item in row[key].split(';')), '验收编号不存在 ' + row['screen_id'])
        associations += len(refs)
    require(associations == baseline['page_fr_associations'], '页面与功能关系数量不一致')
    bdds = set(re.findall(r'BDD-FR\d{2}-[A-Z](?![A-Z0-9])', text))
    require(len(bdds) == baseline['production_bdd_count'], '业务BDD数量不一致')
    for name, digest in baseline['source_sha256'].items():
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, '源码校验值不一致 ' + name)
    portable = root / baseline['portable_path']
    require(hashlib.sha256(portable.read_bytes()).hexdigest() == baseline['portable_sha256'], '单文件稿校验值不一致')
    legacy_name = '\u5927\u53c2\u6797'
    for file in (root / baseline['prototype_path']).rglob('*'):
        if file.is_file() and file.suffix in {'.html', '.js', '.json', '.md', '.css', '.csv'}:
            require(legacy_name not in file.read_text(), '企业名称不一致 ' + str(file.relative_to(root)))
    require(legacy_name not in portable.read_text(), '单文件稿企业名称不一致')
    screenshots = [page['screenshot'] for page in capture['pages']] + capture['supplementary']
    require(len(screenshots) == baseline['screenshot_count'], '截图数量不一致')
    for screenshot in screenshots:
        file = design / screenshot['path']
        require(hashlib.sha256(file.read_bytes()).hexdigest() == screenshot['sha256'], '截图校验值不一致 ' + screenshot['id'])
        with Image.open(file) as image:
            require(image.size == (screenshot['width'], screenshot['height']), '截图尺寸不一致 ' + screenshot['id'])
            image.verify()
    html = Markdown(extensions=['tables', 'fenced_code', 'md_in_html']).convert(text)
    document = BeautifulSoup(html, 'html.parser')
    for heading in document.find_all('h3'):
        if not re.match(r'8\.(?:[1-9]|[12]\d|3\d) FR\d{2} ', heading.get_text()):
            continue
        dimensions = {row.find('td').get_text().strip() for row in heading.find_next('table').find_all('tr') if row.find('td')}
        require({'功能与场景', '触发与前置', '输入与输出', '状态与完成', '职责与交接', '验收与证据', '业务逻辑', '交互细节', '异常处理'} <= dimensions, '功能描述维度不完整 ' + heading.get_text())
        images = []
        for element in heading.find_next_siblings():
            if element.name == 'h3':
                break
            images.extend(element.find_all('img'))
        require(images, '功能缺少截图 ' + heading.get_text())
    for element in document.select('a[href],img[src]'):
        validate_reference(root, prd, element.get('href') or element.get('src'))
    guide_images = 0
    if args.scope == 'all':
        guide = root / 'docs/Senly_产品功能说明书.html'
        guide_text = guide.read_text()
        guide_document = BeautifulSoup(guide_text, 'html.parser')
        require('V1.7.0' in guide_text, '说明书需求版本不一致')
        require('269' not in guide_document.get_text(), '说明书页面数量不一致')
        require('ui/p0-html' not in guide_text, '说明书原型入口不一致')
        for feature in guide_document.select('article.feature'):
            require(feature.select('img'), '说明书功能缺少截图 ' + feature['id'])
        for element in guide_document.select('a[href],img[src]'):
            validate_reference(root, guide, element.get('href') or element.get('src'))
        guide_images = len(guide_document.select('figure.ui-screenshot img'))
        require(guide_images > 0, '说明书没有页面截图')
        screenshot_index = {screenshot['id']: screenshot for screenshot in screenshots}
        for figure in guide_document.select('figure.ui-screenshot'):
            identifier = figure.find('h4').get_text().split(' · ')[0]
            source = figure.find('img')['src']
            require(source.startswith('data:image/png;base64,'), '说明书截图没有内嵌 ' + identifier)
            data = base64.b64decode(source.split(',', 1)[1], validate=True)
            require(hashlib.sha256(data).hexdigest() == screenshot_index[identifier]['sha256'], '说明书截图与当前页面不一致 ' + identifier)
    print(json.dumps({
        'status': 'PASS',
        'scope': args.scope,
        'pages': len(rows),
        'directory_categories': baseline['module_count'],
        'functional_requirements': len(frs),
        'active_functional_requirements': len(active),
        'page_fr_associations': associations,
        'production_bdds': len(bdds),
        'source_files': len(baseline['source_sha256']),
        'screenshots': len(screenshots),
        'prd_screenshot_references': len(document.select('img[src*="assets/ui-v10/"]')),
        'guide_screenshots': guide_images,
        'business_acceptance': 'NOT_RUN',
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

import csv
import hashlib
import json
import re
from graphlib import TopologicalSorter
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

root = Path(__file__).resolve().parents[1]
parser = MarkdownIt('commonmark').enable('table')
names = ['AGENTS.md', 'planning/完成目标.md', 'planning/implementation-tasks.md', 'planning/验收映射.md', 'docs/development/index.md', 'planning/规划验证记录.md']
tables = {}
hashes = {}
local_links = 0
for name in names:
    file = root / name
    content = file.read_text()
    hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    assert not re.search('[\u6808\u843d\u6b7b\u62c6\u504f]|\u5951\u7ea6', content), name
    assert all(line == line.rstrip() for line in content.splitlines()), name
    assert content.endswith('\n'), name
    tokens = parser.parse(content)
    tables[name] = []
    rows = None
    row = None
    for token in tokens:
        if token.type == 'table_open':
            rows = []
        elif token.type == 'tr_open':
            row = []
        elif token.type == 'inline' and row is not None:
            row.append(token.content)
        elif token.type == 'tr_close':
            rows.append(row)
            row = None
        elif token.type == 'table_close':
            assert len(set(rows[0])) == len(rows[0]), name
            tables[name].append([dict(zip(rows[0], values, strict=True)) for values in rows[1:]])
            rows = None
        for child in token.children or []:
            if child.type == 'link_open':
                link = urlsplit(child.attrGet('href'))
                if not link.scheme and link.path:
                    assert (file.parent / unquote(link.path)).is_file(), child.attrGet('href')
                    local_links += 1

plan = (root / 'planning/implementation-tasks.md').read_text()
tasks = [row for table in tables['planning/implementation-tasks.md'] for row in table if 'task_id' in row and 'state' in row]
by_id = {task['task_id']: task for task in tasks}
assert len(by_id) == len(tasks) == 59
assert all(task['state'] in {'TODO', 'IN_PROGRESS', 'IMPLEMENTED', 'ACCEPTED', 'BLOCKED'} for task in tasks)
graph = {}
for task in tasks:
    identifier = task['task_id']
    dependencies = [] if task['depends_on'] == 'NONE' else task['depends_on'].split(',')
    assert set(dependencies) <= by_id.keys(), identifier
    assert identifier not in dependencies
    graph[identifier] = dependencies
    for environment in task.get('ENV', 'NONE').split(','):
        assert environment == 'NONE' or environment in by_id, identifier
order = list(TopologicalSorter(graph).static_order())
assert len(order) == len(tasks)

features = {task['FR']: task for task in tasks if 'FR' in task}
assert set(features) == {f'FR{number:02d}' for number in range(1, 40)}
assert {task['WP'] for task in features.values()} == {f'WP{number:02d}' for number in range(1, 13)}
cards = set(re.findall(r'^### (S008-(?:C\d{2}|FR\d{2})) ', plan, re.MULTILINE))
developer_ids = {identifier for identifier in by_id if identifier.startswith('S008-')}
assert cards == developer_ids and len(cards) == 47
completion_graph = {identifier: set(dependencies) for identifier, dependencies in graph.items()}
for identifier in ['S009-V01', 'S010-V02', 'S009-V03', 'S011-V04']:
    completion_graph[identifier].update(developer_ids)
completion_graph['S011-V05'].update(['S009-V01', 'S010-V02', 'S009-V03', 'S011-V04'])
completion_graph['S009-V06'].update(developer_ids | {'S009-V01', 'S010-V02', 'S009-V03', 'S011-V04', 'S011-V05'})
assert len(list(TopologicalSorter(completion_graph).static_order())) == len(tasks)
for match in re.finditer(r'^### (S008-FR\d{2}) .+?\n(.*?)(?=^### |^## |\Z)', plan, re.MULTILINE | re.DOTALL):
    identifier, body = match.groups()
    for label in ['Data：', 'Backend：', 'Agent：', 'Frontend：', 'Integration / DoD：', 'Read：', 'acceptance_ids：']:
        assert label in body, (identifier, label)
for reference in re.findall(r'参考：(design/assets/ui-v10/[^\s。]+\.png)', plan):
    assert (root / reference).is_file(), reference
assert len(re.findall(r'参考：(design/assets/ui-v10/[^\s。]+\.png)', plan)) == 39

index = [row for table in tables['docs/development/index.md'] for row in table if 'task_id' in row]
assert {row['task_id'] for row in index} == developer_ids
assert len(index) == 47
assert len({row['development_record'] for row in index}) == 47
for row in index:
    assert row['development_record'] == by_id[row['task_id']]['development_record']
    assert row['development_record'] == f"docs/development/{row['task_id']}.md"
    if by_id[row['task_id']]['state'] == 'ACCEPTED':
        assert (root / row['development_record']).is_file(), row['task_id']

prd = (root / 'design/PRD.md').read_text()
with (root / 'design/prd-prototype-map.csv').open(newline='') as file:
    pages = list(csv.DictReader(file))
mapping = [row for table in tables['planning/验收映射.md'] for row in table if 'acceptance_group' in row]
assert len(mapping) == 39
mapped_bdds = set()
for row in mapping:
    feature = row['FR']
    assert row['task_id'] == features[feature]['task_id']
    assert row['acceptance_group'] == f'AX-{feature}'
    ids = {f'BDD-{feature}-{suffix}' for suffix in row['BDD后缀'].split(',')}
    actual = set(re.findall(rf'BDD-{feature}-(?:UI\d*|[A-Z])(?![A-Z0-9])', prd))
    assert ids == actual, feature
    assert not (mapped_bdds & ids)
    mapped_bdds.update(ids)
    associated = [page for page in pages if feature in {page['primary_fr'], *page['supporting_frs'].split(';')}]
    assert len(associated) == int(row['关联页面数']), feature
    for page in associated:
        assert (root / 'design' / page['screenshot']).is_file(), page['screen_id']
actual_bdds = set(re.findall(r'BDD-FR\d{2}-(?:UI\d*|[A-Z])(?![A-Z0-9])', prd))
assert mapped_bdds == actual_bdds
production = {identifier for identifier in mapped_bdds if '-UI' not in identifier}
assert len(production) == 128 and len(mapped_bdds - production) == 47
assert len(pages) == len({page['screen_id'] for page in pages}) == 288
assert sum(int(row['关联页面数']) for row in mapping) == 428

for prefix, count in [('CP', 23), ('WF', 20), ('NFR', 17)]:
    scope = [row for table in tables['planning/验收映射.md'] for row in table if prefix in row]
    assert {row[prefix] for row in scope} == {f'{prefix}{number:02d}' for number in range(1, count + 1)}
    for row in scope:
        assert row[prefix] in prd
        linked = set(re.findall(r'S\d{3}-(?:FR\d{2}|C\d{2}|V\d{2})', ' '.join(row.values())))
        assert linked and linked <= by_id.keys(), row
assert all(f'BR{number:02d}' in prd for number in range(1, 31))
assert all(f'AC{number:02d}' in prd for number in range(1, 11))

estimates = {}
for label, selected in [
    ('shared', [task for task in tasks if task['task_id'].startswith('S008-C')]),
    ('features', list(features.values())),
    ('verification', [task for task in tasks if re.match(r'S\d{3}-V', task['task_id'])]),
    ('p0_features', [task for feature, task in features.items() if int(feature[2:]) <= 15 or int(feature[2:]) >= 26]),
    ('p1_features', [features[f'FR{number:02d}'] for number in range(17, 23)]),
    ('p2_features', [features[f'FR{number:02d}'] for number in range(23, 26)]),
]:
    assert all(0 < int(task['人日下限']) <= int(task['人日上限']) for task in selected)
    estimates[label] = {column: sum(int(task[column]) for task in selected) for column in ['人日下限', '人日上限']}

for name in ['design/PRD.md', 'design/HLD.md', 'design/LLD-DATA.md', 'design/LLD-BACK.md', 'design/LLD-AGENT.md', 'design/LLD-FRONT.md', 'design/lld/shared.schema.json', 'design/prd-prototype-map.csv', 'design/ui/new/Senly_AIplatform_v10/tokens.json']:
    hashes[name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
result = {'status': 'PASS', 'capability': 'DESIGN', 'tasks': len(tasks), 'developer_tasks': len(cards), 'development_records_assigned': len(index), 'functional_requirements': len(features), 'work_packages': 12, 'cp': 23, 'workflows': 20, 'nfr': 17, 'production_bdds': len(production), 'ui_bdds': len(mapped_bdds - production), 'pages': len(pages), 'page_associations': 428, 'local_links': local_links, 'implementation_dag': 'ACYCLIC', 'completion_dag': 'ACYCLIC', 'topological_order': order, 'proposed_person_days': estimates, 'hashes': hashes, 'task_states': {state: sum(task['state'] == state for task in tasks) for state in sorted({task['state'] for task in tasks})}, 'business_evidence_validation': 'NOT_RUN', 'visual_validation': 'NOT_RUN'}
output = root / '.research_work/planning-validation'
output.mkdir(parents=True, exist_ok=True)
(output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(result, ensure_ascii=False, indent=2))

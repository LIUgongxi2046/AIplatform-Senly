import csv
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import unquote, urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from markdown_it import MarkdownIt
from pglast import parse_sql
from senly.contracts.registry import SchemaRegistry

root = Path(__file__).resolve().parents[1]
design = root / 'design'
output = root / '.research_work/lld-validation'
output.mkdir(parents=True, exist_ok=True)
parser = MarkdownIt('commonmark').enable('table')
names = {'LLD-DATA.md': 7, 'LLD-BACK.md': 8, 'LLD-AGENT.md': 8, 'LLD-FRONT.md': 7}
counts = {'documents': 4, 'sql_blocks': 0, 'sql_statements': 0, 'json_blocks': 0, 'local_links': 0}
hashes = {}
for name, expected in names.items():
    file = design / name
    content = file.read_text()
    hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    assert not re.search('[栈落死拆偏]|契约', content), name
    tokens = parser.parse(content)
    section_count = sum(
        token.type == 'heading_open' and token.tag == 'h2' for token in tokens
    )
    assert section_count == expected, name
    for token in tokens:
        if token.type == 'fence' and token.info == 'sql':
            statements = parse_sql(token.content)
            counts['sql_blocks'] += 1
            counts['sql_statements'] += len(statements)
        if token.type == 'fence' and token.info == 'json':
            value = json.loads(token.content)
            if '$schema' in value:
                Draft202012Validator.check_schema(value)
            counts['json_blocks'] += 1
        for child in token.children or []:
            if child.type != 'link_open':
                continue
            link = urlsplit(child.attrGet('href'))
            if link.scheme or not link.path:
                continue
            assert (design / unquote(link.path)).exists(), child.attrGet('href')
            counts['local_links'] += 1

supplemental_links = 0
for name in ['LLD索引.md', 'LLD验证记录.md', 'TRB评审报告.md']:
    content = (design / name).read_text()
    assert not re.search('[栈落死拆偏]|契约', content), name
    tokens = parser.parse(content)
    if name == 'TRB评审报告.md':
        assert sum(token.type == 'heading_open' and token.tag == 'h2' for token in tokens) == 4
    for token in tokens:
        for child in token.children or []:
            if child.type == 'link_open':
                link = urlsplit(child.attrGet('href'))
                if not link.scheme and link.path:
                    assert (design / unquote(link.path)).exists(), child.attrGet('href')
                    supplemental_links += 1
for name in [
    *names, 'HLD.md', 'HLD验证记录.md', 'LLD索引.md', 'LLD验证记录.md', 'TRB评审报告.md',
    'lld/shared.schema.json', 'lld/sample_dataset.json',
    'validate_design_documents.py', 'validate_design_mermaid.mjs',
]:
    content = (design / name).read_text()
    assert content.endswith('\n'), name
    assert all(line == line.rstrip() for line in content.splitlines()), name

schemas = {}
for name in ['shared.schema.json', 'sample.schema.json', 'governance-upgrade-v1.8.0.schema.json']:
    schemas[name] = json.loads((design / 'lld' / name).read_text())
    Draft202012Validator.check_schema(schemas[name])

shared = schemas['shared.schema.json']
governance_upgrade = schemas['governance-upgrade-v1.8.0.schema.json']
registry = SchemaRegistry(shared, [governance_upgrade])
assert len(registry.for_resource(governance_upgrade['$id']).definition_names) == 59
definitions = shared['$defs']
event_rules = definitions['StreamEvent']['allOf']
resource_events = {}
for rule in event_rules:
    event_filter = rule['if']['properties']['event_type']
    restrictions = rule['then']['properties']['data']['properties']
    if 'resource_type' in restrictions:
        events = event_filter.get('enum', [event_filter.get('const')])
        for event in events:
            assert event not in resource_events, event
            resource_events[event] = restrictions['resource_type']['const']
assert resource_events == {
    'step.started': 'step', 'step.waiting': 'step', 'step.updated': 'step',
    'message.completed': 'message', 'message.updated': 'message',
    'reference.available': 'reference',
    'action.updated': 'action', 'usage.updated': 'usage', 'audit.updated': 'audit',
}
resource_types = definitions['ResourcePointer']['properties']['resource_type']['enum']
assert set(resource_events.values()) == set(resource_types)
assert 'cursor' in definitions['StreamEvent']['required']
assert definitions['RunSnapshot']['properties']['run']['$ref'] == '#/$defs/RunView'
snapshot_resource = definitions['RunSnapshot']['properties']['resources']['items']['$ref']
assert snapshot_resource == '#/$defs/ResourcePointer'
assert definitions['CreateRunRequest']['properties']['input']['$ref'] == '#/$defs/RunInput'
assert len(definitions['RunInput']['anyOf']) == 4
assert {'text', 'resource_ids', 'variables'} == set(definitions['RunInput']['required'])
assert 'next_part_index' in definitions['MessageResult']['required']
assert definitions['MessageResult']['allOf'][0]['then']['properties']['verified']['const'] is True
business_rule = definitions['BusinessState']['allOf'][0]
assert business_rule['if']['properties']['authority']['const'] == 'NOT_APPLICABLE'
assert business_rule['then']['properties']['not_applicable_reason']['minLength'] == 1
assert business_rule['else']['properties']['not_applicable_reason']['type'] == 'null'
states = shared['$defs']['RunState']['enum']
prd = (design / 'PRD.md').read_text()
assert len(states) == 10 and all(state in prd for state in states)
hld = (design / 'HLD.md').read_text()
assert hashlib.sha256((design / 'PRD.md').read_bytes()).hexdigest() in hld
component_ids = {f'OSS{number:02d}' for number in range(1, 11)}
hld_tokens = parser.parse(hld)
assert sum(token.type == 'heading_open' and token.tag == 'h2' for token in hld_tokens) == 8
adr_titles = {
    token.content.split('：')[0] for token in hld_tokens
    if token.type == 'inline' and re.match(r'^ADR-\d{3}：', token.content)
}
assert adr_titles == {f'ADR-{number:03d}' for number in range(1, 11)}
for name in ['LLD索引.md', 'LLD验证记录.md']:
    assert hashlib.sha256((design / 'HLD.md').read_bytes()).hexdigest() in (
        design / name
    ).read_text(), name
component_rows = [token.content for token in hld_tokens
                  if token.type == 'inline' and token.content in component_ids]
assert len(component_rows) == 10 and set(component_rows) == component_ids
component_consumers = {
    'LLD-DATA.md': {'OSS03', 'OSS04', 'OSS05', 'OSS07', 'OSS10'},
    'LLD-BACK.md': {'OSS01', 'OSS06', 'OSS07', 'OSS08'},
    'LLD-AGENT.md': {'OSS01', 'OSS07', 'OSS08', 'OSS09'},
    'LLD-FRONT.md': {'OSS02', 'OSS03', 'OSS04', 'OSS09'},
}
for name, identifiers in component_consumers.items():
    content = (design / name).read_text()
    assert all(identifier in content for identifier in identifiers), name
assert all(identifier in hld for identifier in ['ADR-009', 'ADR-010', 'HLD-V13'])
assert 'Step内图计算' in hld and '最大尝试次数为1' in hld
assert 'CP01' in hld and 'CP21' in hld and 'Unknown' in hld
frs = {f'FR{number:02d}' for number in range(1, 40)}
headings = {token.content.split()[1] for token in parser.parse(prd)
            if token.type == 'inline' and re.match(r'^8\.\d+ FR\d{2} ', token.content)}
assert headings == frs
functional_rows = {
    token.content for token in parser.parse(hld)
    if token.type == 'inline' and re.fullmatch(r'FR\d{2}', token.content)
}
assert functional_rows == frs
for prefix, count in [('CP', 23), ('NFR', 17), ('AC', 10)]:
    assert all(f'{prefix}{number:02d}' in hld for number in range(1, count + 1))
baseline = json.loads((design / 'prd-prototype-baseline.json').read_text())
bdds = set(re.findall(r'BDD-FR\d{2}-[A-Z](?![A-Z0-9])', prd))
assert len(bdds) == baseline['production_bdd_count']
for name, digest in baseline['source_sha256'].items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name
portable_hash = hashlib.sha256((root / baseline['portable_path']).read_bytes()).hexdigest()
assert portable_hash == baseline['portable_sha256']
samples = json.loads((design / 'lld/sample_dataset.json').read_text())
sample_validator = Draft202012Validator(
    schemas['sample.schema.json'], format_checker=FormatChecker()
)
sample_validator.validate(samples)
database = root / '.research_work/lld-validation/sample-import.sqlite'
connection = sqlite3.connect(database)
connection.execute(
    'CREATE TABLE IF NOT EXISTS samples '
    '(chunk_id TEXT PRIMARY KEY, content TEXT NOT NULL, source_hash TEXT NOT NULL)'
)
for sample in samples:
    source = root / sample['source_ref']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == sample['source_sha256']
    assert sample['markdown_text'] in source.read_text()
    assert sample['section_title'] in source.read_text()
    connection.execute(
        'INSERT INTO samples VALUES (?, ?, ?) ON CONFLICT(chunk_id) DO UPDATE '
        'SET content=excluded.content, source_hash=excluded.source_hash',
        (sample['chunk_id'], sample['markdown_text'], sample['source_sha256']),
    )
connection.commit()
connection.close()
with sqlite3.connect(database) as reader:
    for sample in samples:
        actual = reader.execute(
            'SELECT content, source_hash FROM samples WHERE chunk_id=?',
            (sample['chunk_id'],),
        ).fetchone()
        assert actual == (sample['markdown_text'], sample['source_sha256'])
with (design / 'prd-prototype-map.csv').open(newline='') as file:
    pages = list(csv.DictReader(file))
screen_ids = {row['screen_id'] for row in pages}
assert len(screen_ids) == len(pages) == baseline['page_count']
assert {page['primary_fr'] for page in pages} == frs - set(baseline['inactive_frs'])
associations = 0
for page in pages:
    identifiers = {page['primary_fr']} | {
        item for item in page['supporting_frs'].split(';') if item
    }
    assert identifiers <= frs
    associations += len(identifiers)
    for field in ['ui_bdd', 'production_bdd']:
        assert page[field] and all(item in prd for item in page[field].split(';'))
assert associations == baseline['page_fr_associations']
for name in [
    'PRD.md', 'HLD.md', 'prd-prototype-map.csv', 'lld/shared.schema.json',
    'lld/sample.schema.json', 'lld/sample_dataset.json',
]:
    hashes[name] = hashlib.sha256((design / name).read_bytes()).hexdigest()
result = {
    'status': 'PASS',
    'capability': 'DESIGN',
    **counts,
    'supplemental_local_links': supplemental_links,
    'component_rows': len(component_rows),
    'component_consumer_documents': len(component_consumers),
    'schema_files': len(schemas),
    'run_states': len(states),
    'screen_ids': len(screen_ids),
    'functional_requirements': len(frs),
    'production_bdds': len(bdds),
    'page_fr_associations': associations,
    'source_hashes': len(baseline['source_sha256']),
    'event_resource_mappings': len(resource_events),
    'real_local_samples_imported_and_read': len(samples),
    'hashes': hashes,
    'production_integration': 'NOT_RUN',
    'visual_validation': 'NOT_RUN',
}
(output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(result, ensure_ascii=False, indent=2))
